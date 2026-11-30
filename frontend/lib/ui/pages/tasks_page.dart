import 'package:flutter/material.dart';

import '../../core/app_store.dart';
import '../../core/models.dart';
import '../theme.dart';
import '../widgets.dart';

class TasksPage extends StatefulWidget {
  const TasksPage({super.key, required this.store});

  final AppStore store;

  @override
  State<TasksPage> createState() => _TasksPageState();
}

class _TasksPageState extends State<TasksPage> {
  List<TaskModel> _tasks = const [];
  String? _selectedId;
  Map<String, dynamic>? _budget;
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
      final tasks = await api.tasks();
      if (!mounted) return;
      setState(() {
        _tasks = tasks;
        _error = null;
        _selectedId ??= tasks.isEmpty ? null : tasks.first.id;
      });
      if (_selectedId != null) await _loadBudget(_selectedId!);
    } catch (error) {
      if (!mounted) return;
      setState(() => _error = '$error');
    }
  }

  Future<void> _loadBudget(String id) async {
    final api = widget.store.api;
    if (api == null) return;
    try {
      final budget = await api.get('/tasks/$id/budget');
      if (!mounted) return;
      setState(() => _budget = (budget as Map?)?.cast<String, dynamic>());
    } catch (_) {
      // Budget data is optional for tasks without limits.
    }
  }

  Future<void> _act(String action) async {
    final api = widget.store.api;
    final id = _selectedId;
    if (api == null || id == null || _busy) return;
    setState(() => _busy = true);
    try {
      switch (action) {
        case 'pause':
          await api.post('/tasks/$id/pause');
        case 'resume':
          await api.post('/tasks/$id/resume', body: {});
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

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    final running = _tasks.where((t) => t.status == 'running').length;
    final paused = _tasks.where((t) => t.status == 'paused').length;
    final blocked = _tasks.where((t) => t.progress['budget_blocked'] == true).length;
    final selected = _tasks.where((t) => t.id == _selectedId).cast<TaskModel?>().firstOrNull;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(20, 16, 20, 4),
          child: Row(
            children: [
              Expanded(child: SectionHeader(title: '任务', subtitle: '${_tasks.length} 个任务')),
              IconButton(onPressed: _load, icon: const Icon(Icons.refresh, size: 17)),
            ],
          ),
        ),
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: 20),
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
        if (_error != null)
          Padding(
            padding: const EdgeInsets.fromLTRB(20, 8, 20, 0),
            child: Text(_error!, style: TextStyle(fontSize: 11, color: colors.danger)),
          ),
        const SizedBox(height: 10),
        Expanded(
          child: _tasks.isEmpty
              ? const EmptyState(icon: Icons.checklist_rtl, title: '暂无任务', detail: '任务由协作与预算驱动，可在会话中创建')
              : Row(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Expanded(
                      flex: 3,
                      child: ListView.builder(
                        padding: const EdgeInsets.fromLTRB(20, 0, 10, 20),
                        itemCount: _tasks.length,
                        itemBuilder: (context, index) {
                          final task = _tasks[index];
                          return GestureDetector(
                            onTap: () {
                              setState(() => _selectedId = task.id);
                              _loadBudget(task.id);
                            },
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
                                  Pill(label: task.status, tone: _tone(task.status)),
                                ],
                              ),
                            ),
                          );
                        },
                      ),
                    ),
                    Expanded(
                      flex: 2,
                      child: Padding(
                        padding: const EdgeInsets.fromLTRB(0, 0, 20, 20),
                        child: SurfaceCard(
                          child: selected == null
                              ? Text('选择任务查看详情', style: TextStyle(fontSize: 11, color: colors.text3))
                              : Column(
                                  crossAxisAlignment: CrossAxisAlignment.start,
                                  children: [
                                    Text(selected.title, style: TextStyle(fontSize: 13, fontWeight: FontWeight.w700, color: colors.text)),
                                    const SizedBox(height: 4),
                                    Text('状态：${selected.status}', style: TextStyle(fontSize: 10.5, color: colors.text3)),
                                    Text('ID：${selected.id}', style: TextStyle(fontSize: 9.5, color: colors.text3)),
                                    if (selected.goal.isNotEmpty) ...[
                                      const SizedBox(height: 8),
                                      Text('目标', style: TextStyle(fontSize: 10, fontWeight: FontWeight.w700, color: colors.text2)),
                                      Text(selected.goal, style: TextStyle(fontSize: 11, color: colors.text)),
                                    ],
                                    const SizedBox(height: 10),
                                    Text('预算', style: TextStyle(fontSize: 10, fontWeight: FontWeight.w700, color: colors.text2)),
                                    if (_budget == null || _budget!.isEmpty)
                                      Text('未设置预算', style: TextStyle(fontSize: 10.5, color: colors.text3))
                                    else
                                      for (final entry in _budget!.entries.take(6))
                                        Text('${entry.key}: ${entry.value}', style: TextStyle(fontSize: 10.5, color: colors.text2)),
                                    const Spacer(),
                                    Wrap(
                                      spacing: 8,
                                      children: [
                                        OutlinedButton(onPressed: _busy ? null : () => _act('pause'), child: const Text('暂停', style: TextStyle(fontSize: 11))),
                                        OutlinedButton(onPressed: _busy ? null : () => _act('resume'), child: const Text('恢复', style: TextStyle(fontSize: 11))),
                                        OutlinedButton(onPressed: _busy ? null : () => _act('cancel'), child: const Text('取消', style: TextStyle(fontSize: 11))),
                                      ],
                                    ),
                                  ],
                                ),
                        ),
                      ),
                    ),
                  ],
                ),
        ),
      ],
    );
  }

  Tone _tone(String status) => switch (status) {
        'running' => Tone.live,
        'paused' => Tone.warn,
        'cancelled' || 'failed' => Tone.error,
        _ => Tone.idle,
      };
}