import 'package:material_ui/material_ui.dart';

import '../../core/app_store.dart';
import '../../core/models.dart';
import '../spark_bars.dart';
import '../theme.dart';
import '../widgets.dart';

/// Supervisor console: create/edit/delete supervisors, read their digest and
/// filter the alert stream. Supervisors are ordinary sessions with a prompt and
/// a target list, so they reuse the same backend lifecycle.
class SupervisionPage extends StatefulWidget {
  const SupervisionPage({super.key, required this.store});

  final AppStore store;

  @override
  State<SupervisionPage> createState() => _SupervisionPageState();
}

class _SupervisionPageState extends State<SupervisionPage> {
  List<Map<String, dynamic>> _supervisors = const [];
  List<Map<String, dynamic>> _alerts = const [];
  List<Map<String, dynamic>> _ownAlerts = const [];
  String? _ownAlertsError;
  List<ModelConfig> _models = const [];
  String? _selectedId;
  String? _digest;
  String _levelFilter = 'all';
  String? _error;
  bool _busy = false;
  bool _bootLoaded = false;

  @override
  void initState() {
    super.initState();
    widget.store.addListener(_onStoreReady);
    _load();
  }

  @override
  void dispose() {
    widget.store.removeListener(_onStoreReady);
    super.dispose();
  }

  void _onStoreReady() {
    if (_bootLoaded) return;
    if (widget.store.api == null) return;
    _load();
  }


  Future<void> _load() async {
    final api = widget.store.api;
    if (api == null) return;
    _bootLoaded = true;
    try {
      final supervisors = await api.get('/supervisors');
      final alerts = await api.get('/supervisors/alerts/all', query: {'limit': 100});
      final models = await api.models(enabledOnly: true);
      if (!mounted) return;
      final rows = _items(supervisors);
      setState(() {
        _supervisors = rows;
        _alerts = _items(alerts);
        _models = models.map(ModelConfig.fromJson).toList();
        _error = null;
        if (_selectedId == null || !rows.any((s) => s['id'] == _selectedId)) {
          _selectedId = rows.isEmpty ? null : rows.first['id']?.toString();
        }
      });
      if (_selectedId != null) {
        await Future.wait([_loadDigest(_selectedId!), _loadSupervisorAlerts(_selectedId!)]);
      }
    } catch (error) {
      if (!mounted) return;
      setState(() => _error = '$error');
    }
  }

  Future<void> _loadDigest(String id) async {
    final api = widget.store.api;
    if (api == null) return;
    try {
      final data = await api.get('/supervisors/$id/digest');
      if (!mounted) return;
      setState(() => _digest = (data is Map ? data['digest'] : null)?.toString() ?? '');
    } catch (_) {
      if (mounted) setState(() => _digest = '');
    }
  }

  /// 单个监督器自己的告警。全局告警流是 `alerts/all`，两者不能互相替代。
  Future<void> _loadSupervisorAlerts(String id) async {
    final api = widget.store.api;
    if (api == null) return;
    try {
      final rows = await api.supervisorAlerts(id);
      if (!mounted || _selectedId != id) return;
      setState(() {
        _ownAlerts = rows;
        _ownAlertsError = null;
      });
    } catch (error) {
      if (!mounted || _selectedId != id) return;
      // 不能把「读取失败」显示成「没有告警」。
      setState(() {
        _ownAlerts = const [];
        _ownAlertsError = '$error';
      });
    }
  }

  Tone _alertTone(Map<String, dynamic> alert) {
    final level = alert['severity'] ?? alert['level'];
    if (level == 'critical' || level == 'error') return Tone.error;
    if (level == 'warn' || level == 'warning') return Tone.warn;
    return Tone.idle;
  }

  Future<void> _select(String id) async {
    setState(() {
      _selectedId = id;
      _ownAlerts = const [];
      _ownAlertsError = null;
    });
    await Future.wait([_loadDigest(id), _loadSupervisorAlerts(id)]);
  }

