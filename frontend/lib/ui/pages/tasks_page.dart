import 'package:material_ui/material_ui.dart';

import '../../core/app_store.dart';
import '../../core/models.dart';
import '../theme.dart';
import '../widgets.dart';

/// Task console plus the human-review surface: uncertain deliveries and
/// interrupted turns are never replayed automatically, a person decides.
class TasksPage extends StatefulWidget {
  const TasksPage({super.key, required this.store});

  final AppStore store;

  @override
  State<TasksPage> createState() => _TasksPageState();
}

class _TasksPageState extends State<TasksPage> with SingleTickerProviderStateMixin {
  late final TabController _tabs = TabController(length: 2, vsync: this);

  List<TaskModel> _tasks = const [];
  String? _selectedId;
  Map<String, dynamic>? _budget;
  List<Map<String, dynamic>> _turns = const [];
  List<Map<String, dynamic>> _deliveries = const [];
  List<Map<String, dynamic>> _budgetEvents = const [];
  Map<String, dynamic>? _detail;
  Map<String, dynamic>? _usage;
  List<String> _taskSessionIds = const [];

  List<Map<String, dynamic>> _recoveryTasks = const [];
  List<Map<String, dynamic>> _uncertain = const [];
  List<Map<String, dynamic>> _verifications = const [];
  List<Map<String, dynamic>> _actions = const [];
  List<Map<String, dynamic>> _effects = const [];
  String? _selectedDeliveryId;
  bool _force = false;

  String? _error;
  bool _busy = false;
  bool _bootLoaded = false;

  /// Collaboration tasks carry `{max_deliveries: n}` only; those are not
  /// execution budgets and should not hide a task with real token/step caps.
  static bool _hasBudgetLimits(TaskModel task) => const [
        'max_tokens',
        'max_model_calls',
        'max_tool_calls',
        'max_wall_seconds',
      ].any(task.budget.containsKey);

  static const _usageKeys = {
    'max_tokens': 'total_tokens',
    'max_model_calls': 'model_calls',
    'max_tool_calls': 'tool_calls',
    'max_wall_seconds': 'wall_seconds',
  };
  static const _budgetLabels = {
    'max_tokens': 'Token',
    'max_model_calls': '模型调用',
    'max_tool_calls': '工具调用',
    'max_wall_seconds': '持续时间(秒)',
  };

  @override
  void initState() {
    super.initState();
    widget.store.addListener(_onStoreReady);
    _load();
  }

