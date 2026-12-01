import 'dart:convert';

import 'package:material_ui/material_ui.dart';

import '../../core/app_store.dart';
import '../theme.dart';
import '../widgets.dart';

/// Delete-session confirmation with the three memory modes the Qt dialog had.
/// Erasing/archiving is irreversible, so non-keep modes ask a second time.
class SessionDeleteDialog extends StatefulWidget {
  const SessionDeleteDialog({super.key, required this.sessionName});

  final String sessionName;

  @override
  State<SessionDeleteDialog> createState() => _SessionDeleteDialogState();
}

class _SessionDeleteDialogState extends State<SessionDeleteDialog> {
  String _mode = 'keep';
  bool _confirmed = false;

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    return AlertDialog(
      title: const Text('删除会话', style: TextStyle(fontSize: 14)),
      content: SizedBox(
        width: 520,
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text('确认删除「${widget.sessionName}」及其聊天记录？',
                style: TextStyle(fontSize: 12, fontWeight: FontWeight.w600, color: colors.text)),
            const SizedBox(height: 6),
            Text(
              '当前轮次将停止，排队消息及关联投递将清除，双人协作将结束。'
              '项目 / 工作组共享记忆、外部平台历史与登录账号始终保留。',
              style: TextStyle(fontSize: 10.5, color: colors.text3, height: 1.5),
            ),
            const SizedBox(height: 10),
            RadioGroup<String>(
              groupValue: _mode,
              onChanged: (value) => setState(() {
                _mode = value ?? 'keep';
                _confirmed = false;
              }),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  for (final option in const [
                    ('keep', '删除并保留记忆'),
                    ('purge_session_only', '只删除本会话专属记忆'),
                    ('purge_all', '删除本会话记忆并归档'),
                  ])
                    RadioListTile<String>(
                      value: option.$1,
                      dense: true,
                      contentPadding: EdgeInsets.zero,
                      title: Text(option.$2, style: const TextStyle(fontSize: 11.5)),
                    ),
                ],
              ),
            ),
            if (_mode != 'keep') ...[
              const SizedBox(height: 4),
              Container(
                padding: const EdgeInsets.all(8),
                decoration: BoxDecoration(
                  color: colors.danger.withValues(alpha: 0.08),
                  borderRadius: BorderRadius.circular(6),
                  border: Border.all(color: colors.danger.withValues(alpha: 0.35)),
                ),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text('抹除 / 归档会话记忆后不可恢复，项目与工作组共享记忆不受影响。',
                        style: TextStyle(fontSize: 10, color: colors.danger)),
                    CheckboxListTile(
                      value: _confirmed,
                      dense: true,
                      contentPadding: EdgeInsets.zero,
                      title: const Text('我确认继续（不可恢复）', style: TextStyle(fontSize: 10.5)),
                      onChanged: (value) => setState(() => _confirmed = value == true),
                    ),
                  ],
                ),
              ),
            ],
          ],
        ),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.of(context).pop(), child: const Text('取消')),
        FilledButton(
          onPressed: _mode != 'keep' && !_confirmed
              ? null
              : () => Navigator.of(context).pop(_mode),
          child: const Text('删除会话'),
        ),
      ],
    );
  }
}

/// Archived session-memory browser: preview, import into a session/agent scope
/// and permanently delete an archive.
class MemoryArchiveDialog extends StatefulWidget {
  const MemoryArchiveDialog({super.key, required this.store});

  final AppStore store;

  @override
  State<MemoryArchiveDialog> createState() => _MemoryArchiveDialogState();
}