  Future<void> _create() async {
    final api = widget.store.api;
    if (api == null) return;
    if (_models.isEmpty) {
      setState(() => _error = '请先在设置页的模型配置中至少启用一个模型，再创建监督器');
      return;
    }
    final values = await showDialog<Map<String, dynamic>>(
      context: context,
      builder: (context) => _SupervisorDialog(
        models: _models,
        sessions: widget.store.sessions,
      ),
    );
    if (values == null) return;
    setState(() => _busy = true);
    try {
      final created = await api.post('/supervisors', body: {'values': values});
      await _load();
      final id = (created is Map ? created['id'] : null)?.toString();
      if (id != null) await _select(id);
      await widget.store.refreshSessions();
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _edit(Map<String, dynamic> supervisor) async {
    final api = widget.store.api;
    if (api == null) return;
    final values = await showDialog<Map<String, dynamic>>(
      context: context,
      builder: (context) => _SupervisorDialog(
        models: _models,
        sessions: widget.store.sessions,
        existing: supervisor,
      ),
    );
    if (values == null) return;
    setState(() => _busy = true);
    try {
      await api.patch('/supervisors/${supervisor['id']}', body: {'values': values});
      await _load();
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _delete(Map<String, dynamic> supervisor) async {
    final api = widget.store.api;
    if (api == null) return;
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('删除监督器', style: TextStyle(fontSize: 14)),
        content: Text(
          '删除“${supervisor['name']}”的监督配置？监督会话本身会保留，可在工作台继续查看。',
          style: const TextStyle(fontSize: 12),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.of(context).pop(false), child: const Text('取消')),
          FilledButton(onPressed: () => Navigator.of(context).pop(true), child: const Text('删除')),
        ],
      ),
    );
    if (confirmed != true) return;
    setState(() => _busy = true);
    try {
      await api.delete('/supervisors/${supervisor['id']}');
      await _load();
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _ask(Map<String, dynamic> supervisor) async {
    final api = widget.store.api;
    final sessionId = supervisor['session_id']?.toString();
    if (api == null || sessionId == null) return;
    final controller = TextEditingController();
    final question = await showDialog<String>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('向监督器提问', style: TextStyle(fontSize: 14)),
        content: TextField(
          controller: controller,
          minLines: 2,
          maxLines: 4,
          autofocus: true,
          decoration: const InputDecoration(
            labelText: '问题',
            hintText: '例如：目标会话当前进展如何？',
            border: OutlineInputBorder(),
            isDense: true,
          ),
          style: const TextStyle(fontSize: 11),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.of(context).pop(), child: const Text('取消')),
          FilledButton(
            onPressed: () => Navigator.of(context).pop(controller.text.trim()),
            child: const Text('发送'),
          ),
        ],
      ),
    );
    controller.dispose();
    if (question == null || question.isEmpty) return;
    setState(() => _busy = true);
    try {
      await api.post('/supervisors/sessions/$sessionId/supervisor/question', body: {'question': question});
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('问题已发送，回复会在监督会话中产生')),
        );
      }
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  /// 后端告警字段是 severity，level 只作兼容回退；两处必须同源，否则过滤/计数恒为 0。
  String _levelOf(Map<String, dynamic> alert) =>
      (alert['severity'] ?? alert['level'] ?? 'info').toString();

  List<Map<String, dynamic>> get _visibleAlerts {
    if (_levelFilter == 'all') return _alerts;
    return _alerts.where((a) {
      final level = _levelOf(a);
      if (_levelFilter == 'warn') return level == 'warn' || level == 'warning';
      if (_levelFilter == 'error') return level == 'error' || level == 'critical';
      return true;
    }).toList();
  }

  int _countLevel(String level) {
    if (level == 'warn') {
      return _alerts.where((a) {
        final value = _levelOf(a);
        return value == 'warn' || value == 'warning';
      }).length;
    }
    if (level == 'error') {
      return _alerts.where((a) {
        final value = _levelOf(a);
        return value == 'error' || value == 'critical';
      }).length;
    }
    return _alerts.length;
  }

  /// Legacy `SparkBars` feed: alert counts bucketed into the last seven days
  /// (oldest bucket first, today last).
  List<int> get _alertBuckets {
    final buckets = List<int>.filled(7, 0);
    final now = DateTime.now();
    for (final alert in _alerts) {
      final parsed = DateTime.tryParse('${alert['created_at'] ?? ''}'.replaceAll('Z', '+00:00'));
      if (parsed == null) continue;
      final delta = now.difference(parsed.toLocal()).inDays;
      if (delta < 0 || delta > 6) continue;
      buckets[6 - delta] += 1;
    }
    return buckets;
  }

  Map<String, dynamic>? get _selected {
    for (final item in _supervisors) {
      if (item['id']?.toString() == _selectedId) return item;
    }
    return null;
  }

  List<Map<String, dynamic>> _items(dynamic data) {
    final items = (data is Map ? data['items'] : null) as List? ?? const [];
    return items.whereType<Map>().map((e) => e.cast<String, dynamic>()).toList();
  }

  String _sessionName(String? id) {
    if (id == null) return '—';
    for (final session in widget.store.sessions) {
      if (session.id == id) return session.name;
    }
    return id;
  }

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    final selected = _selected;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(20, 16, 20, 8),
          child: Row(
            children: [
              Expanded(
                child: SectionHeader(
                  title: '监督',
                  subtitle: '${_supervisors.length} 个监督器 · ${_alerts.length} 条告警',
                ),
              ),
              FilledButton.icon(
                onPressed: _busy ? null : _create,
                icon: const Icon(Icons.add, size: 15),
                label: const Text('新建监督器', style: TextStyle(fontSize: 11)),
              ),
              const SizedBox(width: 6),
              IconButton(onPressed: _busy ? null : _load, icon: const Icon(Icons.refresh, size: 17)),
            ],
          ),
        ),
        if (_error != null)
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 20),
            child: Row(
              children: [
                Expanded(child: Text(_error!, style: TextStyle(fontSize: 11, color: colors.danger))),
                TextButton(onPressed: () => setState(() => _error = null), child: const Text('关闭', style: TextStyle(fontSize: 10))),
              ],
            ),
          ),
        Expanded(
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              SizedBox(
                width: 260,
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Padding(
                      padding: const EdgeInsets.fromLTRB(20, 4, 10, 6),
                      child: Text('监督器', style: TextStyle(fontSize: 11, fontWeight: FontWeight.w700, color: colors.text2)),
                    ),
                    Expanded(
                      child: _supervisors.isEmpty
                          ? Padding(
                              padding: const EdgeInsets.symmetric(horizontal: 20),
                              child: Text('暂无监督器。新建后它会以独立会话运行，按规则检查目标会话并在需要时提醒或暂停。',
                                  style: TextStyle(fontSize: 10.5, color: colors.text3)),
                            )
                          : ListView.builder(
                              padding: const EdgeInsets.fromLTRB(20, 0, 10, 20),
                              itemCount: _supervisors.length,
                              itemBuilder: (context, index) {
                                final item = _supervisors[index];
                                final id = item['id']?.toString() ?? '';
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
                                            Icon(Icons.shield_outlined, size: 14,
                                                color: item['enabled'] == false ? colors.text3 : colors.primary),
                                            const SizedBox(width: 6),
                                            Expanded(
                                              child: Text(item['name']?.toString() ?? '未命名监督器',
                                                  maxLines: 1, overflow: TextOverflow.ellipsis,
                                                  style: TextStyle(fontSize: 11.5, fontWeight: FontWeight.w600, color: colors.text)),
                                            ),
                                          ],
                                        ),
                                        const SizedBox(height: 3),
                                        Text('目标 ${(item['target_session_ids'] as List?)?.length ?? 0} · ${item['mode'] ?? 'remind'}',
                                            style: TextStyle(fontSize: 9.5, color: colors.text3)),
                                        const SizedBox(height: 4),
                                        Wrap(spacing: 5, children: [
                                          Pill(label: item['mode']?.toString() ?? 'remind', tone: Tone.idle),
                                          if (item['auto_pause'] == true) const Pill(label: '自动暂停', tone: Tone.warn),
                                          if (item['enabled'] == false) const Pill(label: '停用', tone: Tone.error),
                                        ]),
                                      ],
                                    ),
                                  ),
                                );
                              },
                            ),
                    ),
                  ],
                ),
              ),
              Expanded(
                child: Padding(
                  padding: const EdgeInsets.fromLTRB(8, 4, 10, 20),
                  child: SurfaceCard(
                    padding: const EdgeInsets.all(14),
                    child: selected == null
                        ? Text('选择监督器查看摘要与操作', style: TextStyle(fontSize: 11, color: colors.text3))
                        : ListView(
                            children: [
                              Row(
                                children: [
                                  Expanded(
                                    child: Text(selected['name']?.toString() ?? '',
                                        style: TextStyle(fontSize: 13, fontWeight: FontWeight.w700, color: colors.text)),
                                  ),
                                  OutlinedButton(onPressed: _busy ? null : () => _edit(selected),
                                      child: const Text('编辑', style: TextStyle(fontSize: 10))),
                                  const SizedBox(width: 6),
                                  OutlinedButton(onPressed: _busy ? null : () => _ask(selected),
                                      child: const Text('提问', style: TextStyle(fontSize: 10))),
                                  const SizedBox(width: 6),
                                  OutlinedButton(onPressed: _busy ? null : () => _delete(selected),
                                      child: const Text('删除', style: TextStyle(fontSize: 10))),
                                ],
                              ),
                              const SizedBox(height: 8),
                              _kv(colors, '模式', selected['mode']?.toString() ?? 'remind'),
                              _kv(colors, '自动暂停', selected['auto_pause'] == true ? '是' : '否'),
                              _kv(colors, '监督会话', _sessionName(selected['session_id']?.toString())),
                              _kv(colors, '目标会话',
                                  (selected['target_session_ids'] as List?)?.map((e) => _sessionName(e?.toString())).join('、') ?? '—'),
                              const SizedBox(height: 12),
                              Text('监督摘要', style: TextStyle(fontSize: 10.5, fontWeight: FontWeight.w700, color: colors.text2)),
                              const SizedBox(height: 5),
                              SelectableText(
                                (_digest == null || _digest!.isEmpty) ? '暂无摘要' : _digest!,
                                style: TextStyle(fontSize: 10.5, color: colors.text2, height: 1.5),
                              ),
                              const SizedBox(height: 8),
                              Align(
                                alignment: Alignment.centerLeft,
                                child: TextButton(
                                  onPressed: () => _loadDigest(selected['id']?.toString() ?? ''),
                                  child: const Text('刷新摘要', style: TextStyle(fontSize: 10)),
                                ),
                              ),
                              const SizedBox(height: 4),
                              Row(
                                children: [
                                  Text('该监督器告警',
                                      style: TextStyle(fontSize: 10.5, fontWeight: FontWeight.w700, color: colors.text2)),
                                  const SizedBox(width: 6),
                                  Text('${_ownAlerts.length} 条',
                                      style: TextStyle(fontSize: 9.5, color: colors.text3)),
                                  const Spacer(),
                                  TextButton(
                                    onPressed: () => _loadSupervisorAlerts(selected['id']?.toString() ?? ''),
                                    child: const Text('刷新', style: TextStyle(fontSize: 10)),
                                  ),
                                ],
                              ),
                              if (_ownAlertsError != null)
                                Row(
                                  crossAxisAlignment: CrossAxisAlignment.start,
                                  children: [
                                    Expanded(
                                      child: Text('该监督器告警读取失败：$_ownAlertsError',
                                          style: TextStyle(fontSize: 9.5, height: 1.5, color: colors.danger)),
                                    ),
                                    TextButton(
                                      onPressed: () => _loadSupervisorAlerts(selected['id']?.toString() ?? ''),
                                      child: const Text('重试', style: TextStyle(fontSize: 10)),
                                    ),
                                  ],
                                )
                              else if (_ownAlerts.isEmpty)
                                Text('该监督器还没有产生告警；全局告警流里可能仍含其他监督器的记录',
                                    style: TextStyle(fontSize: 9.5, height: 1.5, color: colors.text3))
                              else
                                for (final alert in _ownAlerts.take(6))
                                  Padding(
                                    padding: const EdgeInsets.only(bottom: 3),
                                    child: Row(
                                      crossAxisAlignment: CrossAxisAlignment.start,
                                      children: [
                                        Pill(
                                          // 后端告警字段是 severity，level 只作兼容回退。
                                          label: '${alert['severity'] ?? alert['level'] ?? 'info'}',
                                          tone: _alertTone(alert),
                                        ),
                                        const SizedBox(width: 6),
                                        Expanded(
                                          child: Text(
                                            '${alert['message'] ?? alert['title'] ?? alert['kind'] ?? ''}',
                                            maxLines: 2,
                                            overflow: TextOverflow.ellipsis,
                                            style: TextStyle(fontSize: 9.5, height: 1.4, color: colors.text3),
                                          ),
                                        ),
                                      ],
                                    ),
                                  ),
                            ],
                          ),
                  ),
                ),
              ),
              SizedBox(
                width: 340,
                child: Padding(
                  padding: const EdgeInsets.fromLTRB(0, 4, 20, 20),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Row(
                        children: [
                          Expanded(
                            child: Text('告警流', style: TextStyle(fontSize: 11, fontWeight: FontWeight.w700, color: colors.text2)),
                          ),
                          for (final filter in const [
                            ('all', '全部'),
                            ('warn', '警告'),
                            ('error', '严重'),
                          ])
                            Padding(
                              padding: const EdgeInsets.only(left: 4),
                              child: ChoiceChip(
                                label: Text(
                                  '${filter.$2} ${_countLevel(filter.$1)}',
                                  style: const TextStyle(fontSize: 9.5),
                                ),
                                selected: _levelFilter == filter.$1,
                                onSelected: (_) => setState(() => _levelFilter = filter.$1),
                                visualDensity: VisualDensity.compact,
                              ),
                            ),
                        ],
                      ),
                      const SizedBox(height: 4),
                      Row(
                        children: [
                          Expanded(
                            child: Text('近 7 天告警',
                                style: TextStyle(fontSize: 9.5, color: colors.text3)),
                          ),
                          Text('${_alertBuckets.fold<int>(0, (a, b) => a + b)} 条',
                              style: TextStyle(fontSize: 10, fontWeight: FontWeight.w700, color: colors.text2)),
                        ],
                      ),
                      SparkBars(values: _alertBuckets, height: 82),
                      const SizedBox(height: 6),
                      Expanded(
                        child: _visibleAlerts.isEmpty
                            ? Text('暂无告警', style: TextStyle(fontSize: 11, color: colors.text3))
                            : ListView.builder(
                                itemCount: _visibleAlerts.length,
                                itemBuilder: (context, index) {
                                  final alert = _visibleAlerts[index];
                                  final level = _levelOf(alert);
                                  // 后端告警载荷用的是 target_session_id；session_id 仅兼容旧记录。
                                  final targetSession = (alert['target_session_id'] ??
                                          alert['session_id'])
                                      ?.toString();
                                  return Padding(
                                    padding: const EdgeInsets.only(bottom: 6),
                                    child: InkWell(
                                      borderRadius: BorderRadius.circular(8),
                                      // 告警跳转：双击/单击都落到目标会话的工作台。
                                      onTap: targetSession == null || targetSession.isEmpty
                                          ? null
                                          : () async {
                                              widget.store.setPage(0);
                                              await widget.store.selectSession(targetSession);
                                            },
                                      child: SurfaceCard(
                                      raised: true,
                                      padding: const EdgeInsets.all(10),
                                      child: Column(
                                        crossAxisAlignment: CrossAxisAlignment.start,
                                        children: [
                                          Row(
                                            children: [
                                              Pill(
                                                label: level,
                                                tone: level == 'critical' || level == 'error'
                                                    ? Tone.error
                                                    : (level == 'warn' || level == 'warning' ? Tone.warn : Tone.idle),
                                              ),
                                              const SizedBox(width: 6),
                                              Expanded(
                                                child: Text(
                                                  alert['title']?.toString() ?? alert['kind']?.toString() ?? '告警',
                                                  style: TextStyle(fontSize: 11, fontWeight: FontWeight.w600, color: colors.text),
                                                  maxLines: 1,
                                                  overflow: TextOverflow.ellipsis,
                                                ),
                                              ),
                                              Text(relativeTime(alert['created_at']?.toString()),
                                                  style: TextStyle(fontSize: 9, color: colors.text3)),
                                            ],
                                          ),
                                          if (alert['detail'] != null)
                                            Padding(
                                              padding: const EdgeInsets.only(top: 4),
                                              child: Text('${alert['detail']}',
                                                  maxLines: 3, overflow: TextOverflow.ellipsis,
                                                  style: TextStyle(fontSize: 10.5, color: colors.text3)),
                                            ),
                                          if (alert['target_session_id'] != null ||
                                              alert['session_id'] != null)
                                            Padding(
                                              padding: const EdgeInsets.only(top: 3),
                                              child: Text('会话：${_sessionName(
                                                (alert['target_session_id'] ?? alert['session_id'])
                                                    ?.toString())}',
                                                  style: TextStyle(fontSize: 9, color: colors.text3)),
                                            ),
                                        ],
                                      ),
                                    ),
                                    ),
                                  );
                                },
                              ),
                      ),
                    ],
                  ),
                ),
              ),
            ],
          ),
        ),
      ],
    );
  }

  Widget _kv(AppColors colors, String label, String value) => Padding(
        padding: const EdgeInsets.only(bottom: 4),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            SizedBox(width: 72, child: Text(label, style: TextStyle(fontSize: 10, color: colors.text3))),
            Expanded(child: Text(value, style: TextStyle(fontSize: 10.5, color: colors.text2))),
          ],
        ),
      );
}

