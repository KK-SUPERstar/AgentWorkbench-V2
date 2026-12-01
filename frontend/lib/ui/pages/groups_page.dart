import 'package:material_ui/material_ui.dart';

import '../../core/app_store.dart';
import '../../core/models.dart';
import '../theme.dart';
import '../widgets.dart';
import '../workbench/chat_composer.dart';
import '../workbench/chat_scaffold.dart';
import '../workbench/markdown_text.dart';
import '../workbench/message_timeline.dart';

/// 多 Agent 群组页：列表 + 创建 + 共享聊天 + 成员管理 + 控制。
///
/// 所有动作走 AppStore → ApiClient → 真实后端；WS `group` 事件由 store 统一刷新。
class GroupsPage extends StatefulWidget {
  const GroupsPage({super.key, required this.store});

  final AppStore store;

  @override
  State<GroupsPage> createState() => _GroupsPageState();
}

class _GroupsPageState extends State<GroupsPage> {
  final _messageController = TextEditingController();
  final _createController = TextEditingController();
  final _objectiveController = TextEditingController();
  final _workspaceController = TextEditingController();
  bool _creating = false;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      widget.store.refreshGroups();
    });
  }

  @override
  void dispose() {
    _createController.dispose();
    _objectiveController.dispose();
    _messageController.dispose();
    _workspaceController.dispose();
    super.dispose();
  }

  Future<void> _openCreateDialog() async {
    final sessions = widget.store.sessions.where((s) => !s.archived).toList();
    final selected = <String>{};
    await showDialog<void>(
      context: context,
      builder: (context) => StatefulBuilder(
        builder: (context, setDialog) {
          return AlertDialog(
            title: Text(widget.store.t('新建群组', 'New group')),
            content: SizedBox(
              width: 460,
              child: ListView(
                shrinkWrap: true,
                children: [
                  TextField(
                    controller: _createController,
                    decoration: InputDecoration(
                      labelText: widget.store.t('群组名称', 'Group name'),
                      border: const OutlineInputBorder(),
                    ),
                  ),
                  const SizedBox(height: 8),
                  TextField(
                    controller: _objectiveController,
                    decoration: InputDecoration(
                      labelText: widget.store.t('群组目标', 'Objective'),
                      border: const OutlineInputBorder(),
                    ),
                  ),
                  const SizedBox(height: 8),
                  TextField(
                    controller: _workspaceController,
                    decoration: InputDecoration(
                      labelText: widget.store.t('共享工作区（可选）', 'Shared workspace (optional)'),
                      border: const OutlineInputBorder(),
                    ),
                  ),
                  const SizedBox(height: 8),
                  // 不能在这里用 Flexible：外层是 ListView 不是 Flex，
                  // 否则打开对话框就抛 ParentDataWidget 断言。用固定最大高度约束。
                  ConstrainedBox(
                    constraints: const BoxConstraints(maxHeight: 240),
                    child: ListView(
                      shrinkWrap: true,
                      children: [
                        Padding(
                          padding: const EdgeInsets.only(bottom: 4),
                          child: Text(
                            widget.store.t('成员（第一个勾选者为用户）', 'Members (first checked is user)'),
                            style: const TextStyle(fontSize: 11),
                          ),
                        ),
                        ...sessions.map((session) {
                          final checked = selected.contains(session.id);
                          return CheckboxListTile(
                            value: checked,
                            title: Text(
                              '${session.name} · ${session.modelDisplayName.isEmpty ? session.adapterType : session.modelDisplayName}',
                              style: const TextStyle(fontSize: 12),
                            ),
                            onChanged: (value) {
                              setDialog(() {
                                if (value == true) {
                                  selected.add(session.id);
                                } else {
                                  selected.remove(session.id);
                                }
                              });
                            },
                          );
                        }),
                      ],
                    ),
                  ),
                ],
              ),
            ),
            actions: [
              TextButton(
                onPressed: () => Navigator.pop(context),
                child: Text(widget.store.t('取消', 'Cancel')),
              ),
              FilledButton(
                onPressed: selected.length < 2
                    ? null
                    : () async {
                        setDialog(() => _creating = true);
                        final roles = {
                          for (final session in sessions)
                            if (selected.contains(session.id)) session.id: 'speaker',
                        };
                        if (selected.isNotEmpty) {
                          final first = sessions.firstWhere((s) => selected.contains(s.id));
                          roles[first.id] = 'user';
                        }
                        final detail = await widget.store.createGroup(
                          name: _createController.text.trim().isEmpty
                              ? '未命名群组'
                              : _createController.text.trim(),
                          objective: _objectiveController.text.trim(),
                          memberSessionIds: selected.toList(),
                          roles: roles,
                        );
                        final workspace = _workspaceController.text.trim();
                        if (detail != null && workspace.isNotEmpty) {
                          await widget.store.setGroupWorkspace(detail['id'] as String, workspace);
                        }
                        if (detail == null && context.mounted) {
                          ScaffoldMessenger.of(context).showSnackBar(
                            SnackBar(content: Text(widget.store.lastError ?? '创建失败')),
                          );
                        }
                        if (context.mounted) Navigator.pop(context);
                      },
                child: _creating
                    ? const SizedBox(
                        width: 16, height: 16,
                        child: CircularProgressIndicator(strokeWidth: 2),
                      )
                    : Text(widget.store.t('创建', 'Create')),
              ),
            ],
          );
        },
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final store = widget.store;
    // 必须监听 store：refreshGroups / selectGroup 完成后只做 notifyListeners，
    // 页面不监听就会停在首帧的空列表（进群组页看不到任何群）。
    return ListenableBuilder(
      listenable: store,
      builder: (context, _) {
        final colors = Palette.of(context);
        final groups = store.groups;
        final selectedId = store.selectedGroupId;
        return Column(
      children: [
        Container(
          padding: const EdgeInsets.fromLTRB(16, 10, 16, 10),
          color: colors.surface,
          child: Row(
            children: [
              Text(store.t('群组', 'Groups'),
                  style: TextStyle(fontSize: 14, fontWeight: FontWeight.w700, color: colors.text)),
              const SizedBox(width: 8),
              Container(
                padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 1),
                decoration: BoxDecoration(color: colors.surface2, borderRadius: BorderRadius.circular(8)),
                child: Text('${groups.length}', style: TextStyle(fontSize: 9, color: colors.text3)),
              ),
              const Spacer(),
              FilledButton.icon(
                onPressed: _openCreateDialog,
                icon: const Icon(Icons.add, size: 15),
                label: Text(store.t('新建群组', 'New group'), style: const TextStyle(fontSize: 11.5)),
                style: FilledButton.styleFrom(
                  padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 0),
                  minimumSize: const Size(0, 34),
                ),
              ),
            ],
          ),
        ),
        Expanded(
          child: _GroupsListArea(store: store, selectedId: selectedId),
        ),
      ],
        );
      },
    );
  }
}

