import 'package:material_ui/material_ui.dart';

import '../../core/app_store.dart';
import '../theme.dart';
import '../widgets.dart';

/// Model inventory: list, create/edit (API key encrypted server-side), probe
/// and delete. Probing uses the same service call the Qt dialog used.
class ModelManagerDialog extends StatefulWidget {
  const ModelManagerDialog({super.key, required this.store});

  final AppStore store;

  @override
  State<ModelManagerDialog> createState() => _ModelManagerDialogState();
}

class _ModelManagerDialogState extends State<ModelManagerDialog> {
  List<Map<String, dynamic>> _models = const [];
  String? _selectedId;
  String? _error;
  String? _probeText;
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
      final data = await api.get('/models');
      if (!mounted) return;
      final rows = ((data as Map)['items'] as List? ?? const [])
          .whereType<Map>()
          .map((e) => e.cast<String, dynamic>())
          .toList();
      setState(() {
        _models = rows;
        _error = null;
        if (_selectedId == null || !rows.any((m) => m['id'] == _selectedId)) {
          _selectedId = rows.isEmpty ? null : rows.first['id']?.toString();
        }
      });
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    }
  }

  Map<String, dynamic>? get _selected {
    for (final model in _models) {
      if (model['id']?.toString() == _selectedId) return model;
    }
    return null;
  }

  Future<void> _edit([Map<String, dynamic>? model]) async {
    final api = widget.store.api;
    if (api == null) return;
    final result = await showDialog<Map<String, dynamic>>(
      context: context,
      builder: (context) => _ModelEditDialog(model: model),
    );
    if (result == null) return;
    setState(() => _busy = true);
    try {
      final payload = result['payload'] as Map<String, dynamic>;
      final apiKey = result['apiKey'] as String?;
      final body = {...payload, if (apiKey != null && apiKey.isNotEmpty) 'api_key': apiKey};
      if (model == null) {
        await api.post('/models', body: body);
      } else {
        await api.put('/models/${model['id']}', body: body);
      }
      await _load();
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _probe() async {
    final api = widget.store.api;
    final model = _selected;
    if (api == null || model == null) return;
    setState(() {
      _busy = true;
      _probeText = '探测中…';
    });
    try {
      final result = await api.post('/models/probe', body: {
        'model': _payloadOf(model),
      });
      if (!mounted) return;
      setState(() => _probeText = _formatProbe(result));
    } catch (error) {
      if (mounted) setState(() => _probeText = '探测失败：$error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _delete() async {
    final api = widget.store.api;
    final model = _selected;
    if (api == null || model == null) return;
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('删除模型', style: TextStyle(fontSize: 14)),
        content: Text('删除“${model['display_name']}”？使用该模型的会话需重新选择模型。',
            style: const TextStyle(fontSize: 12)),
        actions: [
          TextButton(onPressed: () => Navigator.of(context).pop(false), child: const Text('取消')),
          FilledButton(onPressed: () => Navigator.of(context).pop(true), child: const Text('删除')),
        ],
      ),
    );
    if (confirmed != true) return;
    setState(() => _busy = true);
    try {
      await api.delete('/models/${model['id']}');
      await _load();
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _toggleEnabled() async {
    final api = widget.store.api;
    final model = _selected;
    if (api == null || model == null) return;
    setState(() => _busy = true);
    try {
      await api.put('/models/${model['id']}', body: {
        ..._payloadOf(model),
        'enabled': model['enabled'] != true,
      });
      await _load();
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Map<String, dynamic> _payloadOf(Map<String, dynamic> model) => {
        'display_name': model['display_name'] ?? '',
        'provider': model['provider'] ?? 'openai-compatible',
        'base_url': model['base_url'] ?? '',
        'model_id': model['model_id'] ?? '',
        'context_limit': model['context_limit'] ?? 128000,
        'max_output': model['max_output'] ?? 8192,
        'timeout_s': model['timeout_s'] ?? 180,
        'params': model['params'] ?? const {},
        'capabilities': model['capabilities'] ?? const {},
        'enabled': model['enabled'] != false,
      };

  String _formatProbe(dynamic result) {
    if (result is! Map) return '$result';
    final ok = result['ok'] == true;
    final parts = <String>[
      ok ? '探测成功' : '探测失败',
      if (result['latency_ms'] != null) '${result['latency_ms']} ms',
      if (result['model'] != null) '${result['model']}',
      if (result['error'] != null) '${result['error']}',
    ];
    return parts.join(' · ');
  }

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    final selected = _selected;
    return Dialog(
      child: SizedBox(
        width: 760,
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
                        Text('模型管理', style: TextStyle(fontSize: 15, fontWeight: FontWeight.w700, color: colors.text)),
                        Text('API Key 由后端加密保存；编辑时留空表示保留原 Key',
                            style: TextStyle(fontSize: 10, color: colors.text3)),
                      ],
                    ),
                  ),
                  FilledButton(onPressed: _busy ? null : () => _edit(), child: const Text('新增模型', style: TextStyle(fontSize: 11))),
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
                    width: 300,
                    child: _models.isEmpty
                        ? Center(child: Text('暂无模型', style: TextStyle(fontSize: 11, color: colors.text3)))
                        : ListView.builder(
                            padding: const EdgeInsets.fromLTRB(16, 4, 8, 16),
                            itemCount: _models.length,
                            itemBuilder: (context, index) {
                              final model = _models[index];
                              final id = model['id']?.toString() ?? '';
                              final active = id == _selectedId;
                              return GestureDetector(
                                onTap: () => setState(() => _selectedId = id),
                                child: Container(
                                  margin: const EdgeInsets.only(bottom: 5),
                                  padding: const EdgeInsets.all(10),
                                  decoration: BoxDecoration(
                                    color: active ? colors.surface2 : colors.surface,
                                    borderRadius: BorderRadius.circular(8),
                                    border: Border.all(color: active ? colors.primary : colors.lineSoft),
                                  ),
                                  child: Column(
                                    crossAxisAlignment: CrossAxisAlignment.start,
                                    children: [
                                      Text(model['display_name']?.toString() ?? id,
                                          maxLines: 1, overflow: TextOverflow.ellipsis,
                                          style: TextStyle(fontSize: 12, fontWeight: FontWeight.w600, color: colors.text)),
                                      const SizedBox(height: 3),
                                      Text(model['model_id']?.toString() ?? '',
                                          maxLines: 1, overflow: TextOverflow.ellipsis,
                                          style: TextStyle(fontSize: 9.5, color: colors.text3)),
                                      const SizedBox(height: 4),
                                      Wrap(spacing: 5, children: [
                                        Pill(label: model['provider']?.toString() ?? '', tone: Tone.idle),
                                        Pill(label: model['enabled'] != false ? '启用' : '停用',
                                            tone: model['enabled'] != false ? Tone.live : Tone.idle),
                                      ]),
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
                      child: SurfaceCard(
                        child: selected == null
                            ? Text('选择模型查看详情', style: TextStyle(fontSize: 11, color: colors.text3))
                            : ListView(
                                children: [
                                  Text(selected['display_name']?.toString() ?? '',
                                      style: TextStyle(fontSize: 14, fontWeight: FontWeight.w700, color: colors.text)),
                                  const SizedBox(height: 8),
                                  _kv(colors, '模型 ID', selected['model_id']?.toString() ?? '—'),
                                  _kv(colors, '供应商', selected['provider']?.toString() ?? '—'),
                                  _kv(colors, 'Base URL', selected['base_url']?.toString() ?? '—'),
                                  _kv(colors, '上下文窗口', '${selected['context_limit'] ?? '—'}'),
                                  _kv(colors, '最大输出', '${selected['max_output'] ?? '—'}'),
                                  _kv(colors, '超时(秒)', '${selected['timeout_s'] ?? '—'}'),
                                  _kv(colors, '启用', selected['enabled'] != false ? '是' : '否'),
                                  if (selected['credential_ref'] != null)
                                    _kv(colors, '凭据', selected['credential_ref'].toString()),
                                  const SizedBox(height: 10),
                                  Wrap(spacing: 8, runSpacing: 8, children: [
                                    OutlinedButton(
                                      onPressed: _busy ? null : () => _edit(selected),
                                      child: const Text('编辑', style: TextStyle(fontSize: 11)),
                                    ),
                                    OutlinedButton(
                                      onPressed: _busy ? null : _probe,
                                      child: const Text('探测', style: TextStyle(fontSize: 11)),
                                    ),
                                    OutlinedButton(
                                      onPressed: _busy ? null : _toggleEnabled,
                                      child: Text(selected['enabled'] != false ? '停用' : '启用',
                                          style: const TextStyle(fontSize: 11)),
                                    ),
                                    OutlinedButton(
                                      onPressed: _busy ? null : _delete,
                                      child: const Text('删除', style: TextStyle(fontSize: 11)),
                                    ),
                                  ]),
                                  if (_probeText != null) ...[
                                    const SizedBox(height: 10),
                                    Text(_probeText!, style: TextStyle(fontSize: 11, color: colors.text2)),
                                  ],
                                ],
                              ),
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

  Widget _kv(AppColors colors, String label, String value) => Padding(
        padding: const EdgeInsets.only(bottom: 4),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            SizedBox(width: 82, child: Text(label, style: TextStyle(fontSize: 10, color: colors.text3))),
            Expanded(child: SelectableText(value, style: TextStyle(fontSize: 10.5, color: colors.text2))),
          ],
        ),
      );
}

class _ModelEditDialog extends StatefulWidget {
  const _ModelEditDialog({this.model});

  final Map<String, dynamic>? model;

  @override
  State<_ModelEditDialog> createState() => _ModelEditDialogState();
}

class _ModelEditDialogState extends State<_ModelEditDialog> {
  late final _name = TextEditingController(text: widget.model?['display_name']?.toString() ?? '');
  late final _provider = TextEditingController(text: widget.model?['provider']?.toString() ?? 'openai-compatible');
  late final _baseUrl = TextEditingController(text: widget.model?['base_url']?.toString() ?? '');
  late final _modelId = TextEditingController(text: widget.model?['model_id']?.toString() ?? '');
  late final _apiKey = TextEditingController();
  late final _contextLimit = TextEditingController(text: '${widget.model?['context_limit'] ?? 128000}');
  late final _maxOutput = TextEditingController(text: '${widget.model?['max_output'] ?? 8192}');
  late final _timeout = TextEditingController(text: '${widget.model?['timeout_s'] ?? 180}');
  late bool _enabled = widget.model?['enabled'] != false;
  String? _error;

  @override
  void dispose() {
    _name.dispose();
    _provider.dispose();
    _baseUrl.dispose();
    _modelId.dispose();
    _apiKey.dispose();
    _contextLimit.dispose();
    _maxOutput.dispose();
    _timeout.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    return AlertDialog(
      title: Text(widget.model == null ? '新增模型' : '编辑模型', style: const TextStyle(fontSize: 14)),
      content: SizedBox(
        width: 480,
        child: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              _field('显示名称', _name),
              _field('供应商', _provider),
              _field('Base URL', _baseUrl),
              _field('Model ID / 接入点', _modelId),
              _field('API Key', _apiKey, obscure: true,
                  hint: widget.model == null ? '新增必填' : '留空保留原 Key'),
              Row(children: [
                Expanded(child: _field('上下文窗口', _contextLimit, number: true)),
                const SizedBox(width: 10),
                Expanded(child: _field('最大输出', _maxOutput, number: true)),
                const SizedBox(width: 10),
                Expanded(child: _field('超时(秒)', _timeout, number: true)),
              ]),
              CheckboxListTile(
                value: _enabled,
                dense: true,
                contentPadding: EdgeInsets.zero,
                title: const Text('启用', style: TextStyle(fontSize: 11)),
                onChanged: (value) => setState(() => _enabled = value == true),
              ),
              if (_error != null) Text(_error!, style: TextStyle(fontSize: 10.5, color: colors.danger)),
            ],
          ),
        ),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.of(context).pop(), child: const Text('取消')),
        FilledButton(onPressed: _save, child: const Text('保存')),
      ],
    );
  }

  Widget _field(String label, TextEditingController controller,
      {bool obscure = false, String? hint, bool number = false}) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 8),
      child: TextField(
        controller: controller,
        obscureText: obscure,
        keyboardType: number ? TextInputType.number : TextInputType.text,
        decoration: InputDecoration(
          labelText: label,
          hintText: hint,
          isDense: true,
          border: const OutlineInputBorder(),
        ),
        style: const TextStyle(fontSize: 11),
      ),
    );
  }

  void _save() {
    final name = _name.text.trim();
    final baseUrl = _baseUrl.text.trim();
    final modelId = _modelId.text.trim();
    if (name.isEmpty || baseUrl.isEmpty || modelId.isEmpty) {
      setState(() => _error = '显示名称、Base URL、Model ID 不能为空');
      return;
    }
    if (widget.model == null && _apiKey.text.trim().isEmpty) {
      setState(() => _error = '新增模型必须填写 API Key');
      return;
    }
    Navigator.of(context).pop(<String, dynamic>{
      'apiKey': _apiKey.text.trim(),
      'payload': {
        'display_name': name,
        'provider': _provider.text.trim().isEmpty ? 'openai-compatible' : _provider.text.trim(),
        'base_url': baseUrl.replaceAll(RegExp(r'/+$'), ''),
        'model_id': modelId,
        'context_limit': int.tryParse(_contextLimit.text.trim()) ?? 128000,
        'max_output': int.tryParse(_maxOutput.text.trim()) ?? 8192,
        'timeout_s': double.tryParse(_timeout.text.trim()) ?? 180,
        'enabled': _enabled,
      },
    });
  }
}