import 'package:material_ui/material_ui.dart';

import '../../core/app_store.dart';
import '../theme.dart';
import '../widgets.dart';

/// New-session dialog: the four routes share one AgentAdapter contract. A2A is
/// reserved (kept visible but disabled, matching the Qt dialog).
class NewSessionDialog extends StatefulWidget {
  const NewSessionDialog({super.key, required this.store});

  final AppStore store;

  @override
  State<NewSessionDialog> createState() => _NewSessionDialogState();
}

class _NewSessionDialogState extends State<NewSessionDialog> {
  List<Map<String, dynamic>> _models = const [];
  List<Map<String, dynamic>> _agents = const [];
  List<Map<String, dynamic>> _webAccounts = const [];
  final _name = TextEditingController();
  final _workspace = TextEditingController();
  final _prompt = TextEditingController();
  String _route = 'pydantic_ai';
  String _modelId = '';
  String _agentId = '';
  String _webAccountId = '';
  String _scope = 'session';
  final Map<String, bool> _permissions = {
    'read': true,
    'write': false,
    'terminal': false,
    'dangerous': false,
  };
  bool _memory = false;
  bool _allowElevation = false;
  bool _busy = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    _name.dispose();
    _workspace.dispose();
    _prompt.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    final api = widget.store.api;
    if (api == null) return;
    try {
      final models = await api.get('/models/api', query: {'enabled_only': true});
      final agents = await api.get('/agents');
      final accounts = await api.get('/web-accounts');
      if (!mounted) return;
      final modelRows = _items(models);
      final agentRows = _items(agents);
      final accountRows = _items(accounts);
      setState(() {
        _models = modelRows;
        _agents = agentRows;
        _webAccounts = accountRows;
        _modelId = modelRows.isEmpty ? '' : modelRows.first['id']?.toString() ?? '';
        _webAccountId = accountRows.isEmpty ? '' : accountRows.first['id']?.toString() ?? '';
        _error = null;
      });
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    }
  }

  /// 路线占位模型（web-browser / codex-app-server）不在 `/models/api` 列表里，
  /// 一旦作为 DropdownButton 的 value 却没有对应 item，Flutter 会直接断言崩溃。
  /// 切换路线时把不是当前可选模型的 id 归位。
  void _settleModelId() {
    if (_modelId.isEmpty) return;
    final known = _models.any((m) => m['id']?.toString() == _modelId);
    if (known) return;
    _modelId = _models.isEmpty ? '' : _models.first['id']?.toString() ?? '';
  }

  Future<void> _selectRoute(String route) async {
    if (route == 'a2a') return;
    setState(() {
      _route = route;
      _settleModelId();
    });
    final api = widget.store.api;
    if (api == null) return;
    try {
      if (route == 'codex') {
        final model = await api.post('/models/ensure/codex');
        if (!mounted) return;
        setState(() => _modelId = (model as Map)['id']?.toString() ?? _modelId);
      } else if (route == 'web_playwright') {
        final model = await api.post('/models/ensure/web');
        if (!mounted) return;
        setState(() => _modelId = (model as Map)['id']?.toString() ?? _modelId);
      }
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    }
  }

  Future<void> _create() async {
    final api = widget.store.api;
    if (api == null || _busy) return;
    final name = _name.text.trim();
    if (name.isEmpty) {
      setState(() => _error = '会话名称不能为空');
      return;
    }
    if (_route == 'web_playwright' && _webAccountId.isEmpty) {
      setState(() => _error = 'Web Agent 必须选择一个 Web 账号');
      return;
    }
    if (_route == 'pydantic_ai' && _modelId.isEmpty && _agentId.isEmpty) {
      setState(() => _error = '请选择模型或 Agent 配置');
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final body = <String, dynamic>{
        'name': name,
        'workspace_path': _workspace.text.trim().isEmpty ? null : _workspace.text.trim(),
        'system_prompt': _prompt.text.trim(),
        'permissions': _permissions,
        'memory_enabled': _memory,
        'memory_scope': _scope,
        'allow_permission_elevation': _allowElevation,
        if (_agentId.isNotEmpty) 'agent_id': _agentId,
        if (_agentId.isEmpty) 'adapter_type': _route,
        if (_agentId.isEmpty && _route == 'pydantic_ai') 'model_config_id': _modelId,
        if (_route == 'web_playwright') 'web_account_id': _webAccountId,
      };
      final created = await api.post('/sessions', body: body);
      final sessionId = created is Map ? created['id']?.toString() : null;
      if (mounted) Navigator.of(context).pop(sessionId);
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
    final agentRoutes = _agentId.isEmpty ? _route : (_agentById(_agentId)?['adapter_type']?.toString() ?? _route);
    final modelValue = _models.any((m) => m['id']?.toString() == _modelId) ? _modelId : null;
    final webAccountValue =
        _webAccounts.any((a) => a['id']?.toString() == _webAccountId) ? _webAccountId : null;
    return Dialog(
      child: SizedBox(
        width: 900,
        height: 620,
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            SizedBox(
              width: 250,
              child: Container(
                color: colors.surface,
                padding: const EdgeInsets.fromLTRB(14, 16, 14, 12),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text('选择路线', style: TextStyle(fontSize: 11, fontWeight: FontWeight.w700, color: colors.text2)),
                    const SizedBox(height: 6),
                    _routeCard(colors, 'pydantic_ai', 'API Agent', '任意兼容模型', Icons.memory),
                    _routeCard(colors, 'web_playwright', 'Web Agent', '浏览器会话 · 本地工具', Icons.public),
                    _routeCard(colors, 'codex', 'Native Agent', 'Codex · ChatGPT 账号', Icons.terminal),
                    _routeCard(colors, 'a2a', 'A2A Agent', '远程 Agent · 保留', Icons.hub, enabled: false),
                    const Spacer(),
                    Text('四条路线共用同一 AgentAdapter 契约、消息总线、任务生命周期与监督器。',
                        style: TextStyle(fontSize: 9.5, color: colors.text3, height: 1.5)),
                  ],
                ),
              ),
            ),
            Expanded(
              child: Container(
                color: colors.canvas,
                padding: const EdgeInsets.fromLTRB(20, 16, 20, 12),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Row(
                      children: [
                        Expanded(
                          child: Text('新建会话', style: TextStyle(fontSize: 16, fontWeight: FontWeight.w700, color: colors.text)),
                        ),
                        IconButton(onPressed: () => Navigator.of(context).pop(), icon: const Icon(Icons.close, size: 17)),
                      ],
                    ),
                    const SizedBox(height: 8),
                    Expanded(
                      child: SingleChildScrollView(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            _field('会话名称', _name),
                            if (_agents.isNotEmpty) ...[
                              DropdownButtonFormField<String>(
                                initialValue:
                                    _agents.any((a) => a['id']?.toString() == _agentId) ? _agentId : null,
                                decoration: const InputDecoration(labelText: 'Agent 配置（可选）', isDense: true),
                                items: [
                                  const DropdownMenuItem(value: '', child: Text('不使用配置（直接选模型）', style: TextStyle(fontSize: 11))),
                                  for (final agent in _agents)
                                    DropdownMenuItem(
                                      value: agent['id']?.toString() ?? '',
                                      child: Text('${agent['name']} · ${agent['adapter_type']}',
                                          style: const TextStyle(fontSize: 11), overflow: TextOverflow.ellipsis),
                                    ),
                                ],
                                onChanged: (value) => setState(() {
                                  _agentId = value ?? '';
                                  final agent = _agentById(_agentId);
                                  if (agent != null) {
                                    _route = agent['adapter_type']?.toString() ?? _route;
                                    _scope = agent['memory_scope']?.toString() ?? _scope;
                                    final p = (agent['permissions'] as Map?) ?? const {};
                                    for (final key in _permissions.keys) {
                                      _permissions[key] = p[key] == true;
                                    }
                                  } else {
                                    _route = 'pydantic_ai';
                                  }
                                  _settleModelId();
                                }),
                              ),
                              const SizedBox(height: 8),
                            ],
                            if (agentRoutes == 'pydantic_ai' && _agentId.isEmpty)
                              DropdownButtonFormField<String>(
                                initialValue: modelValue,
                                decoration: const InputDecoration(labelText: '模型', isDense: true),
                                items: [
                                  for (final model in _models)
                                    DropdownMenuItem(
                                      value: model['id']?.toString() ?? '',
                                      child: Text('${model['display_name']} · ${model['model_id']}',
                                          style: const TextStyle(fontSize: 11), overflow: TextOverflow.ellipsis),
                                    ),
                                ],
                                onChanged: (value) => setState(() => _modelId = value ?? ''),
                              ),
                            if (agentRoutes == 'web_playwright') ...[
                              DropdownButtonFormField<String>(
                                initialValue: webAccountValue,
                                decoration: const InputDecoration(labelText: 'Web 账号', isDense: true),
                                items: [
                                  for (final account in _webAccounts)
                                    DropdownMenuItem(
                                      value: account['id']?.toString() ?? '',
                                      child: Text('${account['label']} · ${account['url']}',
                                          style: const TextStyle(fontSize: 11), overflow: TextOverflow.ellipsis),
                                    ),
                                ],
                                onChanged: (value) => setState(() => _webAccountId = value ?? ''),
                              ),
                              if (_webAccounts.isEmpty)
                                Padding(
                                  padding: const EdgeInsets.only(top: 4),
                                  child: Text('暂无 Web 账号，请在设置中新增', style: TextStyle(fontSize: 10, color: colors.warning)),
                                ),
                              const SizedBox(height: 8),
                            ],
                            _field('工作目录', _workspace, hint: '写入/终端权限必须绑定工作目录'),
                            Text('权限', style: TextStyle(fontSize: 10.5, fontWeight: FontWeight.w700, color: colors.text2)),
                            Wrap(
                              spacing: 10,
                              children: [
                                for (final key in const ['read', 'write', 'terminal', 'dangerous'])
                                  SizedBox(
                                    width: 150,
                                    // 外层 Container 带底色会挡住 ListTile 的 Material 墨迹，
                                    // 每帧抛一次断言；这里显式给一层透明 Material。
                                    child: Material(
                                      type: MaterialType.transparency,
                                      child: CheckboxListTile(
                                        value: _permissions[key] == true,
                                        dense: true,
                                        contentPadding: EdgeInsets.zero,
                                        title: Text(
                                          const {'read': '读取', 'write': '写入', 'terminal': '终端', 'dangerous': '危险命令'}[key]!,
                                          style: const TextStyle(fontSize: 10.5),
                                        ),
                                        onChanged: (value) => setState(() => _permissions[key] = value == true),
                                      ),
                                    ),
                                  ),
                              ],
                            ),
                            Row(
                              children: [
                                Checkbox(
                                  value: _memory,
                                  onChanged: (value) => setState(() => _memory = value == true),
                                ),
                                const Text('启用长期记忆', style: TextStyle(fontSize: 11)),
                                const SizedBox(width: 16),
                                DropdownButton<String>(
                                  value: _scope,
                                  items: const [
                                    DropdownMenuItem(value: 'session', child: Text('会话隔离', style: TextStyle(fontSize: 11))),
                                    DropdownMenuItem(value: 'agent', child: Text('配置共享', style: TextStyle(fontSize: 11))),
                                    DropdownMenuItem(value: 'workspace', child: Text('工作目录共享', style: TextStyle(fontSize: 11))),
                                    DropdownMenuItem(value: 'collaboration', child: Text('协作内共享', style: TextStyle(fontSize: 11))),
                                  ],
                                  onChanged: (value) => setState(() => _scope = value ?? 'session'),
                                ),
                              ],
                            ),
                            if (_agentId.isNotEmpty)
                              Material(
                                type: MaterialType.transparency,
                                child: CheckboxListTile(
                                  value: _allowElevation,
                                  dense: true,
                                  contentPadding: EdgeInsets.zero,
                                  title: const Text('允许本次会话提升权限（独立授权）', style: TextStyle(fontSize: 10.5)),
                                  onChanged: (value) => setState(() => _allowElevation = value == true),
                                ),
                              ),
                            _field('系统提示', _prompt, lines: 4),
                            if (_error != null)
                              Padding(
                                padding: const EdgeInsets.only(top: 4),
                                child: Text(_error!, style: TextStyle(fontSize: 10.5, color: colors.danger)),
                              ),
                          ],
                        ),
                      ),
                    ),
                    Row(
                      mainAxisAlignment: MainAxisAlignment.end,
                      children: [
                        OutlinedButton(onPressed: _busy ? null : () => Navigator.of(context).pop(), child: const Text('取消')),
                        const SizedBox(width: 8),
                        FilledButton(
                          onPressed: _busy ? null : _create,
                          child: Text(_busy ? '创建中…' : '创建会话'),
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
    );
  }

  Map<String, dynamic>? _agentById(String id) {
    for (final agent in _agents) {
      if (agent['id']?.toString() == id) return agent;
    }
    return null;
  }

  Widget _routeCard(AppColors colors, String route, String title, String detail, IconData icon, {bool enabled = true}) {
    final active = _route == route;
    return GestureDetector(
      onTap: enabled ? () => _selectRoute(route) : null,
      child: Container(
        margin: const EdgeInsets.only(bottom: 6),
        padding: const EdgeInsets.all(10),
        decoration: BoxDecoration(
          color: active ? colors.surface2 : Colors.transparent,
          borderRadius: BorderRadius.circular(8),
          border: Border.all(color: active ? colors.primary : colors.lineSoft),
        ),
        child: Row(
          children: [
            Icon(icon, size: 18, color: enabled ? (active ? colors.primary : colors.text3) : colors.text3),
            const SizedBox(width: 8),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(title, style: TextStyle(fontSize: 11.5, fontWeight: FontWeight.w600,
                      color: enabled ? colors.text : colors.text3)),
                  Text(detail, style: TextStyle(fontSize: 9.5, color: colors.text3)),
                ],
              ),
            ),
            if (!enabled) const Pill(label: '保留', tone: Tone.idle),
          ],
        ),
      ),
    );
  }

  Widget _field(String label, TextEditingController controller, {String? hint, int lines = 1}) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 8),
      child: TextField(
        controller: controller,
        minLines: lines,
        maxLines: lines,
        decoration: InputDecoration(labelText: label, hintText: hint, isDense: true, border: const OutlineInputBorder()),
        style: const TextStyle(fontSize: 11),
      ),
    );
  }
}