/// 群组列表三态：加载中 / 空 / 失败（失败必须给重试，不得渲染成空列表）。
class _GroupsListArea extends StatelessWidget {
  const _GroupsListArea({required this.store, required this.selectedId});

  final AppStore store;
  final String? selectedId;

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    final groups = store.groups;
    if (store.groupsLoadFailed) {
      // 失败三态：必须给重试，不得渲染成空列表或 0 轮。
      return Center(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(Icons.error_outline, size: 34, color: colors.text3),
            const SizedBox(height: 10),
            Text(store.t('群组加载失败', 'Failed to load groups'),
                style: TextStyle(fontSize: 13, fontWeight: FontWeight.w600, color: colors.text2)),
            const SizedBox(height: 5),
            Text(store.lastError ?? '',
                style: TextStyle(fontSize: 11, color: colors.text3), textAlign: TextAlign.center),
            const SizedBox(height: 10),
            FilledButton.icon(
              onPressed: () => store.refreshGroups(),
              icon: const Icon(Icons.refresh, size: 15),
              label: Text(store.t('重试', 'Retry'), style: const TextStyle(fontSize: 11.5)),
              style: FilledButton.styleFrom(
                padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 0),
              ),
            ),
          ],
        ),
      );
    }
    if (groups.isEmpty) {
      return const EmptyState(
        icon: Icons.group_outlined,
        title: '暂无群组',
        detail: '点击「新建群组」创建多 Agent 协作群',
      );
    }
    final selected = store.selectedGroup;
    if (selected == null) {
      return ListView.builder(
        itemCount: groups.length,
        itemBuilder: (context, index) {
          final group = groups[index];
          return _GroupTile(
            store: store,
            group: group,
            selected: group.id == selectedId,
            onTap: () => store.selectGroup(group.id),
          );
        },
      );
    }
    return _GroupDetail(store: store, groupId: selected.id);
  }
}

