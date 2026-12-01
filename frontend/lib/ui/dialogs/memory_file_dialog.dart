import 'package:material_ui/material_ui.dart';

import '../../core/app_store.dart';
import '../theme.dart';

/// Legacy `MemoryDialog`: read, edit, save and delete the MEMORY.md files that
/// are injected into the next inference, one scope at a time
/// (`project-*`, `session-*`, `task-*`).
class MemoryFileDialog extends StatefulWidget {
  const MemoryFileDialog({super.key, required this.store, this.initialScope});

  final AppStore store;
  final String? initialScope;

  @override
  State<MemoryFileDialog> createState() => _MemoryFileDialogState();
}

class _MemoryFileDialogState extends State<MemoryFileDialog> {
  final _controller = TextEditingController();
  List<Map<String, dynamic>> _scopes = const [];
  String? _scope;
  bool _busy = false;
  String? _error;
  String _status = '';

  AppStore get store => widget.store;

  @override
  void initState() {
    super.initState();
    _controller.addListener(_onTextChanged);
    _loadScopes();
  }

  @override
  void dispose() {
    _controller.removeListener(_onTextChanged);
    _controller.dispose();
    super.dispose();
  }

  void _onTextChanged() {
    if (mounted) setState(() {});
  }

  String _label(String scope) {
    for (final item in _scopes) {
      if (item['scope']?.toString() == scope) return item['label']?.toString() ?? scope;
    }
    return scope;
  }

  Future<void> _loadScopes() async {
    final api = store.api;
    if (api == null) return;
    setState(() => _busy = true);
    try {
      final data = await api.get('/memory/scopes');
      final items = (data is Map ? data['items'] : null) as List? ?? const [];
      final scopes = items
          .whereType<Map>()
          .map((e) => e.cast<String, dynamic>())
          .toList();
      if (!mounted) return;
      var scope = widget.initialScope;
      if (scope == null || !scopes.any((s) => s['scope']?.toString() == scope)) {
        scope = scopes.isEmpty ? null : scopes.first['scope']?.toString();
      }
      setState(() {
        _scopes = scopes;
        _scope = scope;
        _error = null;
      });
      if (scope != null) await _read(scope);
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _read(String scope) async {
    final api = store.api;
    if (api == null) return;
    setState(() => _busy = true);
    try {
      final data = await api.get('/memory/files/$scope', query: {'name': 'MEMORY.md'});
      if (!mounted) return;
      // The endpoint returns `{scope, name, content}` where `content` is either
      // the raw text or the full memory record (`{path, version, content}`).
      var content = '';
      if (data is Map) {
        final raw = data['content'];
        if (raw is String) {
          content = raw;
        } else if (raw is Map) {
          content = '${raw['content'] ?? ''}';
        }
      }
      _controller.text = content;
      setState(() {
        _status = content.isEmpty ? '文件为空' : '已加载 ${content.length} 字符';
        _error = null;
      });
    } catch (error) {
      if (!mounted) return;
      _controller.text = '';
      setState(() {
        _status = '';
        _error = '$error';
      });
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _save() async {
    final api = store.api;
    final scope = _scope;
    if (api == null || scope == null) return;
    setState(() => _busy = true);
    try {
      await api.put('/memory/files/$scope', body: {
        'content': _controller.text,
        'name': 'MEMORY.md',
      });
      if (!mounted) return;
      setState(() {
        _status = '已保存 ${_controller.text.length} 字符，下一次推理生效';
        _error = null;
      });
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _delete() async {
    final api = store.api;
    final scope = _scope;
    if (api == null || scope == null) return;
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('删除记忆文件'),
        content: Text('将删除 ${_label(scope)} 的 MEMORY.md，该操作不可恢复。'),
        actions: [
          TextButton(onPressed: () => Navigator.of(context).pop(false), child: const Text('取消')),
          FilledButton(onPressed: () => Navigator.of(context).pop(true), child: const Text('删除')),
        ],
      ),
    );
    if (confirmed != true) return;
    setState(() => _busy = true);
    try {
      await api.delete('/memory/files/$scope', query: {'name': 'MEMORY.md'});
      if (!mounted) return;
      _controller.text = '';
      setState(() {
        _status = '已删除';
        _error = null;
      });
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    final scope = _scope;
    return AlertDialog(
      title: const Text('记忆文件（MEMORY.md）'),
      content: SizedBox(
        width: 640,
        height: 460,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Row(
              children: [
                Expanded(
                  child: DropdownButton<String>(
                    value: scope,
                    isExpanded: true,
                    isDense: true,
                    style: TextStyle(fontSize: 11, color: colors.text2),
                    items: _scopes
                        .map((item) => DropdownMenuItem<String>(
                              value: item['scope']?.toString(),
                              child: Text(
                                item['label']?.toString() ?? item['scope']?.toString() ?? '',
                                overflow: TextOverflow.ellipsis,
                                style: const TextStyle(fontSize: 11),
                              ),
                            ))
                        .toList(),
                    onChanged: _busy
                        ? null
                        : (value) async {
                            if (value == null) return;
                            setState(() {
                              _scope = value;
                              _status = '';
                            });
                            await _read(value);
                          },
                  ),
                ),
                const SizedBox(width: 6),
                IconButton(
                  onPressed: _busy ? null : _loadScopes,
                  icon: const Icon(Icons.refresh, size: 16),
                  tooltip: '刷新',
                ),
              ],
            ),
            const SizedBox(height: 6),
            Expanded(
              child: TextField(
                controller: _controller,
                maxLines: null,
                expands: true,
                textAlignVertical: TextAlignVertical.top,
                style: TextStyle(fontSize: 11.5, height: 1.5, color: colors.text),
                decoration: InputDecoration(
                  border: OutlineInputBorder(borderRadius: BorderRadius.circular(8)),
                  hintText: 'MEMORY.md 内容；保存后会在下一次推理中注入。',
                  hintStyle: TextStyle(fontSize: 11, color: colors.text3),
                ),
              ),
            ),
            if (_error != null) ...[
              const SizedBox(height: 6),
              Text(_error!, style: TextStyle(fontSize: 10.5, color: colors.danger), maxLines: 2),
            ],
            const SizedBox(height: 6),
            Row(
              children: [
                Text(
                  _busy ? '处理中…' : _status,
                  style: TextStyle(fontSize: 9.5, color: colors.text3),
                ),
                const Spacer(),
                Text('${_controller.text.length} 字符',
                    style: TextStyle(fontSize: 9.5, color: colors.text3)),
              ],
            ),
          ],
        ),
      ),
      actions: [
        TextButton(
          onPressed: _busy || scope == null ? null : _delete,
          child: const Text('删除文件'),
        ),
        TextButton(onPressed: () => Navigator.of(context).pop(), child: const Text('关闭')),
        FilledButton(
          onPressed: _busy || scope == null ? null : _save,
          child: const Text('保存'),
        ),
      ],
    );
  }
}