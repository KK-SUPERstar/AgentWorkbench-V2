import 'package:material_ui/material_ui.dart';

import 'dart:async';

import '../../core/app_store.dart';
import '../theme.dart';
import '../widgets.dart';

/// Reusable Agent profile library. Profiles are configuration only; sessions
/// still run and own permissions, memory scope and lifecycle.
class AgentManagerDialog extends StatefulWidget {
  const AgentManagerDialog({super.key, required this.store});

  final AppStore store;

  @override
  State<AgentManagerDialog> createState() => _AgentManagerDialogState();
}

class _AgentManagerDialogState extends State<AgentManagerDialog> {
  List<Map<String, dynamic>> _agents = const [];
  List<Map<String, dynamic>> _models = const [];
  String? _selectedId;
  Map<String, dynamic>? _detail;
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
      final agents = await api.get('/agents', query: {'include_archived': true});
      final models = await api.get('/models/api', query: {'enabled_only': false});
      if (!mounted) return;
      final agentRows = _items(agents);
      setState(() {
        _agents = agentRows;
        _models = _items(models);
        _error = null;
        if (_selectedId == null || !agentRows.any((a) => a['id'] == _selectedId)) {
          _selectedId = agentRows.isEmpty ? null : agentRows.first['id']?.toString();
        }
      });
      final id = _selectedId;
      if (id != null) unawaited(_loadDetail(id));
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    }
  }

  Map<String, dynamic>? get _selected {
    for (final agent in _agents) {
      if (agent['id']?.toString() == _selectedId) return agent;
    }
    return null;
  }

  Future<void> _edit([Map<String, dynamic>? agent]) async {
    final api = widget.store.api;
    if (api == null) return;
    final result = await showDialog<Map<String, dynamic>>(
      context: context,
      builder: (context) => _AgentEditDialog(agent: agent, models: _models),
    );
    if (result == null) return;
    setState(() => _busy = true);
    try {
      if (agent == null) {
        await api.post('/agents', body: result);
      } else {
        await api.patch('/agents/${agent['id']}', body: result);
      }
      await _load();
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _archive(Map<String, dynamic> agent, bool restore) async {
    final api = widget.store.api;
    if (api == null) return;
    setState(() => _busy = true);
    try {
      final id = agent['id'].toString();
      if (restore) {
        await api.unarchiveAgent(id);
      } else {
        await api.archiveAgent(id);
      }
      await _load();
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  /// 详情只补列表里没有的东西（创建/更新时间、完整归档状态），
  /// 表单字段仍以列表为准，避免两处数据打架。
  Future<void> _loadDetail(String id) async {
    final api = widget.store.api;
    if (api == null) return;
    Map<String, dynamic>? detail;
    try {
      detail = await api.agent(id);
    } catch (_) {
      detail = null;
    }
    if (!mounted || _selectedId != id) return;
    setState(() => _detail = detail);
  }

  void _select(String id) {
    setState(() {
      _selectedId = id;
      _detail = null;
    });
    unawaited(_loadDetail(id));
  }

  String _stamp(String key) {
    final text = relativeTime(_detail?[key]?.toString());
    return text.isEmpty ? '—' : text;
  }

  Future<void> _delete(Map<String, dynamic> agent) async {
    final api = widget.store.api;
    if (api == null) return;
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('删除 Agent 配置', style: TextStyle(fontSize: 14)),
        content: Text('删除“${agent['name']}”？已用该配置创建的会话不受影响。',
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
      await api.delete('/agents/${agent['id']}');
      await _load();
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  List<Map<String, dynamic>> _items(dynamic data) {
    final items = (data is Map ? data['items'] : null) as List? ?? const [];
    return items.whereType<Map>().map((e) => e.cast<String, dynamic>()).toList();
  }

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    final selected = _selected;
    return Dialog(
      child: SizedBox(
        width: 820,
        height: 580,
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
                        Text('Agent 配置库', style: TextStyle(fontSize: 15, fontWeight: FontWeight.w700, color: colors.text)),
                        Text('可复用配置：模型、路线、权限基线、默认目录、记忆作用域',
                            style: TextStyle(fontSize: 10, color: colors.text3)),
                      ],
                    ),
                  ),
                  FilledButton(onPressed: _busy ? null : () => _edit(), child: const Text('新建 Agent', style: TextStyle(fontSize: 11))),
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
                    child: _agents.isEmpty
                        ? Center(child: Text('暂无 Agent 配置', style: TextStyle(fontSize: 11, color: colors.text3)))
                        : ListView.builder(
                            padding: const EdgeInsets.fromLTRB(16, 4, 8, 16),
                            itemCount: _agents.length,
                            itemBuilder: (context, index) {
                              final agent = _agents[index];
                              final id = agent['id']?.toString() ?? '';
                              final active = id == _selectedId;
                              return GestureDetector(
                                onTap: () => _select(id),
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
                                      Row(
                                        children: [
                                          Expanded(
                                            child: Text(agent['name']?.toString() ?? id,
                                                maxLines: 1, overflow: TextOverflow.ellipsis,
                                                style: TextStyle(fontSize: 12, fontWeight: FontWeight.w600, color: colors.text)),
                                          ),
                                          if (agent['archived'] == true) const Pill(label: '已归档', tone: Tone.idle),
                                        ],
                                      ),
                                      const SizedBox(height: 3),
                                      Text('${agent['role'] ?? 'worker'} · ${agent['adapter_type'] ?? ''}',
                                          style: TextStyle(fontSize: 9.5, color: colors.text3)),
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
                            ? Text('选择配置查看详情', style: TextStyle(fontSize: 11, color: colors.text3))
                            : ListView(
                                children: [
                                  Text(selected['name']?.toString() ?? '',
                                      style: TextStyle(fontSize: 14, fontWeight: FontWeight.w700, color: colors.text)),
                                  const SizedBox(height: 8),
                                  _kv(colors, '角色', selected['role']?.toString() ?? '—'),
                                  _kv(colors, '说明', selected['description']?.toString() ?? '—'),
                                  _kv(colors, '路线', selected['adapter_type']?.toString() ?? '—'),
                                  _kv(colors, '模型', selected['model_config_id']?.toString() ?? '—'),
                                  _kv(colors, '默认目录', selected['default_workspace']?.toString() ?? '—'),
                                  _kv(colors, '记忆作用域', selected['memory_scope']?.toString() ?? '—'),
                                  _kv(colors, '创建', _stamp('created_at')),
                                  _kv(colors, '更新', _stamp('updated_at')),
                                  _kv(colors, '权限',
                                      (selected['permissions'] as Map?)?.entries
                                              .where((e) => e.value == true)
                                              .map((e) => e.key.toString())
                                              .join('、') ??
                                          '—'),
                                  if ((selected['system_prompt']?.toString() ?? '').isNotEmpty) ...[
                                    const SizedBox(height: 8),
                                    Text('系统提示词', style: TextStyle(fontSize: 10, fontWeight: FontWeight.w700, color: colors.text2)),
                                    Text(selected['system_prompt'].toString(),
                                        style: TextStyle(fontSize: 10.5, color: colors.text2, height: 1.4)),
                                  ],
                                  const SizedBox(height: 10),
                                  Wrap(spacing: 8, runSpacing: 8, children: [
                                    OutlinedButton(onPressed: _busy ? null : () => _edit(selected),
                                        child: const Text('编辑', style: TextStyle(fontSize: 11))),
                                    OutlinedButton(
                                      onPressed: _busy ? null : () => _archive(selected, selected['archived'] == true),
                                      child: Text(selected['archived'] == true ? '取消归档' : '归档',
                                          style: const TextStyle(fontSize: 11)),
                                    ),
                                    OutlinedButton(onPressed: _busy ? null : () => _delete(selected),
                                        child: const Text('删除', style: TextStyle(fontSize: 11))),
                                  ]),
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
            Expanded(child: Text(value, style: TextStyle(fontSize: 10.5, color: colors.text2))),
          ],
        ),
      );
}

class _AgentEditDialog extends StatefulWidget {
  const _AgentEditDialog({this.agent, required this.models});

  final Map<String, dynamic>? agent;
  final List<Map<String, dynamic>> models;

  @override
  State<_AgentEditDialog> createState() => _AgentEditDialogState();
}

class _AgentEditDialogState extends State<_AgentEditDialog> {
  late final _name = TextEditingController(text: widget.agent?['name']?.toString() ?? '');
  late final _role = TextEditingController(text: widget.agent?['role']?.toString() ?? 'worker');
  late final _description = TextEditingController(text: widget.agent?['description']?.toString() ?? '');
  late final _workspace = TextEditingController(text: widget.agent?['default_workspace']?.toString() ?? '');
  late final _prompt = TextEditingController(text: widget.agent?['system_prompt']?.toString() ?? '');
  late String _adapter = widget.agent?['adapter_type']?.toString() ?? 'pydantic_ai';
  late String _scope = widget.agent?['memory_scope']?.toString() ?? 'session';
  late String _modelId = widget.agent?['model_config_id']?.toString() ??
      (widget.models.isEmpty ? '' : widget.models.first['id']?.toString() ?? '');
  late final Map<String, bool> _permissions = {
    'read': true,
    'write': false,
    'terminal': false,
    'dangerous': false,
    ...((widget.agent?['permissions'] as Map?) ?? const {}).map(
      (key, value) => MapEntry(key.toString(), value == true),
    ),
  };
  String? _error;

  @override
  void dispose() {
    _name.dispose();
    _role.dispose();
    _description.dispose();
    _workspace.dispose();
    _prompt.dispose();
    super.dispose();
  }

  List<Map<String, dynamic>> get _modelChoices {
    final choices = [...widget.models];
    final current = widget.agent?['model_config_id']?.toString();
    if (current != null && current.isNotEmpty && !choices.any((m) => m['id'] == current)) {
      choices.insert(0, {'id': current, 'display_name': current, 'model_id': ''});
    }
    return choices;
  }

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    final choices = _modelChoices;
    return AlertDialog(
      title: Text(widget.agent == null ? '新建 Agent' : '编辑 Agent', style: const TextStyle(fontSize: 14)),
      content: SizedBox(
        width: 560,
        child: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              _field('配置名称', _name),
              Row(children: [
                Expanded(child: _field('角色', _role)),
                const SizedBox(width: 10),
                Expanded(child: _field('说明', _description)),
              ]),
              DropdownButtonFormField<String>(
                initialValue: _modelId.isEmpty ? null : _modelId,
                decoration: const InputDecoration(labelText: '模型', isDense: true),
                items: [
                  for (final model in choices)
                    DropdownMenuItem(
                      value: model['id']?.toString() ?? '',
                      child: Text('${model['display_name']} · ${model['model_id'] ?? ''}',
                          style: const TextStyle(fontSize: 11), overflow: TextOverflow.ellipsis),
                    ),
                ],
                onChanged: (value) => setState(() => _modelId = value ?? ''),
              ),
              const SizedBox(height: 8),
              DropdownButtonFormField<String>(
                initialValue: _adapter,
                decoration: const InputDecoration(labelText: '执行路线', isDense: true),
                items: const [
                  DropdownMenuItem(value: 'pydantic_ai', child: Text('API Agent', style: TextStyle(fontSize: 11))),
                  DropdownMenuItem(value: 'web_playwright', child: Text('Web Agent', style: TextStyle(fontSize: 11))),
                  DropdownMenuItem(value: 'codex', child: Text('Native Agent（Codex）', style: TextStyle(fontSize: 11))),
                ],
                onChanged: (value) => setState(() => _adapter = value ?? 'pydantic_ai'),
              ),
              const SizedBox(height: 8),
              _field('默认工作目录', _workspace),
              DropdownButtonFormField<String>(
                initialValue: _scope,
                decoration: const InputDecoration(labelText: '记忆作用域', isDense: true),
                items: const [
                  DropdownMenuItem(value: 'session', child: Text('会话隔离', style: TextStyle(fontSize: 11))),
                  DropdownMenuItem(value: 'agent', child: Text('同一配置共享', style: TextStyle(fontSize: 11))),
                  DropdownMenuItem(value: 'workspace', child: Text('工作目录共享', style: TextStyle(fontSize: 11))),
                  DropdownMenuItem(value: 'collaboration', child: Text('协作内共享', style: TextStyle(fontSize: 11))),
                ],
                onChanged: (value) => setState(() => _scope = value ?? 'session'),
              ),
              const SizedBox(height: 8),
              Text('权限基线（会话只能收紧）', style: TextStyle(fontSize: 10.5, fontWeight: FontWeight.w700, color: colors.text2)),
              for (final permission in const ['read', 'write', 'terminal', 'dangerous'])
                CheckboxListTile(
                  value: _permissions[permission] == true,
                  dense: true,
                  contentPadding: EdgeInsets.zero,
                  title: Text(
                    const {'read': '读取', 'write': '写入', 'terminal': '终端', 'dangerous': '危险命令'}[permission]!,
                    style: const TextStyle(fontSize: 11),
                  ),
                  onChanged: (value) => setState(() => _permissions[permission] = value == true),
                ),
              _field('系统提示词', _prompt, lines: 4),
              if (_error != null) Text(_error!, style: TextStyle(fontSize: 10.5, color: colors.danger)),
            ],
          ),
        ),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.of(context).pop(), child: const Text('取消')),
        FilledButton(
          onPressed: () {
            final name = _name.text.trim();
            if (name.isEmpty || _modelId.isEmpty) {
              setState(() => _error = '名称与模型不能为空');
              return;
            }
            Navigator.of(context).pop(<String, dynamic>{
              'name': name,
              'role': _role.text.trim().isEmpty ? 'worker' : _role.text.trim(),
              'description': _description.text.trim(),
              'model_config_id': _modelId,
              'adapter_type': _adapter,
              'default_workspace': _workspace.text.trim().isEmpty ? null : _workspace.text.trim(),
              'memory_scope': _scope,
              'permissions': _permissions,
              'system_prompt': _prompt.text.trim(),
            });
          },
          child: Text(widget.agent == null ? '创建' : '保存'),
        ),
      ],
    );
  }

  Widget _field(String label, TextEditingController controller, {int lines = 1}) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 8),
      child: TextField(
        controller: controller,
        minLines: lines,
        maxLines: lines,
        decoration: InputDecoration(
          labelText: label,
          isDense: true,
          border: const OutlineInputBorder(),
        ),
        style: const TextStyle(fontSize: 11),
      ),
    );
  }
}