/// ended_reason 机器码 → 人话（界面不露机器码；后端直接存人话时原样显示）。
String _endedReasonLabel(String? reason) {
  if (reason == null || reason.isEmpty) return '';
  return switch (reason) {
    'user_stop' || '用户停止群组' || '群组删除' => '用户停止',
    'single_speaker' => '单发言者结束',
    'max_rounds' => '达到最大轮次',
    'accepted' => '验收通过结束',
    'retry_exhausted' => '连续失败已停止',
    _ => reason,
  };
}

class _GroupTile extends StatelessWidget {
  const _GroupTile({required this.store, required this.group, required this.selected, required this.onTap});

  final AppStore store;
  final GroupModel group;
  final bool selected;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    // D1：列表卡片轮次走 store 的真实进度（refreshGroups 后批量补拉），
    // 不再拿 group.progress 的 0 当默认值糊过去；无数据显示「—」。
    final progress = store.groupProgressOf(group.id) ?? group.progress;
    final speakers = group.members.where((m) => m.role != 'user').length;
    final delivery = progress['delivery_count'];
    final rounds = delivery == null ? '—' : '$delivery';
    final maxRounds = group.maxRounds == 0 ? '∞' : '${group.maxRounds}';
    // D2：三态按后端真实 status 渲染；auto_relay 只描述「是否自动推进」。
    final (pillLabel, pillTone) = switch (group.status) {
      'active' => ('进行中', Tone.live),
      'paused' => ('已暂停', Tone.warn),
      'stopped' || 'ended' => ('已结束', Tone.idle),
      _ => ('已归档', Tone.idle),
    };
    return GestureDetector(
      onTap: onTap,
      child: Container(
        margin: const EdgeInsets.only(bottom: 4),
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
        decoration: BoxDecoration(
          color: selected ? colors.surface2 : Colors.transparent,
          borderRadius: BorderRadius.circular(8),
          border: Border.all(color: selected ? colors.line : Colors.transparent),
        ),
        child: Row(
          children: [
            Dot(tone: group.status == 'active' ? Tone.live : Tone.idle, size: 7),
            const SizedBox(width: 8),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(group.name,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(fontSize: 12, fontWeight: FontWeight.w600, color: colors.text)),
                  const SizedBox(height: 2),
                  Text(
                    '$speakers 发言成员 · $rounds/$maxRounds 轮 · ${group.autoRelay ? '自动接力' : '手动接力'}',
                    style: TextStyle(fontSize: 9.5, color: colors.text3),
                  ),
                ],
              ),
            ),
            Pill(label: pillLabel, tone: pillTone),
          ],
        ),
      ),
    );
  }
}

class _GroupDetail extends StatefulWidget {
  const _GroupDetail({required this.store, required this.groupId});

  final AppStore store;
  final String groupId;

  @override
  State<_GroupDetail> createState() => _GroupDetailState();
}

class _GroupDetailState extends State<_GroupDetail> {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      widget.store.loadGroupMessages(widget.groupId);
    });
  }

  @override
  void dispose() {
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final store = widget.store;
    // 修复：按 groupId 分离重建范围——状态条/消息列表/输入区各自监听
    // store 的不同维度，避免每次 store 通知全量重建整棵详情树（AXTree churn）
    final group = store.selectedGroup;
    if (group == null) {
      return const Center(child: Text('群组不存在'));
    }
    return Column(
      children: [
        _GroupStatusBar(store: store, groupId: group.id),
        Expanded(
          child: _GroupMessageArea(store: store, groupId: group.id),
        ),
      ],
    );
  }
}