class _SupervisorDialog extends StatefulWidget {
  const _SupervisorDialog({required this.models, required this.sessions, this.existing});

  final List<ModelConfig> models;
  final List<SessionModel> sessions;
  final Map<String, dynamic>? existing;

  @override
  State<_SupervisorDialog> createState() => _SupervisorDialogState();
}

class _SupervisorDialogState extends State<_SupervisorDialog> {
  late final TextEditingController _name =
      TextEditingController(text: widget.existing?['name']?.toString() ?? '');
  late String _modelId = widget.existing?['model_config_id']?.toString() ??
      (widget.models.isEmpty ? '' : widget.models.first.id);
  late String _mode = widget.existing?['mode']?.toString() ?? 'remind';
  late bool _autoPause = widget.existing?['auto_pause'] == true;
  late final Set<String> _targets = {
    for (final id in (widget.existing?['target_session_ids'] as List? ?? const []))
      id.toString(),
  };

  @override
  void dispose() {
    _name.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    return AlertDialog(
      title: Text(widget.existing == null ? '新建监督器' : '编辑监督器', style: const TextStyle(fontSize: 14)),
      content: SizedBox(
        width: 460,
        child: SingleChildScrollView(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            mainAxisSize: MainAxisSize.min,
            children: [
              TextField(
                controller: _name,
                decoration: const InputDecoration(labelText: '名称', isDense: true, border: OutlineInputBorder()),
                style: const TextStyle(fontSize: 11),
              ),
              const SizedBox(height: 10),
              DropdownButtonFormField<String>(
                initialValue: widget.models.any((m) => m.id == _modelId) ? _modelId : null,
                decoration: const InputDecoration(labelText: '监督模型', isDense: true),
                items: [
                  for (final model in widget.models)
                    DropdownMenuItem(
                      value: model.id,
                      child: Text('${model.displayName} · ${model.modelId}',
                          style: const TextStyle(fontSize: 11), overflow: TextOverflow.ellipsis),
                    ),
                ],
                onChanged: (value) => setState(() => _modelId = value ?? ''),
              ),
              const SizedBox(height: 10),
              DropdownButtonFormField<String>(
                initialValue: _mode,
                decoration: const InputDecoration(labelText: '模式', isDense: true),
                items: const [
                  DropdownMenuItem(value: 'remind', child: Text('提醒 remind', style: TextStyle(fontSize: 11))),
                  DropdownMenuItem(value: 'auto', child: Text('自动 auto', style: TextStyle(fontSize: 11))),
                ],
                onChanged: (value) => setState(() => _mode = value ?? 'remind'),
              ),
              const SizedBox(height: 8),
              CheckboxListTile(
                value: _autoPause,
                dense: true,
                contentPadding: EdgeInsets.zero,
                title: const Text('异常时自动暂停目标会话', style: TextStyle(fontSize: 11)),
                onChanged: (value) => setState(() => _autoPause = value == true),
              ),
              const SizedBox(height: 6),
              Text('被监督会话', style: TextStyle(fontSize: 10.5, fontWeight: FontWeight.w700, color: colors.text2)),
              const SizedBox(height: 4),
              if (widget.sessions.isEmpty)
                Text('暂无可选会话', style: TextStyle(fontSize: 10.5, color: colors.text3))
              else
                ConstrainedBox(
                  constraints: const BoxConstraints(maxHeight: 200),
                  child: SingleChildScrollView(
                    child: Column(
                      children: [
                        for (final session in widget.sessions)
                          CheckboxListTile(
                            value: _targets.contains(session.id),
                            dense: true,
                            contentPadding: EdgeInsets.zero,
                            title: Text('${session.name} · ${session.status}',
                                maxLines: 1, overflow: TextOverflow.ellipsis,
                                style: const TextStyle(fontSize: 10.5)),
                            onChanged: (value) => setState(() {
                              if (value == true) {
                                _targets.add(session.id);
                              } else {
                                _targets.remove(session.id);
                              }
                            }),
                          ),
                      ],
                    ),
                  ),
                ),
            ],
          ),
        ),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.of(context).pop(), child: const Text('取消')),
        FilledButton(
          onPressed: () {
            final name = _name.text.trim();
            if (name.isEmpty || _targets.isEmpty || (_modelId.isEmpty && widget.existing == null)) return;
            Navigator.of(context).pop(<String, dynamic>{
              'name': name,
              if (_modelId.isNotEmpty) 'model_config_id': _modelId,
              'mode': _mode,
              'auto_pause': _autoPause,
              'target_session_ids': _targets.toList(),
            });
          },
          child: Text(widget.existing == null ? '创建' : '保存'),
        ),
      ],
    );
  }
}