import 'package:material_ui/material_ui.dart';

import '../../core/models.dart';
import '../theme.dart';
import 'chat_composer.dart';
import 'message_timeline.dart';

/// 错误卡片（真实 turn_error 载荷，含重试/继续）。
class ChatErrorCard extends StatelessWidget {
  const ChatErrorCard({
    super.key,
    required this.payload,
    required this.sessionId,
    required this.onRetry,
    required this.onContinue,
  });

  final Map<String, dynamic> payload;
  final String sessionId;
  final VoidCallback onRetry;
  final VoidCallback onContinue;

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    final title = (payload['title'] as String?) ?? (payload['message'] as String?) ?? '执行失败';
    return Container(
      margin: const EdgeInsets.fromLTRB(16, 0, 16, 4),
      padding: const EdgeInsets.all(10),
      decoration: BoxDecoration(
        color: colors.danger.withValues(alpha: 0.08),
        borderRadius: BorderRadius.circular(8),
        border: Border.all(color: colors.danger.withValues(alpha: 0.35)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Icon(Icons.error_outline, size: 14, color: colors.danger),
              const SizedBox(width: 6),
              Expanded(
                child: Text(title,
                    style: TextStyle(fontSize: 12, color: colors.danger)),
              ),
            ],
          ),
          const SizedBox(height: 6),
          Row(
            children: [
              OutlinedButton(
                onPressed: onRetry,
                style: OutlinedButton.styleFrom(
                  foregroundColor: colors.text2,
                  side: BorderSide(color: colors.lineSoft),
                ),
                child: const Text('重试本回合', style: TextStyle(fontSize: 11)),
              ),
              const SizedBox(width: 6),
              OutlinedButton(
                onPressed: onContinue,
                style: OutlinedButton.styleFrom(
                  foregroundColor: colors.text2,
                  side: BorderSide(color: colors.lineSoft),
                ),
                child: const Text('继续', style: TextStyle(fontSize: 11)),
              ),
            ],
          ),
        ],
      ),
    );
  }
}

/// 统一会话骨架：ChatHeader + MessageTimeline + ChatComposer。
/// 普通会话与群组会话共用（群组模式 header 显示群组元数据，
/// composer 显示成员选择器）。
class ChatScaffold extends StatelessWidget {
  const ChatScaffold({
    super.key,
    required this.mode,
    required this.title,
    this.subtitle = '',
    this.session,
    this.members = const [],
    this.permissions = const {},
    this.running = false,
    this.modelLabel = '',
    this.items = const [],
    this.timelineArea,
    this.metrics,
    this.groupProgress = const {},
    this.onSend,
    this.onStop,
    this.onPermission,
    this.onWorkspace,
    this.onOpenInfo,
    this.onOpenDiagnostics,
    this.onStartGroup,
    this.onPauseGroup,
    this.onResumeGroup,
    this.onStopGroup,
    this.errorCard,
    this.loadError,
    this.readAdvice = const [],
    this.onDismissReadAdvice,
    this.emptyTitle = '还没有消息',
    this.emptyDetail = '输入内容后，消息经 REST 发到 Python Runtime',
    this.onRetryLoad,
    this.onLoadMore,
    this.loadingMore = false,
  });