/// 群组状态条：标题/进度/控制按钮——只监听群组元数据变化
class _GroupStatusBar extends StatefulWidget {
  const _GroupStatusBar({required this.store, required this.groupId});

  final AppStore store;
  final String groupId;

  @override
  State<_GroupStatusBar> createState() => _GroupStatusBarState();
}

class _GroupStatusBarState extends State<_GroupStatusBar> {
  GroupModel? _lastGroup;
  Map<String, dynamic>? _lastProgress;
  String? _lastMode;
  Widget? _cached;

  @override
  Widget build(BuildContext context) {
    final store = widget.store;
    final group = store.selectedGroup;
    if (group == null || group.id != widget.groupId) {
      return const SizedBox.shrink();
    }
    // 只在群组元数据 / 进度 / 插话模式变化时重建，不随消息流式重建。
    // 未变化时返回上次构建的同一棵子树：既避免 AXTree churn，
    // 也不会像早期实现那样把状态条整个变成空白。
    if (group == _lastGroup &&
        store.groupProgressOf(widget.groupId) == _lastProgress &&
        store.groupInterjectMode == _lastMode) {
      return _cached ?? const SizedBox.shrink();
    }
    _lastGroup = group;
    _lastProgress = store.groupProgressOf(widget.groupId);
    _lastMode = store.groupInterjectMode;
    _cached = _buildStatusBar(context, store, group);
    return _cached!;
  }