class _MemoryArchiveDialogState extends State<MemoryArchiveDialog> {
  List<Map<String, dynamic>> _archives = const [];
  List<Map<String, dynamic>> _targets = const [];
  Map<String, dynamic>? _selected;
  String? _targetScope;
  String? _error;
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    final api = widget.store.api;
    if (api == null) return;
    try {
      final archives = await api.get('/memory/archives');
      final scopes = await api.get('/memory/scopes');
      if (!mounted) return;
      final rows = _items(archives);
      final targets = _items(scopes);
      setState(() {
        _archives = rows;
        _targets = targets;
        _selected = rows.isEmpty ? null : rows.first;
        _targetScope = targets.isEmpty ? null : targets.first['scope']?.toString();
        _error = null;
      });
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    }
  }

  List<Map<String, dynamic>> _items(dynamic data) {
    final items = (data is Map ? data['items'] : null) as List? ?? const [];
    return items.whereType<Map>().map((e) => e.cast<String, dynamic>()).toList();
  }

  String _preview(Map<String, dynamic>? entry) {
    if (entry == null) return '暂无归档';
    final buffer = StringBuffer()
      ..writeln('Agent · ${entry['agent'] ?? ''}')
      ..writeln('${entry['workspace'] ?? ''}');
    final raw = entry['files_json']?.toString();
    if (raw != null && raw.isNotEmpty) {
      try {
        final files = jsonDecode(raw);
        if (files is Map) {
          files.forEach((name, content) {
            buffer
              ..writeln()
              ..writeln('== $name ==')
              ..writeln(content);
          });
        }
      } catch (_) {
        buffer.writeln(raw);
      }
    }
    return buffer.toString();
  }

  Future<void> _import() async {
    final api = widget.store.api;
    final entry = _selected;
    if (api == null || entry == null || _targetScope == null || _busy) return;
    setState(() => _busy = true);
    try {
      await api.post('/memory/archives/${entry['session_id']}/import', body: {'target_scope': _targetScope});
      await _load();
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _purge() async {
    final api = widget.store.api;
    final entry = _selected;
    if (api == null || entry == null || _busy) return;
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('永久删除归档', style: TextStyle(fontSize: 14)),
        content: const Text('该归档删除后不可恢复，确定继续？', style: TextStyle(fontSize: 12)),
        actions: [
          TextButton(onPressed: () => Navigator.of(context).pop(false), child: const Text('取消')),
          FilledButton(onPressed: () => Navigator.of(context).pop(true), child: const Text('删除')),
        ],
      ),
    );
    if (confirmed != true) return;
    setState(() => _busy = true);
    try {
      await api.delete('/memory/archives/${entry['session_id']}');
      await _load();
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    return Dialog(
      child: SizedBox(
        width: 780,
        height: 560,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(20, 16, 12, 8),
              child: Row(
                children: [
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text('已删除会话记忆', style: TextStyle(fontSize: 15, fontWeight: FontWeight.w700, color: colors.text)),
                        Text('删除会话时保留/归档的记忆可导入到会话或 Agent 作用域',
                            style: TextStyle(fontSize: 10, color: colors.text3)),
                      ],
                    ),
                  ),
                  IconButton(onPressed: _busy ? null : _load, icon: const Icon(Icons.refresh, size: 17)),
                  IconButton(onPressed: () => Navigator.of(context).pop(), icon: const Icon(Icons.close, size: 17)),
                ],
              ),
            ),
            if (_error != null)
              Padding(
                padding: const EdgeInsets.symmetric(horizontal: 20),
                child: Text(_error!, style: TextStyle(fontSize: 11, color: colors.danger)),
              ),
            Expanded(
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  SizedBox(
                    width: 260,
                    child: _archives.isEmpty
                        ? Center(child: Text('暂无归档', style: TextStyle(fontSize: 11, color: colors.text3)))
                        : ListView.builder(
                            padding: const EdgeInsets.fromLTRB(16, 4, 8, 16),
                            itemCount: _archives.length,
                            itemBuilder: (context, index) {
                              final entry = _archives[index];
                              final active = entry['session_id'] == _selected?['session_id'];
                              return GestureDetector(
                                onTap: () => setState(() => _selected = entry),
                                child: Container(
                                  margin: const EdgeInsets.only(bottom: 5),
                                  padding: const EdgeInsets.all(9),
                                  decoration: BoxDecoration(
                                    color: active ? colors.surface2 : colors.surface,
                                    borderRadius: BorderRadius.circular(8),
                                    border: Border.all(color: active ? colors.primary : colors.lineSoft),
                                  ),
                                  child: Column(
                                    crossAxisAlignment: CrossAxisAlignment.start,
                                    children: [
                                      Text(entry['name']?.toString() ?? entry['session_id']?.toString() ?? '',
                                          maxLines: 1, overflow: TextOverflow.ellipsis,
                                          style: TextStyle(fontSize: 11, fontWeight: FontWeight.w600, color: colors.text)),
                                      Text('${entry['completed_at'] ?? ''}',
                                          style: TextStyle(fontSize: 9, color: colors.text3)),
                                    ],
                                  ),
                                ),
                              );
                            },
                          ),
                  ),
                  Expanded(
                    child: Padding(
                      padding: const EdgeInsets.fromLTRB(8, 4, 16, 16),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          Expanded(
                            child: SurfaceCard(
                              child: SingleChildScrollView(
                                child: SelectableText(
                                  _preview(_selected),
                                  style: TextStyle(fontSize: 10, color: colors.text2, height: 1.45),
                                ),
                              ),
                            ),
                          ),
                          const SizedBox(height: 8),
                          Row(
                            children: [
                              Expanded(
                                child: DropdownButtonFormField<String>(
                                  initialValue: _targetScope,
                                  decoration: const InputDecoration(labelText: '导入目标', isDense: true),
                                  items: [
                                    for (final target in _targets)
                                      DropdownMenuItem(
                                        value: target['scope']?.toString() ?? '',
                                        child: Text(target['label']?.toString() ?? '',
                                            style: const TextStyle(fontSize: 10.5), overflow: TextOverflow.ellipsis),
                                      ),
                                  ],
                                  onChanged: (value) => setState(() => _targetScope = value),
                                ),
                              ),
                              const SizedBox(width: 8),
                              FilledButton(
                                onPressed: _busy || _selected == null ? null : _import,
                                child: const Text('导入', style: TextStyle(fontSize: 10.5)),
                              ),
                              const SizedBox(width: 8),
                              OutlinedButton(
                                onPressed: _busy || _selected == null ? null : _purge,
                                child: const Text('永久删除', style: TextStyle(fontSize: 10.5)),
                              ),
                            ],
                          ),
                        ],
                      ),
                    ),
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}