  final ChatComposerMode mode;
  final String title;
  final String subtitle;
  final SessionModel? session;
  final List<GroupMemberModel> members;
  final Map<String, bool> permissions;
  final bool running;
  final String modelLabel;
  final List<TimelineItem> items;
  /// 可选：外部注入的时间线区（自监听 store 的流式增量，不重建骨架）。
  /// 缺省时用 items 构建普通 MessageTimeline。
  final Widget? timelineArea;
  final Future<void> Function()? onLoadMore;
  final bool loadingMore;
  final Map<String, dynamic>? metrics;
  final Map<String, dynamic> groupProgress;
  final void Function(String text)? onSend;
  final VoidCallback? onStop;
  final void Function(String permission, bool grant)? onPermission;
  final void Function(String? path)? onWorkspace;
  final VoidCallback? onOpenInfo;
  final VoidCallback? onOpenDiagnostics;
  final VoidCallback? onStartGroup;
  final VoidCallback? onPauseGroup;
  final VoidCallback? onResumeGroup;
  final VoidCallback? onStopGroup;
  final String emptyTitle;
  final String emptyDetail;
  final String? loadError;
  final VoidCallback? onRetryLoad;
  final Widget? errorCard;
  final List<Map<String, dynamic>> readAdvice;
  final VoidCallback? onDismissReadAdvice;

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        ChatHeader(
          mode: mode,
          title: title,
          subtitle: subtitle,
          session: session,
          members: members,
          permissions: permissions,
          groupProgress: groupProgress,
          onOpenInfo: onOpenInfo,
          onOpenDiagnostics: onOpenDiagnostics,
        ),
        if (mode == ChatComposerMode.group && members.isNotEmpty)
          _GroupControlBar(
          progress: groupProgress,
          onStart: onStartGroup,
          onPause: onPauseGroup,
          onResume: onResumeGroup,
          onStop: onStopGroup,
        ),
        errorCard ?? const SizedBox.shrink(),
        if (loadError != null)
          Container(
            margin: const EdgeInsets.fromLTRB(16, 4, 16, 0),
            padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
            decoration: BoxDecoration(
              color: colors.danger.withValues(alpha: 0.08),
              borderRadius: BorderRadius.circular(8),
              border: Border.all(color: colors.danger.withValues(alpha: 0.35)),
            ),
            child: Row(
              children: [
                const Icon(Icons.error_outline, size: 13),
                const SizedBox(width: 6),
                Expanded(
                  child: Text(loadError!,
                      style: TextStyle(fontSize: 11, color: colors.danger),
                      maxLines: 2,
                      overflow: TextOverflow.ellipsis),
                ),
                if (onRetryLoad != null)
                  TextButton(
                    onPressed: onRetryLoad,
                    style: TextButton.styleFrom(foregroundColor: colors.danger),
                    child: const Text('重试', style: TextStyle(fontSize: 11)),
                  ),
              ],
            ),
          ),
        const SizedBox(height: 2),
        Expanded(
          child: timelineArea ??
              MessageTimeline(
                items: items,
                emptyTitle: emptyTitle,
                emptyDetail: emptyDetail,
                onLoadMore: onLoadMore,
                loadingMore: loadingMore,
              ),
        ),
        if (readAdvice.isNotEmpty)
          Container(
            margin: const EdgeInsets.fromLTRB(16, 0, 16, 4),
            padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
            decoration: BoxDecoration(
              color: colors.surface2,
              borderRadius: BorderRadius.circular(8),
              border: Border.all(color: colors.lineSoft),
            ),
            child: Row(
              children: [
                const Icon(Icons.info_outline, size: 13),
                const SizedBox(width: 6),
                Expanded(
                  child: Text(
                    '读取提示：${readAdvice.last['hint'] ?? readAdvice.last['path'] ?? ''}',
                    style: TextStyle(fontSize: 10.5, color: colors.text2),
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                  ),
                ),
                IconButton(
                  tooltip: '关闭',
                  iconSize: 13,
                  visualDensity: VisualDensity.compact,
                  icon: Icon(Icons.close, size: 13, color: colors.text3),
                  onPressed: onDismissReadAdvice,
                ),
              ],
            ),
          ),
        ChatComposer(
          mode: mode,
          session: session,
          members: members,
          permissions: permissions,
          running: running,
          modelLabel: modelLabel,
          metrics: metrics,
          groupProgress: groupProgress,
          onSend: onSend,
          onStop: onStop,
          onPermission: onPermission,
          onWorkspace: onWorkspace,
        ),
      ],
    );
  }
}

/// 会话头：标题/副标题/身份/状态/权限摘要/操作。
class ChatHeader extends StatelessWidget {
  const ChatHeader({
    super.key,
    required this.mode,
    required this.title,
    this.subtitle = '',
    this.session,
    this.members = const [],
    this.permissions = const {},
    this.groupProgress = const {},
    this.onOpenInfo,
    this.onOpenDiagnostics,
  });