  Widget _buildStatusBar(BuildContext context, AppStore store, GroupModel group) {
    final colors = Palette.of(context);
    final members = group.members;
    final progress = store.groupProgressOf(group.id) ?? group.progress;
    return Container(
      padding: const EdgeInsets.fromLTRB(16, 10, 16, 10),
      color: colors.surface,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Expanded(
                child: Text(group.name,
                    style: TextStyle(fontSize: 14, fontWeight: FontWeight.w700, color: colors.text)),
              ),
              TextButton(
                onPressed: () async {
                  final name = await showDialog<String>(
                    context: context,
                    builder: (context) => _RenameDialog(
                      initial: group.name,
                      title: store.t('编辑群组', 'Edit group'),
                    ),
                  );
                  if (name != null && name.trim().isNotEmpty) {
                    await store.updateGroup(group.id, {'name': name.trim()});
                  }
                },
                child: Text(store.t('编辑', 'Edit'), style: const TextStyle(fontSize: 11)),
              ),
              TextButton(
                onPressed: () async {
                  final ok = await showDialog<bool>(
                    context: context,
                    builder: (context) => AlertDialog(
                      title: Text(store.t('归档群组', 'Archive group')),
                      content: Text(store.t('归档后群组停止接力，可稍后取消归档。', 'Archiving stops relay; you can unarchive later.')),
                      actions: [
                        TextButton(onPressed: () => Navigator.pop(context, false), child: Text(store.t('取消', 'Cancel'))),
                        FilledButton(onPressed: () => Navigator.pop(context, true), child: Text(store.t('归档', 'Archive'))),
                      ],
                    ),
                  );
                  if (ok == true) store.archiveGroup(group.id);
                },
                child: Text(store.t('归档', 'Archive'), style: const TextStyle(fontSize: 11)),
              ),
              TextButton(
                onPressed: () async {
                  final ok = await showDialog<bool>(
                    context: context,
                    builder: (context) => AlertDialog(
                      title: Text(store.t('删除群组', 'Delete group')),
                      content: Text(store.t('删除后不可恢复（成员会话保留）。', 'Removing is permanent; member sessions are kept.')),
                      actions: [
                        TextButton(onPressed: () => Navigator.pop(context, false), child: Text(store.t('取消', 'Cancel'))),
                        FilledButton(
                          style: FilledButton.styleFrom(backgroundColor: colors.danger),
                          onPressed: () => Navigator.pop(context, true),
                          child: Text(store.t('删除', 'Delete')),
                        ),
                      ],
                    ),
                  );
                  if (ok == true) {
                    store.deleteGroup(group.id);
                    store.selectGroup(null);
                  }
                },
                child: Text(store.t('删除', 'Delete'), style: TextStyle(fontSize: 11, color: colors.danger)),
              ),
            ],
          ),
          const SizedBox(height: 6),
          Text(
            '${store.t('目标', 'Objective')}：${group.objective.isEmpty ? store.t('（无）', '(none)') : group.objective}',
            style: TextStyle(fontSize: 11, color: colors.text2),
          ),
          const SizedBox(height: 6),
          _statusLine(store, group, members, progress),
          const SizedBox(height: 4),
          _roundLine(store, group, progress),
        ],
      ),
    );
  }

  /// 第一行：当前发言者 / 轮次 / 暂停 / 结束原因。
  Widget _statusLine(
    AppStore store,
    GroupModel group,
    List<GroupMemberModel> members,
    Map<String, dynamic> progress,
  ) {
    final colors = Palette.of(context);
    final speakerId = progress['current_speaker'] as String?;
    final speaker = members.firstWhere(
      (m) => m.sessionId == (speakerId ?? ''),
      orElse: () => members.firstWhere((m) => m.role != 'user', orElse: () => members.first),
    );
    final round = progress['round_no'];
    return Text(
      '${store.t('当前发言', 'Speaking')}：${speaker.name}'
      ' · ${store.t('轮次', 'Round')}：${round is int ? round : 0}'
      '${group.maxRounds == 0 ? '' : ' (≤${group.maxRounds})'}'
      '${group.status == 'paused' ? ' · ${store.t('已暂停', 'Paused')}' : ''}'
      '${group.endedReason == null ? '' : ' · ${_endedReasonLabel(group.endedReason)}'}',
      style: TextStyle(fontSize: 10, color: colors.text3),
    );
  }

  /// 第二行：验收结论 + 排队插话 + 插话模式开关。
  /// 验收只由末位成员通过 report_verdict 工具提交，这里只读展示，不提供人工按钮。
  Widget _roundLine(AppStore store, GroupModel group, Map<String, dynamic> progress) {
    final colors = Palette.of(context);
    final verdict = progress['verdict'] as String?;
    final reason = (progress['verdict_reason'] as String? ?? '').trim();
    final pending = progress['pending_interjections'];
    final pendingCount = pending is int ? pending : 0;
    final active = group.status == 'active';
    return Row(
      children: [
        if (verdict == 'accepted')
          _badge(store.t('验收通过', 'Accepted'), colors.success)
        else if (verdict == 'rejected')
          _badge(store.t('上轮驳回', 'Rejected'), colors.danger)
        else
          _badge(store.t('待验收', 'Pending verdict'), colors.text3),
        if (verdict == 'rejected' && reason.isNotEmpty) ...[
          const SizedBox(width: 6),
          Expanded(
            child: Text(
              reason,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: TextStyle(fontSize: 10, color: colors.danger),
            ),
          ),
        ] else
          const Spacer(),
        if (pendingCount > 0) ...[
          _badge('${store.t('排队插话', 'Queued')} $pendingCount', colors.warning),
          const SizedBox(width: 6),
        ],
        if (active)
          TextButton(
            onPressed: () => store.setGroupInterjectMode(
              store.groupInterjectMode == 'safe' ? 'interrupt' : 'safe',
            ),
            style: TextButton.styleFrom(
              padding: const EdgeInsets.symmetric(horizontal: 6),
              minimumSize: const Size(0, 24),
              tapTargetSize: MaterialTapTargetSize.shrinkWrap,
            ),
            child: Text(
              store.groupInterjectMode == 'safe'
                  ? store.t('插话：排队等下一棒', 'Interject: queue')
                  : store.t('插话：立即打断', 'Interject: interrupt'),
              style: TextStyle(
                fontSize: 10,
                color: store.groupInterjectMode == 'safe' ? colors.text3 : colors.warning,
              ),
            ),
          ),
      ],
    );
  }

  Widget _badge(String text, Color color) => Container(
        padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
        decoration: BoxDecoration(
          color: color.withValues(alpha: 0.12),
          borderRadius: BorderRadius.circular(4),
          border: Border.all(color: color.withValues(alpha: 0.35)),
        ),
        child: Text(text, style: TextStyle(fontSize: 9.5, color: color)),
      );
}