  @override
  void dispose() {
    widget.store.removeListener(_onStoreReady);
    _tabs.dispose();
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
      final tasks = await api.tasks();
      if (!mounted) return;
      setState(() {
        _tasks = tasks;
        _error = null;
        if (_selectedId == null || !tasks.any((t) => t.id == _selectedId)) {
          // Prefer a task with real budget limits so the budget surface is
          // visible by default instead of an unbudgeted collaboration task.
          _selectedId = tasks.isEmpty
              ? null
              : tasks.firstWhere(_hasBudgetLimits, orElse: () => tasks.first).id;
        }
      });
      if (_selectedId != null) await _loadDetail(_selectedId!);
      await _loadRecovery();
    } catch (error) {
      if (!mounted) return;
      setState(() => _error = '$error');
    }
  }

  Future<void> _loadDetail(String id) async {
    final api = widget.store.api;
    if (api == null) return;
    Map<String, dynamic>? budget;
    Map<String, dynamic>? detail;
    Map<String, dynamic>? usage;
    var taskSessionIds = <String>[];
    var turns = <Map<String, dynamic>>[];
    var deliveries = <Map<String, dynamic>>[];
    var events = <Map<String, dynamic>>[];
    try {
      budget = await api.taskBudget(id);
    } catch (_) {
      budget = null;
    }
    try {
      detail = await api.task(id);
    } catch (_) {
      detail = null;
    }
    try {
      usage = await api.taskUsage(id);
    } catch (_) {
      usage = null;
    }
    try {
      taskSessionIds = await api.taskSessions(id);
    } catch (_) {}
    try {
      turns = await api.taskTurns(id);
    } catch (_) {}
    try {
      deliveries = await api.taskDeliveries(id);
    } catch (_) {}
    try {
      events = await api.taskBudgetEvents(id);
    } catch (_) {}
    if (!mounted) return;
    setState(() {
      _budget = budget;
      _detail = detail;
      _usage = usage;
      _taskSessionIds = taskSessionIds;
      _turns = turns;
      _deliveries = deliveries;
      _budgetEvents = events;
    });
  }

  Future<void> _loadRecovery() async {
    final api = widget.store.api;
    if (api == null) return;
    var recoveryTasks = <Map<String, dynamic>>[];
    var uncertain = <Map<String, dynamic>>[];
    var verifications = <Map<String, dynamic>>[];
    try {
      recoveryTasks = await api.tasksNeedingRecovery();
    } catch (_) {}
    try {
      uncertain = await api.uncertainDeliveries();
    } catch (_) {}
    try {
      verifications = await api.pendingVerifications();
    } catch (_) {}
    var actions = <Map<String, dynamic>>[];
    var effects = <Map<String, dynamic>>[];
    // 首屏时 _selectedDeliveryId 还没落定；用局部 id 加载，否则第一次进来
    // 既看不到处置历史，也看不到副作用明细。
    final selectedId = _selectedDeliveryId ??
        (uncertain.isEmpty ? null : uncertain.first['id']?.toString());
    if (selectedId != null && uncertain.any((d) => d['id'] == selectedId)) {
      try {
        actions = await api.recoveryActions(selectedId);
      } catch (_) {}
      try {
        effects = await api.recoveryEffects(selectedId);
      } catch (_) {}
    }
    if (!mounted) return;
    setState(() {
      _recoveryTasks = recoveryTasks;
      _uncertain = uncertain;
      _verifications = verifications;
      _actions = actions;
      _effects = effects;
      _selectedDeliveryId = selectedId;
    });
  }

  Future<void> _selectTask(String id) async {
    setState(() => _selectedId = id);
    await _loadDetail(id);
  }

  Future<void> _act(String action) async {
    final api = widget.store.api;
    final id = _selectedId;
    if (api == null || id == null || _busy) return;
    if (action == 'cancel') {
      final confirmed = await _confirm('取消任务', '取消后该任务关联的协作会停止，确定继续？');
      if (!confirmed) return;
    }
    setState(() => _busy = true);
    try {
      switch (action) {
        case 'pause':
          await api.post('/tasks/$id/pause');
        case 'cancel':
          await api.post('/tasks/$id/cancel');
      }
      await _load();
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _resume(String taskId) async {
    final api = widget.store.api;
    if (api == null || _busy) return;
    var action = '';
    var percent = 50;
    final blocked = _budget?['blocked'] == true;
    if (blocked) {
      final choice = await showDialog<_BudgetChoice>(
        context: context,
        builder: (context) => const _BudgetRecoveryDialog(),
      );
      if (choice == null) return;
      action = choice.action;
      percent = choice.percent;
    }
    setState(() => _busy = true);
    try {
      await api.post('/tasks/$taskId/resume', body: {
        'budget_action': action.isEmpty ? null : action,
        'budget_percent': percent,
      });
      await _load();
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _resolveDelivery(String action) async {
    final api = widget.store.api;
    final id = _selectedDeliveryId;
    if (api == null || id == null || _busy) return;
    if (action == 'requeue') {
      final confirmed = await _confirm('重新排队投递', _requeueWarning());
      if (!confirmed) return;
    }
    setState(() => _busy = true);
    try {
      await api.post('/recovery/$id/resolve', body: {
        'action': action,
        'force': _force,
        'note': action == 'discard' ? '用户放弃恢复' : null,
      });
      _force = false;
      await _loadRecovery();
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _resolveVerification(String turnId, String status) async {
    final api = widget.store.api;
    if (api == null || _busy) return;
    setState(() => _busy = true);
    try {
      await api.post('/verifications/$turnId/resolve', body: {'status': status});
      await _loadRecovery();
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  /// 已结束的副作用状态；其余（started/uncertain/requeued）都要人工确认。
  static const _settledEffectStates = {'completed', 'failed', 'denied', 'discarded'};

  String _requeueWarning() {
    if (_effects.isEmpty) {
      return '没有记录到外部副作用。重新投递会再次触发模型调用。';
    }
    final risky = _effects
        .where((effect) => !_settledEffectStates.contains('${effect['status']}'))
        .map((effect) => '${effect['tool_name'] ?? '?'}(${effect['status'] ?? '?'})')
        .toList();
    if (risky.isEmpty) {
      return '共 ${_effects.length} 条外部副作用记录，均已结束。重新投递会再次触发模型调用；'
          '写操作按幂等键复用，非写操作仍可能重复执行。';
    }
    return '共 ${_effects.length} 条外部副作用记录，其中 ${risky.length} 条未完成或状态未知：'
        '${risky.join('、')}。请先到外部系统核实，再决定是否重投。';
  }

  Widget _effectsBlock(AppColors colors) {
    final risky = _effects
        .where((effect) => !_settledEffectStates.contains('${effect['status']}'))
        .length;
    return Container(
      margin: const EdgeInsets.only(bottom: 6),
      padding: const EdgeInsets.all(8),
      decoration: BoxDecoration(
        color: colors.surface,
        borderRadius: BorderRadius.circular(8),
        border: Border.all(color: risky > 0 ? colors.danger : colors.lineSoft),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            '外部副作用（${_effects.length}）',
            style: TextStyle(fontSize: 10.5, fontWeight: FontWeight.w700, color: colors.text2),
          ),
          if (_effects.isEmpty)
            Text(
              '无记录：该投递没有留下外部写操作',
              style: TextStyle(fontSize: 9.5, color: colors.text3),
            )
          else
            ..._effects.take(5).map((effect) {
              final status = '${effect['status'] ?? '?'}';
              final settled = _settledEffectStates.contains(status);
              return Padding(
                padding: const EdgeInsets.only(top: 3),
                child: Text(
                  '${effect['tool_name'] ?? '?'} · $status · ${effect['policy'] ?? '?'}'
                  '${effect['error'] != null ? ' · ${effect['error']}' : ''}',
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(fontSize: 9, color: settled ? colors.text3 : colors.danger),
                ),
              );
            }),
          if (risky > 0)
            Padding(
              padding: const EdgeInsets.only(top: 4),
              child: Text(
                '$risky 条未完成/未知：重投前需人工确认外部状态',
                style: TextStyle(fontSize: 9, color: colors.danger),
              ),
            ),
        ],
      ),
    );
  }

  Future<bool> _confirm(String title, String detail) async {    final result = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text(title, style: const TextStyle(fontSize: 14)),
        content: Text(detail, style: const TextStyle(fontSize: 12)),
        actions: [
          TextButton(onPressed: () => Navigator.of(context).pop(false), child: const Text('取消')),
          FilledButton(onPressed: () => Navigator.of(context).pop(true), child: const Text('确认')),
        ],
      ),
    );
    return result == true;
  }

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    final running = _tasks.where((t) => t.status == 'running').length;
    final paused = _tasks.where((t) => t.status == 'paused').length;
    final blocked = _tasks.where((t) => t.progress['budget_blocked'] == true).length;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(20, 16, 20, 4),
          child: Row(
            children: [
              Expanded(
                child: SectionHeader(
                  title: '任务',
                  subtitle: '${_tasks.length} 个任务 · ${_recoveryTasks.length} 待恢复 · ${_uncertain.length} 未确认投递',
                ),
              ),
              IconButton(onPressed: _busy ? null : _load, icon: const Icon(Icons.refresh, size: 17)),
            ],
          ),
        ),
        Padding(
          padding: const EdgeInsets.fromLTRB(20, 4, 20, 8),
          child: Row(
            children: [
              Expanded(child: StatCard(label: '总数', value: '${_tasks.length}')),
              const SizedBox(width: 10),
              Expanded(child: StatCard(label: '运行中', value: '$running', tone: Tone.live)),
              const SizedBox(width: 10),
              Expanded(child: StatCard(label: '暂停', value: '$paused', tone: Tone.warn)),
              const SizedBox(width: 10),
              Expanded(child: StatCard(label: '预算阻塞', value: '$blocked', tone: blocked > 0 ? Tone.error : Tone.idle)),
            ],
          ),
        ),
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: 20),
          child: TabBar(
            controller: _tabs,
            isScrollable: true,
            tabAlignment: TabAlignment.start,
            labelStyle: const TextStyle(fontSize: 11.5),
            tabs: [
              const Tab(text: '任务列表'),
              Tab(text: '恢复与核验 (${_recoveryTasks.length + _uncertain.length + _verifications.length})'),
            ],
          ),
        ),
        if (_error != null)
          Padding(
            padding: const EdgeInsets.fromLTRB(20, 6, 20, 0),
            child: Row(
              children: [
                Expanded(child: Text(_error!, style: TextStyle(fontSize: 11, color: colors.danger))),
                TextButton(onPressed: () => setState(() => _error = null), child: const Text('关闭', style: TextStyle(fontSize: 10))),
              ],
            ),
          ),
        Expanded(
          child: TabBarView(
            controller: _tabs,
            children: [
              _tasksTab(colors),
              _recoveryTab(colors),
            ],
          ),
        ),
      ],
    );
  }

  Widget _tasksTab(AppColors colors) {
    if (_tasks.isEmpty) {
      return const EmptyState(icon: Icons.checklist_rtl, title: '暂无任务', detail: '任务由协作与预算驱动，可在会话中创建');
    }
    final selected = _tasks.where((t) => t.id == _selectedId).cast<TaskModel?>().firstOrNull;
    return Row(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Expanded(
          flex: 3,
          child: ListView.builder(
            padding: const EdgeInsets.fromLTRB(20, 10, 10, 20),
            itemCount: _tasks.length,
            itemBuilder: (context, index) {
              final task = _tasks[index];
              return GestureDetector(
                onTap: () => _selectTask(task.id),
                child: Container(
                  margin: const EdgeInsets.only(bottom: 6),
                  padding: const EdgeInsets.all(11),
                  decoration: BoxDecoration(
                    color: task.id == _selectedId ? colors.surface2 : colors.surface,
                    borderRadius: BorderRadius.circular(9),
                    border: Border.all(color: colors.lineSoft),
                  ),
                  child: Row(
                    children: [
                      Dot(tone: _tone(task.status), size: 7),
                      const SizedBox(width: 8),
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(task.title, maxLines: 1, overflow: TextOverflow.ellipsis,
                                style: TextStyle(fontSize: 12, fontWeight: FontWeight.w600, color: colors.text)),
                            if (task.goal.isNotEmpty)
                              Text(task.goal, maxLines: 1, overflow: TextOverflow.ellipsis,
                                  style: TextStyle(fontSize: 10, color: colors.text3)),
                          ],
                        ),
                      ),
                      if (task.progress['budget_blocked'] == true) ...[
                        const Pill(label: '预算', tone: Tone.error),
                        const SizedBox(width: 6),
                      ],
                      Pill(label: task.status, tone: _tone(task.status)),
                    ],
                  ),
                ),
              );
            },
          ),
        ),
        Expanded(
          flex: 4,
          child: Padding(
            padding: const EdgeInsets.fromLTRB(0, 10, 20, 20),
            child: SurfaceCard(
              padding: EdgeInsets.zero,
              child: selected == null
                  ? Padding(padding: const EdgeInsets.all(14), child: Text('选择任务查看详情', style: TextStyle(fontSize: 11, color: colors.text3)))
                  : ListView(
                      padding: const EdgeInsets.all(14),
                      children: [
                        Text(selected.title, style: TextStyle(fontSize: 13, fontWeight: FontWeight.w700, color: colors.text)),
                        const SizedBox(height: 4),
                        Wrap(spacing: 6, children: [
                          Pill(label: selected.status, tone: _tone(selected.status)),
                          if (_budget?['blocked'] == true) const Pill(label: '预算已阻塞', tone: Tone.error),
                          Pill(label: '负责人 ${_ownerName(selected.ownerSessionId)}', tone: Tone.idle),
                          Pill(label: '进度 ${_percent(selected)}%', tone: Tone.brand),
                        ]),
                        const SizedBox(height: 6),
                        Text('ID：${selected.id}', style: TextStyle(fontSize: 9.5, color: colors.text3)),
                        if (selected.goal.isNotEmpty) ...[
                          const SizedBox(height: 8),
                          Text('目标', style: TextStyle(fontSize: 10, fontWeight: FontWeight.w700, color: colors.text2)),
                          Text(selected.goal, style: TextStyle(fontSize: 11, color: colors.text)),
                        ],
                        if (selected.progress['recovery_reason'] != null) ...[
                          const SizedBox(height: 6),
                          Text('恢复原因：${selected.progress['recovery_reason']}',
                              style: TextStyle(fontSize: 10.5, color: colors.warning)),
                        ],
                        if (selected.progress['budget_block_reason'] != null) ...[
                          const SizedBox(height: 6),
                          Text('${selected.progress['budget_block_reason']}',
                              style: TextStyle(fontSize: 10.5, color: colors.danger)),
                        ],
                        const SizedBox(height: 12),
                        Text('预算', style: TextStyle(fontSize: 10, fontWeight: FontWeight.w700, color: colors.text2)),
                        const SizedBox(height: 6),
                        ..._budgetRows(colors),
                        const SizedBox(height: 12),
                        Text('用量', style: TextStyle(fontSize: 10, fontWeight: FontWeight.w700, color: colors.text2)),
                        const SizedBox(height: 4),
                        ..._usageRows(colors),
                        const SizedBox(height: 12),
                        _section(
                          colors,
                          '参与会话 (${_taskSessionIds.length})',
                          _taskSessionIds.isEmpty
                              ? const ['未关联会话']
                              : _taskSessionIds.map(_ownerName).toList(),
                        ),
                        const SizedBox(height: 8),
                        _section(colors, '约束 (${_detailMap('constraints').length})', _detailRows('constraints')),
                        const SizedBox(height: 8),
                        _section(colors, '验收 (${_detailMap('acceptance').length})', _detailRows('acceptance')),
                        const SizedBox(height: 12),
                        _section(colors, 'Turn (${_turns.length})',
                            _turns.take(6).map((t) => '${t['id']} · ${t['status']}').toList()),
                        const SizedBox(height: 8),
                        _section(colors, '投递 (${_deliveries.length})',
                            _deliveries.take(6).map((d) => '${d['id']} · ${d['status']}').toList()),
                        const SizedBox(height: 8),
                        _section(colors, '预算事件 (${_budgetEvents.length})',
                            _budgetEvents.take(6).map((e) => '${e['kind'] ?? e['action']} · ${e['created_at'] ?? ''}').toList()),
                        const SizedBox(height: 14),
                        Wrap(
                          spacing: 8,
                          runSpacing: 8,
                          children: [
                            OutlinedButton(
                              onPressed: _busy || selected.status == 'paused' ? null : () => _act('pause'),
                              child: const Text('暂停', style: TextStyle(fontSize: 11)),
                            ),
                            FilledButton(
                              onPressed: _busy || selected.status == 'completed' || selected.status == 'cancelled'
                                  ? null
                                  : () => _resume(selected.id),
                              child: const Text('恢复', style: TextStyle(fontSize: 11)),
                            ),
                            OutlinedButton(
                              onPressed: _busy || selected.status == 'cancelled' ? null : () => _act('cancel'),
                              child: const Text('取消', style: TextStyle(fontSize: 11)),
                            ),
                          ],
                        ),
                      ],
                    ),
            ),
          ),
        ),
      ],
    );
  }

  List<Widget> _budgetRows(AppColors colors) {
    final budget = _budget;
    final limits = (budget?['limits'] as Map?)?.cast<String, dynamic>() ?? const {};
    final usage = (budget?['usage'] as Map?)?.cast<String, dynamic>() ?? const {};
    if (budget == null) {
      return [Text('预算信息不可用', style: TextStyle(fontSize: 10.5, color: colors.text3))];
    }
    if (limits.isEmpty) {
      return [Text('未设置预算', style: TextStyle(fontSize: 10.5, color: colors.text3))];
    }
    final exceeded = ((budget['exceeded'] as List?) ?? const [])
        .whereType<Map>()
        .map((e) => e['label']?.toString() ?? e['kind']?.toString() ?? '')
        .toList();
    return [
      for (final entry in limits.entries)
        Padding(
          padding: const EdgeInsets.only(bottom: 7),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  Expanded(
                    child: Text(_budgetLabels[entry.key] ?? entry.key,
                        style: TextStyle(fontSize: 10, color: colors.text2)),
                  ),
                  Text('${_num(usage[_usageKeys[entry.key] ?? entry.key])} / ${_num(entry.value)}',
                      style: TextStyle(fontSize: 9.5, color: colors.text3)),
                ],
              ),
              const SizedBox(height: 3),
              ClipRRect(
                borderRadius: BorderRadius.circular(4),
                child: LinearProgressIndicator(
                  value: _ratio(usage[_usageKeys[entry.key] ?? entry.key], entry.value),
                  minHeight: 5,
                  backgroundColor: colors.surface3,
                  color: _ratio(usage[_usageKeys[entry.key] ?? entry.key], entry.value) >= 1
                      ? colors.danger
                      : colors.primary,
                ),
              ),
            ],
          ),
        ),
      if (exceeded.isNotEmpty)
        Text('已超限：${exceeded.join('、')}', style: TextStyle(fontSize: 10, color: colors.danger)),
    ];
  }

  double _ratio(dynamic observed, dynamic limit) {
    final o = (observed as num?)?.toDouble() ?? 0;
    final l = (limit as num?)?.toDouble() ?? 0;
    if (l <= 0) return 0;
    return (o / l).clamp(0.0, 1.0);
  }

  String _num(dynamic value) {
    if (value is num) {
      if (value == value.roundToDouble()) return value.round().toString();
      return value.toStringAsFixed(2);
    }
    return '0';
  }

  Map<String, dynamic> _detailMap(String key) {
    final raw = _detail?[key];
    return raw is Map ? raw.cast<String, dynamic>() : const {};
  }

  /// 约束与验收是后端 Task 实体里的自由字段（`{key: value}` 或 `{key: [..]}`），
  /// 这里只做一行一条的可读展开，不猜语义。
  List<String> _detailRows(String key) {
    final data = _detailMap(key);
    if (data.isEmpty) return const ['未设置'];
    return data.entries.map((entry) {
      final value = '${entry.value}'.replaceAll('\n', ' ');
      return '${entry.key}：${value.length > 120 ? '${value.substring(0, 120)}…' : value}';
    }).toList();
  }

  List<Widget> _usageRows(AppColors colors) {
    final usage = _usage;
    if (usage == null) {
      return [
        Text('用量数据不可用（接口未返回）', style: TextStyle(fontSize: 10, color: colors.text3)),
      ];
    }
    return [
      Text(
        '轮次 ${_num(usage['turn_count'])} · 模型调用 ${_num(usage['model_calls'])}',
        style: TextStyle(fontSize: 10, color: colors.text3),
      ),
      Text(
        'Token ${_num(usage['total_tokens'])} · 工具调用 ${_num(usage['tool_calls'])} · 投递 ${_num(usage['delivery_count'])}',
        style: TextStyle(fontSize: 10, color: colors.text3),
      ),
    ];
  }

  Widget _section(AppColors colors, String title, List<String> rows) {    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(title, style: TextStyle(fontSize: 10, fontWeight: FontWeight.w700, color: colors.text2)),
        if (rows.isEmpty)
          Text('—', style: TextStyle(fontSize: 10, color: colors.text3))
        else
          for (final row in rows)
            Text(row, maxLines: 1, overflow: TextOverflow.ellipsis,
                style: TextStyle(fontSize: 10, color: colors.text3)),
      ],
    );
  }

  Widget _recoveryTab(AppColors colors) {
    return Row(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Expanded(child: _recoveryTasksColumn(colors)),
        const SizedBox(width: 8),
        Expanded(child: _uncertainColumn(colors)),
        const SizedBox(width: 8),
        Expanded(child: _verificationColumn(colors)),
      ],
    );
  }

  Widget _recoveryTasksColumn(AppColors colors) {
    return Padding(
      padding: const EdgeInsets.fromLTRB(20, 10, 0, 20),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text('待恢复任务', style: TextStyle(fontSize: 11, fontWeight: FontWeight.w700, color: colors.text2)),
          const SizedBox(height: 6),
          if (_recoveryTasks.isEmpty)
            Text('没有需要恢复的任务', style: TextStyle(fontSize: 10.5, color: colors.text3))
          else
            Expanded(
              child: ListView.builder(
                itemCount: _recoveryTasks.length,
                itemBuilder: (context, index) {
                  final task = _recoveryTasks[index];
                  final id = task['id']?.toString() ?? '';
                  return Padding(
                    padding: const EdgeInsets.only(bottom: 6),
                    child: SurfaceCard(
                      padding: const EdgeInsets.all(10),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(task['title']?.toString() ?? id,
                              maxLines: 1, overflow: TextOverflow.ellipsis,
                              style: TextStyle(fontSize: 11.5, fontWeight: FontWeight.w600, color: colors.text)),
                          Text(task['status']?.toString() ?? '',
                              style: TextStyle(fontSize: 9.5, color: colors.text3)),
                          const SizedBox(height: 6),
                          Row(
                            children: [
                              FilledButton(
                                onPressed: _busy ? null : () => _resume(id),
                                child: const Text('恢复', style: TextStyle(fontSize: 10)),
                              ),
                              const SizedBox(width: 6),
                              TextButton(
                                onPressed: () => _selectTask(id),
                                child: const Text('详情', style: TextStyle(fontSize: 10)),
                              ),
                            ],
                          ),
                        ],
                      ),
                    ),
                  );
                },
              ),
            ),
        ],
      ),
    );
  }

  Widget _uncertainColumn(AppColors colors) {
    return Padding(
      padding: const EdgeInsets.fromLTRB(0, 10, 0, 20),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text('未确认投递', style: TextStyle(fontSize: 11, fontWeight: FontWeight.w700, color: colors.text2)),
          const SizedBox(height: 6),
          if (_uncertain.isEmpty)
            Text('没有 uncertain 投递', style: TextStyle(fontSize: 10.5, color: colors.text3))
          else ...[
            Expanded(
              child: ListView.builder(
                itemCount: _uncertain.length,
                itemBuilder: (context, index) {
                  final delivery = _uncertain[index];
                  final id = delivery['id']?.toString() ?? '';
                  final selected = id == _selectedDeliveryId;
                  return GestureDetector(
                    onTap: () async {
                      setState(() => _selectedDeliveryId = id);
                      await _loadRecovery();
                    },
                    child: Container(
                      margin: const EdgeInsets.only(bottom: 5),
                      padding: const EdgeInsets.all(9),
                      decoration: BoxDecoration(
                        color: selected ? colors.surface2 : colors.surface,
                        borderRadius: BorderRadius.circular(8),
                        border: Border.all(color: selected ? colors.primary : colors.lineSoft),
                      ),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(id, maxLines: 1, overflow: TextOverflow.ellipsis,
                              style: TextStyle(fontSize: 10.5, color: colors.text)),
                          Text('→ ${delivery['recipient_session_id'] ?? ''}',
                              maxLines: 1, overflow: TextOverflow.ellipsis,
                              style: TextStyle(fontSize: 9.5, color: colors.text3)),
                          if (delivery['error'] != null)
                            Text('${delivery['error']}', maxLines: 2, overflow: TextOverflow.ellipsis,
                                style: TextStyle(fontSize: 9, color: colors.danger)),
                        ],
                      ),
                    ),
                  );
                },
              ),
            ),
            _effectsBlock(colors),
            CheckboxListTile(
              value: _force,
              dense: true,
              contentPadding: EdgeInsets.zero,
              title: const Text('已人工核验外部副作用，允许强制重投', style: TextStyle(fontSize: 9.5)),
              onChanged: (value) => setState(() => _force = value == true),
            ),
            Row(
              children: [
                Expanded(
                  child: OutlinedButton(
                    onPressed: _busy || _selectedDeliveryId == null ? null : () => _resolveDelivery('requeue'),
                    child: const Text('重新排队', style: TextStyle(fontSize: 10)),
                  ),
                ),
                const SizedBox(width: 6),
                Expanded(
                  child: OutlinedButton(
                    onPressed: _busy || _selectedDeliveryId == null ? null : () => _resolveDelivery('accept'),
                    child: const Text('确认完成', style: TextStyle(fontSize: 10)),
                  ),
                ),
                const SizedBox(width: 6),
                Expanded(
                  child: OutlinedButton(
                    onPressed: _busy || _selectedDeliveryId == null ? null : () => _resolveDelivery('discard'),
                    child: const Text('放弃', style: TextStyle(fontSize: 10)),
                  ),
                ),
              ],
            ),
            if (_actions.isNotEmpty)
              Padding(
                padding: const EdgeInsets.only(top: 6),
                child: Text(
                  _actions.map((a) => '${a['created_at'] ?? ''} · ${a['action']} · ${a['before_status'] ?? ''}→${a['after_status'] ?? ''}').join('\n'),
                  style: TextStyle(fontSize: 9, color: colors.text3),
                  maxLines: 4,
                  overflow: TextOverflow.ellipsis,
                ),
              ),
          ],
        ],
      ),
    );
  }

  Widget _verificationColumn(AppColors colors) {
    return Padding(
      padding: const EdgeInsets.fromLTRB(0, 10, 20, 20),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text('Turn 人工核验', style: TextStyle(fontSize: 11, fontWeight: FontWeight.w700, color: colors.text2)),
          const SizedBox(height: 6),
          if (_verifications.isEmpty)
            Text('没有待核验的中断 Turn', style: TextStyle(fontSize: 10.5, color: colors.text3))
          else
            Expanded(
              child: ListView.builder(
                itemCount: _verifications.length,
                itemBuilder: (context, index) {
                  final row = _verifications[index];
                  final turnId = row['turn_id']?.toString() ?? '';
                  return Padding(
                    padding: const EdgeInsets.only(bottom: 6),
                    child: SurfaceCard(
                      padding: const EdgeInsets.all(10),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(turnId, maxLines: 1, overflow: TextOverflow.ellipsis,
                              style: TextStyle(fontSize: 10.5, color: colors.text)),
                          Text('${row['reason'] ?? ''}', maxLines: 2, overflow: TextOverflow.ellipsis,
                              style: TextStyle(fontSize: 9.5, color: colors.text3)),
                          const SizedBox(height: 6),
                          Wrap(
                            spacing: 5,
                            runSpacing: 4,
                            children: [
                              OutlinedButton(
                                onPressed: _busy ? null : () => _resolveVerification(turnId, 'confirmed_done'),
                                child: const Text('已完成', style: TextStyle(fontSize: 9.5)),
                              ),
                              OutlinedButton(
                                onPressed: _busy ? null : () => _resolveVerification(turnId, 'confirmed_not_done'),
                                child: const Text('未执行', style: TextStyle(fontSize: 9.5)),
                              ),
                              OutlinedButton(
                                onPressed: _busy ? null : () => _resolveVerification(turnId, 'abandoned'),
                                child: const Text('终止链', style: TextStyle(fontSize: 9.5)),
                              ),
                            ],
                          ),
                        ],
                      ),
                    ),
                  );
                },
              ),
            ),
        ],
      ),
    );
  }

  Tone _tone(String status) => switch (status) {
        'running' => Tone.live,
        'paused' => Tone.warn,
        'cancelled' || 'failed' => Tone.error,
        _ => Tone.idle,
      };

  /// Owner session display name; legacy rendered `—` when unowned.
  String _ownerName(String? ownerSessionId) {
    if (ownerSessionId == null || ownerSessionId.isEmpty) return '—';
    for (final session in widget.store.sessions) {
      if (session.id == ownerSessionId) return session.name;
    }
    return ownerSessionId;
  }

  int _percent(TaskModel task) {
    final raw = task.progress['percent'];
    if (raw is num) return raw.toInt();
    return int.tryParse('${raw ?? ''}') ?? 0;
  }
}