  final ChatComposerMode mode;
  final String title;
  final String subtitle;
  final SessionModel? session;
  final List<GroupMemberModel> members;
  final Map<String, bool> permissions;
  final Map<String, dynamic> groupProgress;
  final VoidCallback? onOpenInfo;
  final VoidCallback? onOpenDiagnostics;

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    final write = permissions['write'] == true;
    final terminal = permissions['terminal'] == true;
    String? speakerName;
    if (members.isNotEmpty) {
      final current = groupProgress['current_speaker'] as String?;
      for (final m in members) {
        if (m.sessionId == current) {
          speakerName = m.name;
          break;
        }
      }
      if (speakerName == null) {
        for (final m in members) {
          if (m.role != 'user') {
            speakerName = m.name;
            break;
          }
        }
      }
      speakerName ??= members.first.name;
    }
    return Container(
      height: 50,
      padding: const EdgeInsets.symmetric(horizontal: 16),
      decoration: BoxDecoration(
        color: colors.surface,
        border: Border(bottom: BorderSide(color: colors.lineSoft)),
      ),
      child: Row(
        children: [
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              mainAxisAlignment: MainAxisAlignment.center,
              children: [
                Row(
                  children: [
                    Flexible(
                      child: Text(title,
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(
                              fontSize: 14,
                              fontWeight: FontWeight.w700,
                              color: colors.text)),
                    ),
                    if (mode == ChatComposerMode.group && speakerName != null) ...[
                      const SizedBox(width: 6),
                      Text('🤖 $speakerName',
                          style: TextStyle(fontSize: 11, color: colors.text2)),
                    ],
                  ],
                ),
                const SizedBox(height: 2),
                Text(
                  subtitle.isEmpty
                      ? (mode == ChatComposerMode.group
                          ? '${groupProgress['delivery_count'] ?? 0} 轮接力'
                          : (session?.modelDisplayName ?? ''))
                      : subtitle,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(fontSize: 10.5, color: colors.text3),
                ),
              ],
            ),
          ),
          if (write || terminal) ...[
            const SizedBox(width: 6),
            Container(
              padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
              decoration: BoxDecoration(
                color: colors.warning.withValues(alpha: 0.12),
                borderRadius: BorderRadius.circular(6),
              ),
              child: Text(
                '${write ? '写入' : ''}${terminal ? '终端' : ''}',
                style: TextStyle(fontSize: 10, color: colors.warning),
              ),
            ),
          ],
          IconButton(
            tooltip: '会话信息',
            iconSize: 17,
            icon: const Icon(Icons.info_outline, size: 17),
            onPressed: onOpenInfo,
          ),
          IconButton(
            tooltip: '执行诊断',
            iconSize: 17,
            icon: const Icon(Icons.insights_outlined, size: 17),
            onPressed: onOpenDiagnostics,
          ),
        ],
      ),
    );
  }
}

/// 群组控制条：暂停接力（active）→ 开始（重启）→ 继续 / 停止（真实群组生命周期）。
class _GroupControlBar extends StatefulWidget {
  const _GroupControlBar({
    required this.progress,
    required this.onStart,
    required this.onPause,
    required this.onResume,
    required this.onStop,
  });

  final Map<String, dynamic> progress;
  final VoidCallback? onStart;
  final VoidCallback? onPause;
  final VoidCallback? onResume;
  final VoidCallback? onStop;

  @override
  State<_GroupControlBar> createState() => _GroupControlBarState();
}

class _GroupControlBarState extends State<_GroupControlBar> {
  // 修复：_paused 改为服务端状态驱动（progress['auto_relay']），
  // 不用本地乐观更新——避免服务端拒绝后 UI 与后端分叉
  bool get _paused => widget.progress['auto_relay'] != true;

  void _pause() {
    widget.onPause?.call();
  }

  void _start() {
    widget.onStart?.call();
  }

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    final active = !_paused;
    return Container(
      height: 38,
      padding: const EdgeInsets.symmetric(horizontal: 12),
      decoration: BoxDecoration(
        color: colors.surface,
        border: Border(bottom: BorderSide(color: colors.lineSoft)),
      ),
      child: Row(
        children: [
          Icon(Icons.playlist_play, size: 14, color: colors.text2),
          const SizedBox(width: 6),
          Text(
            '${widget.progress['delivery_count'] ?? 0} 轮接力'
            '${widget.progress['max_rounds'] != null && (widget.progress['max_rounds'] as int) > 0 ? '/${widget.progress['max_rounds']}' : ''}',
            style: TextStyle(fontSize: 11, color: colors.text2),
          ),
          const Spacer(),
          if (active && widget.onPause != null)
          _CtrlButton(label: '暂停接力', icon: Icons.pause, onTap: _pause, danger: false),
          if (!active && widget.onStart != null)
          _CtrlButton(label: '开始', icon: Icons.play_arrow, onTap: _start, danger: false),
          if (widget.onStop != null)
          _CtrlButton(label: '停止', icon: Icons.stop, onTap: widget.onStop!, danger: true),
        ],
      ),
    );
  }
}

class _CtrlButton extends StatelessWidget {
  const _CtrlButton({required this.label, required this.icon, required this.onTap, required this.danger});

  final String label;
  final IconData icon;
  final VoidCallback onTap;
  final bool danger;

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    return TextButton(
      onPressed: onTap,
      style: TextButton.styleFrom(
        foregroundColor: danger ? colors.danger : colors.text2,
        padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 0),
        minimumSize: const Size(0, 28),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(icon, size: 14),
          const SizedBox(width: 3),
          Text(label, style: const TextStyle(fontSize: 11)),
        ],
      ),
    );
  }
}