/// 群组消息区：消息流 + Composer + 成员条——只监听消息/流式变化
class _GroupMessageArea extends StatefulWidget {
  const _GroupMessageArea({required this.store, required this.groupId});

  final AppStore store;
  final String groupId;

  @override
  State<_GroupMessageArea> createState() => _GroupMessageAreaState();
}

class _GroupMessageAreaState extends State<_GroupMessageArea> {
  List<Map<String, dynamic>> _messages = const [];
  Map<String, dynamic>? _lastProgress;
  List<GroupMemberModel> _lastMembers = const [];
  String? _lastNotice;

  @override
  void initState() {
    super.initState();
    widget.store.addListener(_onStoreChanged);
    WidgetsBinding.instance.addPostFrameCallback((_) {
      widget.store.loadGroupMessages(widget.groupId);
    });
  }

  @override
  void dispose() {
    widget.store.removeListener(_onStoreChanged);
    super.dispose();
  }

  void _onStoreChanged() {
    if (!mounted) return;
    final store = widget.store;
    final group = store.selectedGroup;
    if (group == null || group.id != widget.groupId) return;
    final progress = store.groupProgressOf(widget.groupId);
    final messages = store.groupMessages(widget.groupId);
    final notice = store.groupNotice;
    // 只在消息或进度变化时重建（流式 delta 不触发全量重建）
    if (messages == _messages && progress == _lastProgress &&
        group.members == _lastMembers && notice == _lastNotice) {
      return;
    }
    _messages = messages;
    _lastProgress = progress;
    _lastMembers = group.members;
    _lastNotice = notice;
    setState(() {});
  }

  @override
  Widget build(BuildContext context) {
    final store = widget.store;
    final group = store.selectedGroup;
    if (group == null || group.id != widget.groupId) {
      return const Center(child: Text('群组不存在'));
    }
    final colors = Palette.of(context);
    final members = group.members;
    final progress = store.groupProgressOf(group.id) ?? group.progress;
    final messages = store.groupMessages(group.id);
    final senderIds = members.where((m) => m.role != 'user').map((m) => m.sessionId).toList();
    final currentSpeaker = progress['current_speaker'] as String? ??
        members.firstWhere((m) => m.role != 'user', orElse: () => members.first).sessionId;
    final live = store.liveFor(currentSpeaker);

    return Column(
      children: [
        Expanded(
          child: ChatScaffold(
            mode: ChatComposerMode.group,
            members: members,
            title: group.name,
            subtitle:
                '${store.t('第', 'Round')} ${progress['round_no'] is int ? progress['round_no'] : 0} ${store.t('轮', '')}'
                ' · ${progress['delivery_count'] ?? 0} ${store.t('次交接', 'relays')}'
                '${group.maxRounds == 0 ? '' : ' · ${store.t('上限', 'cap')} ${group.maxRounds}'}'
                '${progress['verdict'] == 'rejected' && (progress['verdict_reason'] as String? ?? '').isNotEmpty ? ' · ${store.t('上轮驳回', 'Rejected')}：${progress['verdict_reason']}' : ''}'
                '${group.endedReason == null ? '' : ' · ${_endedReasonLabel(group.endedReason)}'}',
            groupProgress: progress,
            items: [
              for (final item in _timelineItems(messages))
                item,
              if (live != null && live.running && live.text.trim().isNotEmpty)
                TimelineItem(
                  kind: TimelineItemKind.message,
                  at: DateTime.now().toUtc().toIso8601String(),
                  message: MessageModel(
                    id: 'live',
                    role: 'assistant',
                    kind: 'text',
                    content: live.text,
                    createdAt: DateTime.now().toUtc().toIso8601String(),
                  ),
                ),
            ],
            onSend: (text) {
              store.sendGroupMessage(
                group.id,
                text,
                mentions: store.groupMentions,
                mode: store.groupInterjectMode,
              );
            },
            onStartGroup: () => store.startGroup(group.id),
            onPauseGroup: () => store.pauseGroup(group.id),
            onResumeGroup: () => store.resumeGroup(group.id),
            onStopGroup: () => store.stopGroup(group.id),
          ),
        ),
        if ((store.groupNotice ?? '').isNotEmpty)
          Container(
            width: double.infinity,
            padding: const EdgeInsets.fromLTRB(12, 6, 8, 6),
            color: colors.warning.withValues(alpha: 0.10),
            child: Row(
              children: [
                Icon(Icons.info_outline, size: 13, color: colors.warning),
                const SizedBox(width: 6),
                Expanded(
                  child: Text(
                    store.groupNotice!,
                    style: TextStyle(fontSize: 10.5, color: colors.text2),
                  ),
                ),
                IconButton(
                  tooltip: store.t('知道了', 'Dismiss'),
                  onPressed: store.clearGroupNotice,
                  icon: Icon(Icons.close, size: 13, color: colors.text3),
                  visualDensity: VisualDensity.compact,
                ),
              ],
            ),
          ),
        Container(
          padding: const EdgeInsets.fromLTRB(10, 6, 10, 6),
          color: colors.surface,
          child: Row(
            children: [
              Expanded(
                child: SizedBox(
                  height: 56,
                  child: ListView(
                    scrollDirection: Axis.horizontal,
                    children: [
                      for (var index = 0; index < members.length; index++)
                        _memberChip(store: store, group: group, index: index, member: members[index]),
                    ],
                  ),
                ),
              ),
              const SizedBox(width: 6),
              TextButton(
                onPressed: () async {
                  final id = await showDialog<String>(
                    context: context,
                    builder: (context) => _AddMemberDialog(store: store, groupId: group.id, existing: senderIds),
                  );
                  if (id != null) store.addGroupMember(group.id, id, 'speaker');
                },
                child: Text(store.t('＋ 添加成员', '+ Member'), style: const TextStyle(fontSize: 10.5)),
              ),
            ],
          ),
        ),
      ],
    );
  }