class _BudgetChoice {
  _BudgetChoice(this.action, this.percent);

  final String action;
  final int percent;
}

class _BudgetRecoveryDialog extends StatefulWidget {
  const _BudgetRecoveryDialog();

  @override
  State<_BudgetRecoveryDialog> createState() => _BudgetRecoveryDialogState();
}

class _BudgetRecoveryDialogState extends State<_BudgetRecoveryDialog> {
  String _action = 'extend';
  int _percent = 50;

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: const Text('任务预算已超限', style: TextStyle(fontSize: 14)),
      content: SizedBox(
        width: 420,
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text('请选择明确的处理方式；追加只影响本任务并记录预算事件。',
                style: TextStyle(fontSize: 11)),
            const SizedBox(height: 12),
            DropdownButtonFormField<String>(
              initialValue: _action,
              decoration: const InputDecoration(labelText: '处理方式', isDense: true),
              items: const [
                DropdownMenuItem(value: 'extend', child: Text('追加预算（提高已超限上限）', style: TextStyle(fontSize: 11))),
                DropdownMenuItem(value: 'remove', child: Text('解除该任务的预算限制', style: TextStyle(fontSize: 11))),
                DropdownMenuItem(value: 'cancel', child: Text('结束该任务', style: TextStyle(fontSize: 11))),
              ],
              onChanged: (value) => setState(() => _action = value ?? 'extend'),
            ),
            if (_action == 'extend') ...[
              const SizedBox(height: 12),
              Row(
                children: [
                  const Text('追加比例', style: TextStyle(fontSize: 11)),
                  const SizedBox(width: 10),
                  DropdownButton<int>(
                    value: _percent,
                    items: const [
                      DropdownMenuItem(value: 25, child: Text('25%', style: TextStyle(fontSize: 11))),
                      DropdownMenuItem(value: 50, child: Text('50%', style: TextStyle(fontSize: 11))),
                      DropdownMenuItem(value: 100, child: Text('100%', style: TextStyle(fontSize: 11))),
                      DropdownMenuItem(value: 200, child: Text('200%', style: TextStyle(fontSize: 11))),
                    ],
                    onChanged: (value) => setState(() => _percent = value ?? 50),
                  ),
                ],
              ),
            ],
          ],
        ),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.of(context).pop(), child: const Text('取消')),
        FilledButton(
          onPressed: () => Navigator.of(context).pop(_BudgetChoice(_action, _percent)),
          child: const Text('确认'),
        ),
      ],
    );
  }
}