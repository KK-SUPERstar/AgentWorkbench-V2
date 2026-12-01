import 'package:material_ui/material_ui.dart';

import '../../core/app_store.dart';
import '../theme.dart';

/// Right-hand inspector (legacy `components.py#RunInspector`): session facts,
/// task budget, permission grants, subscriptions and memory state, plus the
/// pause / resume / cancel controls for the current task.
class RunInspector extends StatelessWidget {
  const RunInspector({super.key, required this.store, this.width = 320});

  final AppStore store;
  final double width;

  Future<void> _taskAction(String taskId, String action) async {
    final api = store.api;
    if (api == null) return;
    try {
      await api.post('/tasks/$taskId/$action');
      final session = store.selectedSession;
      if (session != null) await store.loadContext(session.id);
    } catch (_) {
      // Errors surface through the store's lastError banner.
    }
  }

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    final session = store.selectedSession;
    final data = session == null ? null : store.contextFor(session.id);
    final task = (data?['task'] as Map?)?.cast<String, dynamic>();
    final budget = (task?['budget'] as Map?)?.cast<String, dynamic>();
    final permissions = (data?['permissions'] as Map?)?.cast<String, dynamic>() ?? const <String, dynamic>{};
    final grants = (data?['grants'] as List?) ?? const [];
    final subscriptions = (data?['subscriptions'] as List?) ?? const [];
    final collaborations = (data?['collaborations'] as List?) ?? const [];
    final signals = data?['signals'];
    final memory = (data?['memory'] as Map?)?.cast<String, dynamic>() ?? const <String, dynamic>{};
    final pending = data?['pending'];

    return Container(
      width: width,
      decoration: BoxDecoration(
        color: colors.surface,
        border: Border(left: BorderSide(color: colors.lineSoft)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(14, 14, 8, 8),
            child: Row(
              children: [
                Text(
                  store.t('Inspector', 'Inspector'),
                  style: TextStyle(fontSize: 13, fontWeight: FontWeight.w700, color: colors.text),
                ),
                const Spacer(),
                IconButton(
                  tooltip: store.t('关闭', 'Close'),
                  onPressed: () => store.toggleInspector(false),
                  icon: const Icon(Icons.close, size: 15),
                  padding: EdgeInsets.zero,
                  constraints: const BoxConstraints(minWidth: 28, minHeight: 28),
                ),
              ],
            ),
          ),
          Divider(height: 1, color: colors.lineSoft),
          Expanded(
            child: ListView(
              padding: const EdgeInsets.all(14),
              children: [
                if (session == null)
                  Text(
                    store.t('未选择会话', 'No session selected'),
                    style: TextStyle(fontSize: 11, color: colors.text3),
                  )
                else ...[
                  _section(colors, store.t('会话', 'Session'), [
                    _row(colors, store.t('名称', 'Name'), session.name),
                    _row(colors, store.t('ID', 'ID'), session.id),
                    _row(colors, store.t('路由', 'Route'), session.adapterType),
                    _row(colors, store.t('模型', 'Model'), session.modelDisplayName),
                    _row(colors, store.t('状态', 'Status'), session.status),
                    _row(colors, store.t('目录', 'Workspace'), session.workspacePath ?? '—'),
                  ]),
                  if (task != null)
                    _section(colors, store.t('任务与预算', 'Task & budget'), [
                      _row(colors, store.t('标题', 'Title'), (task['title'] ?? task['goal'] ?? '—').toString()),
                      _row(colors, store.t('状态', 'Status'), (task['status'] ?? '—').toString()),
                      if (budget != null)
                        for (final entry in budget.entries)
                          _row(colors, entry.key, '${entry.value}'),
                      const SizedBox(height: 6),
                      Row(
                        children: [
                          _taskButton(store.t('暂停', 'Pause'), () => _taskAction(task['id'].toString(), 'pause')),
                          const SizedBox(width: 6),
                          _taskButton(store.t('恢复', 'Resume'), () => _taskAction(task['id'].toString(), 'resume')),
                          const SizedBox(width: 6),
                          _taskButton(store.t('停止', 'Stop'), () => _taskAction(task['id'].toString(), 'cancel')),
                        ],
                      ),
                    ]),
                  _section(colors, store.t('权限', 'Permissions'), [
                    _row(colors, store.t('读取', 'Read'), _flag(permissions['read'])),
                    _row(colors, store.t('写入', 'Write'), _flag(permissions['write'])),
                    _row(colors, store.t('终端', 'Terminal'), _flag(permissions['terminal'])),
                    _row(colors, store.t('授权记录', 'Grants'), '${grants.length}'),
                  ]),
                  _section(colors, store.t('订阅与协作', 'Subscriptions'), [
                    _row(colors, store.t('订阅', 'Subscriptions'), '${subscriptions.length}'),
                    _row(colors, store.t('协作', 'Collaborations'), '${collaborations.length}'),
                    _row(colors, store.t('信号', 'Signals'), signals is List ? '${signals.length}' : '—'),
                  ]),
                  _section(colors, store.t('记忆', 'Memory'), [
                    _row(colors, store.t('可读', 'Readable'), _flag(memory['authorized'])),
                    _row(colors, store.t('自动记录', 'Auto record'), _flag(memory['enabled'])),
                    _row(colors, store.t('待处理', 'Pending'), '${pending ?? '—'}'),
                  ]),
                ],
              ],
            ),
          ),
        ],
      ),
    );
  }

  String _flag(Object? value) => value == true ? '✓' : '—';

  Widget _section(AppColors colors, String title, List<Widget> children) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 14),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(title, style: TextStyle(fontSize: 10.5, fontWeight: FontWeight.w700, color: colors.text2)),
          const SizedBox(height: 6),
          Container(
            width: double.infinity,
            padding: const EdgeInsets.all(10),
            decoration: BoxDecoration(
              color: colors.surface2,
              borderRadius: BorderRadius.circular(8),
              border: Border.all(color: colors.lineSoft),
            ),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: children),
          ),
        ],
      ),
    );
  }

  Widget _row(AppColors colors, String label, String value) {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 2),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          SizedBox(
            width: 74,
            child: Text(label, style: TextStyle(fontSize: 9.5, color: colors.text3)),
          ),
          Expanded(
            child: Text(
              value,
              maxLines: 3,
              overflow: TextOverflow.ellipsis,
              style: TextStyle(fontSize: 10.5, color: colors.text),
            ),
          ),
        ],
      ),
    );
  }

  Widget _taskButton(String label, VoidCallback onTap) {
    return Builder(
      builder: (context) {
        final colors = Palette.of(context);
        return TextButton(
          onPressed: onTap,
          style: TextButton.styleFrom(
            padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
            minimumSize: Size.zero,
            tapTargetSize: MaterialTapTargetSize.shrinkWrap,
            side: BorderSide(color: colors.line),
            shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(6)),
          ),
          child: Text(label, style: TextStyle(fontSize: 9.5, color: colors.text2)),
        );
      },
    );
  }
}