  /// 群组共享时间线 → TimelineItem。
  /// 系统消息（轮次开始 / 验收结论 / 失败重试）渲染为分隔条，而不是 Agent 气泡：
  /// 它们是编排状态，不是某个成员的发言内容。
  List<TimelineItem> _timelineItems(List<Map<String, dynamic>> messages) {
    final items = <TimelineItem>[];
    for (final m in messages) {
      final at = (m['created_at'] as String? ?? '');
      final kind = (m['kind'] as String?) ?? 'group';
      switch (kind) {
        case 'round':
        case 'verdict':
        case 'retry':
          final text = (m['content'] as String? ?? '');
          final tone = switch (kind) {
            'verdict' => text.startsWith('验收通过') ? 'success' : 'danger',
            'retry' => 'warning',
            _ => 'neutral',
          };
          items.add(TimelineItem(
            kind: TimelineItemKind.divider,
            at: at,
            dividerLabel: text,
            dividerTone: tone,
          ));
        default:
          items.add(TimelineItem(
            kind: TimelineItemKind.message,
            at: at,
            message: MessageModel(
              id: m['id'] as String? ?? '',
              role: (m['role'] as String?) ?? 'agent',
              kind: 'text',
              content: (m['content'] as String?) ?? '',
              createdAt: at,
            ),
          ));
      }
    }
    return items;
  }

  Widget _memberChip({
    required AppStore store,
    required GroupModel group,
    required int index,
    required GroupMemberModel member,
  }) {
    final colors = Palette.of(context);
    return Padding(
      padding: const EdgeInsets.only(right: 6),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          FilterChip(
            label: Text(
              '${member.role == 'user' ? store.t('👤 用户', '👤 User') : '🤖 ${member.name}'}（${member.role == 'user' ? store.t('用户', 'user') : store.t('发言', 'speaker')}）',
              style: const TextStyle(fontSize: 10),
            ),
            selected: store.groupMentions.contains(member.sessionId),
            onSelected: (value) => store.toggleGroupMention(member.sessionId),
            visualDensity: VisualDensity.compact,
          ),
          if (member.role != 'user') ...[
            IconButton(
              tooltip: store.t('上移', 'Move up'),
              icon: const Icon(Icons.keyboard_arrow_up, size: 14),
              onPressed: index > 1
                  ? () {
                      final ordered = [for (final m in group.members) m.sessionId]
                        ..remove(member.sessionId)
                        ..insert(index - 1, member.sessionId);
                      store.reorderGroupMembers(group.id, ordered);
                    }
                  : null,
              visualDensity: VisualDensity.compact,
            ),
            IconButton(
              tooltip: store.t('下移', 'Move down'),
              icon: const Icon(Icons.keyboard_arrow_down, size: 14),
              onPressed: index < group.members.length - 1 && index > 0
                  ? () {
                      final ordered = [for (final m in group.members) m.sessionId]
                        ..remove(member.sessionId)
                        ..insert(index + 1, member.sessionId);
                      store.reorderGroupMembers(group.id, ordered);
                    }
                  : null,
              visualDensity: VisualDensity.compact,
            ),
            IconButton(
              tooltip: store.t('移除', 'Remove'),
              icon: Icon(Icons.close, size: 14, color: colors.danger),
              onPressed: () => store.removeGroupMember(group.id, member.sessionId),
              visualDensity: VisualDensity.compact,
            ),
          ],
        ],
      ),
    );
  }
}

class _CollapsibleText extends StatefulWidget {
  const _CollapsibleText({required this.text});

  final String text;

  @override
  State<_CollapsibleText> createState() => _CollapsibleTextState();
}

class _CollapsibleTextState extends State<_CollapsibleText> {
  static const _threshold = 160;
  bool _expanded = false;

  @override
  Widget build(BuildContext context) {
    final text = widget.text;
    if (text.length <= _threshold) {
      return MarkdownText(text, fontSize: 12.5);
    }
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        MarkdownText(
          _expanded ? text : '${text.substring(0, _threshold)}…',
          fontSize: 12.5,
        ),
        const SizedBox(height: 3),
        InkWell(
          onTap: () => setState(() => _expanded = !_expanded),
          child: Text(
            _expanded ? '收起' : '展开全文',
            style: const TextStyle(fontSize: 10.5, color: Color(0xFF8A7CFF), decoration: TextDecoration.underline),
          ),
        ),
      ],
    );
  }
}

class _RenameDialog extends StatefulWidget {
  const _RenameDialog({required this.initial, required this.title});

  final String initial;
  final String title;

  @override
  State<_RenameDialog> createState() => _RenameDialogState();
}

class _RenameDialogState extends State<_RenameDialog> {
  late final TextEditingController _controller = TextEditingController(text: widget.initial);

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: Text(widget.title),
      content: TextField(
        controller: _controller,
        autofocus: true,
        decoration: const InputDecoration(border: OutlineInputBorder()),
        onSubmitted: (value) => Navigator.pop(context, value),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context), child: const Text('取消')),
        FilledButton(
          onPressed: () => Navigator.pop(context, _controller.text),
          child: const Text('确定'),
        ),
      ],
    );
  }
}

class _AddMemberDialog extends StatelessWidget {
  const _AddMemberDialog({required this.store, required this.groupId, required this.existing});

  final AppStore store;
  final String groupId;
  final List<String> existing;

  @override
  Widget build(BuildContext context) {
    final candidates = store.sessions.where((s) => !s.archived && !existing.contains(s.id)).toList();
    return AlertDialog(
      title: Text(store.t('添加成员', 'Add member')),
      content: SizedBox(
        width: 360,
        child: candidates.isEmpty
            ? Text(store.t('没有可添加的会话', 'No sessions available'))
            : ListView(
                shrinkWrap: true,
                children: [
                  for (final session in candidates)
                    ListTile(
                      title: Text('${session.name} · ${session.modelDisplayName}',
                          style: const TextStyle(fontSize: 12)),
                      onTap: () => Navigator.pop(context, session.id),
                    ),
                ],
              ),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context), child: Text(store.t('取消', 'Cancel'))),
      ],
    );
  }
}
