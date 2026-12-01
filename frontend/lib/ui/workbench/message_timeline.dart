import 'package:material_ui/material_ui.dart';

import '../../core/models.dart';
import '../../core/unified_message.dart';
import '../theme.dart';
import '../widgets.dart';
import 'chat_cards.dart';
import 'markdown_text.dart';

/// 时间线条目：消息（用户/Agent）或真实执行事件（工具/变更/测试/进度）。
class TimelineItem {
  const TimelineItem({
    required this.kind,
    required this.at,
    this.message,
    this.tool,
    this.diff,
    this.test,
    this.progress,
    this.unified,
    this.dividerLabel,
    this.dividerTone = 'neutral',
  });

  final TimelineItemKind kind;
  final String at; // created_at（排序键）
  final MessageModel? message;
  final ToolEventData? tool;
  final FileDiffData? diff;
  final TestResultData? test;
  final ProgressData? progress;
  final UnifiedMessage? unified;
  /// 分隔条文案：只有 [TimelineItemKind.divider] 使用（群组轮次/验收/重试）。
  final String? dividerLabel;
  /// 分隔条语气：neutral / success / danger / warning。
  final String dividerTone;
}

enum TimelineItemKind { message, tool, diff, test, progress, divider }

class ToolEventData {
  const ToolEventData({
    required this.name,
    required this.status,
    this.args = '',
    this.result = '',
    this.durationMs,
    this.exitCode,
  });

  final String name;
  final String status;
  final String args;
  final String result;
  final int? durationMs;
  final int? exitCode;
}

class FileDiffData {
  const FileDiffData({required this.path, this.patch = '', this.status = ''});

  final String path;
  final String patch;
  final String status;
}

class TestResultData {
  const TestResultData({
    required this.summary,
    this.passed,
    this.failed,
    this.status = '',
  });

  final String summary;
  final int? passed;
  final int? failed;
  final String status;
}

class ProgressData {
  const ProgressData({required this.turnCount, this.running = false, this.status = '', this.chainDepth = 0});

  final int turnCount;
  final bool running;
  final String status;
  final int chainDepth;
}

/// 消息渲染：用户浅灰气泡；Agent 正文无大面积背景（细边框 + 身份标识）；
/// 系统提示弱化。
class MessageRenderer extends StatelessWidget {
  const MessageRenderer({
    super.key,
    required this.message,
    required this.isUser,
    this.unified,
    this.onOpen,
  });

  final MessageModel message;
  final bool isUser;
  final UnifiedMessage? unified;
  /// 点开消息详情（统一消息 DTO + 投递列表 + 失败重试）。
  final VoidCallback? onOpen;

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    final content = message.content.trim();
    // 文档 §5：前端只根据事件更新视图——状态徽标来自统一 DTO 的 status 字段。
    final showStatus = unified != null &&
        unified!.status != MessageStatus.unknown &&
        unified!.status != MessageStatus.created;
    return InkWell(
      onTap: onOpen,
      borderRadius: BorderRadius.circular(12),
      child: Container(
        margin: const EdgeInsets.only(bottom: 10),
      padding: const EdgeInsets.all(11),
      decoration: BoxDecoration(
        color: isUser ? colors.surface2 : Colors.transparent,
        borderRadius: BorderRadius.circular(12),
        border: isUser
            ? null
            : Border.all(color: colors.lineSoft),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Icon(
                isUser ? Icons.person_outline : Icons.smart_toy_outlined,
                size: 14,
                color: isUser ? colors.text2 : colors.lime,
              ),
              const SizedBox(width: 5),
              Text(
                isUser ? '用户' : (message.role == 'assistant' ? 'Agent' : message.role),
                style: TextStyle(fontSize: 11, fontWeight: FontWeight.w600, color: colors.text2),
              ),
              if (showStatus) ...[
                const SizedBox(width: 6),
                _StatusPill(status: unified!.status),
              ],
              const Spacer(),
              Text(_shortTime(message.createdAt ?? ''),
                  style: TextStyle(fontSize: 9.5, color: colors.text3)),
              if (onOpen != null)
                // 正文是可选中文本（会吃点击），详情入口必须用独立按钮。
                IconButton(
                  onPressed: onOpen,
                  tooltip: '查看消息详情',
                  visualDensity: VisualDensity.compact,
                  padding: EdgeInsets.zero,
                  constraints: const BoxConstraints.tightFor(width: 22, height: 22),
                  icon: Icon(Icons.info_outline, size: 13, color: colors.text3),
                ),
            ],
          ),
          const SizedBox(height: 4),
          MarkdownText(content, fontSize: 14.5),
        ],
      ),
      ),
    );
  }

  String _shortTime(String? value) {
    final v = value ?? '';
    if (v.length < 16) return v;
    return v.substring(5, 16).replaceAll('T', ' ');
  }
}

/// 消息状态徽标（文档 §5：前端只根据事件更新视图，不自行推断后端状态）。
class _StatusPill extends StatelessWidget {
  const _StatusPill({required this.status});

  final MessageStatus status;

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    final color = switch (status.tone) {
      'live' => colors.lime,
      'success' => colors.success,
      'error' => colors.danger,
      'warning' => colors.warning,
      'info' => colors.primary,
      _ => colors.text3,
    };
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 5, vertical: 1.5),
      decoration: BoxDecoration(
        color: color.withValues(alpha: 0.12),
        borderRadius: BorderRadius.circular(4),
        border: Border.all(color: color.withValues(alpha: 0.3)),
      ),
      child: Text(
        status.label,
        style: TextStyle(fontSize: 8.5, fontWeight: FontWeight.w600, color: color),
      ),
    );
  }
}

/// 统一时间线：虚拟列表（ListView.builder）、增量更新、滚动语义——
/// 默认贴底；用户上翻不强制拉回；提供"回到最新"按钮。
class MessageTimeline extends StatefulWidget {
  const MessageTimeline({
    super.key,
    required this.items,
    this.emptyTitle = '还没有消息',
    this.emptyDetail = '输入内容后，消息经 REST 发到 Python Runtime',
    this.onLoadMore,
    this.loadingMore = false,
    this.onOpenMessage,
  });

  final List<TimelineItem> items;
  final String emptyTitle;
  final String emptyDetail;
  final Future<void> Function()? onLoadMore;
  final bool loadingMore;
  /// 消息详情入口（统一消息 DTO / 投递 / 重试）。
  final ValueChanged<MessageModel>? onOpenMessage;

  @override
  State<MessageTimeline> createState() => _MessageTimelineState();
}

class _MessageTimelineState extends State<MessageTimeline> {
  final _scroll = ScrollController();
  bool _stickToBottom = true;
  bool _loadingMoreTriggered = false;

  @override
  void initState() {
    super.initState();
    _scroll.addListener(_onScroll);
  }

  @override
  void dispose() {
    _scroll.dispose();
    super.dispose();
  }

  void _onScroll() {
    if (!_scroll.hasClients) return;
    final distance = _scroll.position.maxScrollExtent - _scroll.position.pixels;
    final stick = distance < 80;
    if (stick != _stickToBottom) setState(() => _stickToBottom = stick);
    // 文档 §7：历史分页——滚到顶触发加载更早消息
    if (widget.onLoadMore != null && !widget.loadingMore && !_loadingMoreTriggered) {
      if (_scroll.position.pixels <= 0 && _scroll.position.maxScrollExtent > 0) {
        _loadingMoreTriggered = true;
        widget.onLoadMore!().whenComplete(() {
          _loadingMoreTriggered = false;
          if (mounted) setState(() {});
        });
      }
    }
  }

  void _jumpToLatest() {
    if (_scroll.hasClients) {
      _scroll.animateTo(_scroll.position.maxScrollExtent,
          duration: const Duration(milliseconds: 220), curve: Curves.easeOut);
    }
  }

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    // 增量更新：用户原本贴底时，新内容到达自动滚到底（不强制拉回上翻用户）
    if (_stickToBottom) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (_stickToBottom && _scroll.hasClients) {
          _scroll.jumpTo(_scroll.position.maxScrollExtent);
        }
      });
    }
    if (widget.items.isEmpty) {
      return ListView(
        children: [
          const SizedBox(height: 80),
          EmptyState(
            icon: Icons.chat_bubble_outline,
            title: widget.emptyTitle,
            detail: widget.emptyDetail,
          ),
        ],
      );
    }
    return Stack(
      children: [
        ListView.builder(
          controller: _scroll,
          padding: const EdgeInsets.fromLTRB(16, 12, 16, 12),
          itemCount: widget.items.length + (widget.loadingMore ? 1 : 0),
          itemBuilder: (context, index) {
            if (widget.loadingMore && index == 0) {
              return const Padding(
                padding: EdgeInsets.only(bottom: 8),
                child: Center(
                  child: SizedBox(
                    width: 16, height: 16,
                    child: CircularProgressIndicator(strokeWidth: 2),
                  ),
                ),
              );
            }
            final item = widget.items[index - (widget.loadingMore ? 1 : 0)];
            return switch (item.kind) {
              TimelineItemKind.message => MessageRenderer(
                  message: item.message!,
                  isUser: item.message!.role == 'user',
                  unified: item.unified,
                  onOpen: widget.onOpenMessage == null || item.message!.id == 'live'
                      ? null
                      : () => widget.onOpenMessage!(item.message!),
                ),
              TimelineItemKind.tool => ToolEventCard(
                  kind: 'tool',
                  toolName: item.tool!.name,
                  status: item.tool!.status,
                  args: item.tool!.args,
                  result: item.tool!.result,
                  durationMs: item.tool!.durationMs,
                  exitCode: item.tool!.exitCode,
                ),
              TimelineItemKind.diff => FileDiffCard(
                  path: item.diff!.path,
                  patch: item.diff!.patch,
                  status: item.diff!.status,
                ),
              TimelineItemKind.test => TestResultCard(
                  summary: item.test!.summary,
                  passed: item.test!.passed,
                  failed: item.test!.failed,
                  status: item.test!.status,
                ),
              TimelineItemKind.progress => TaskProgressCard(
                  turnCount: item.progress!.turnCount,
                  running: item.progress!.running,
                  status: item.progress!.status,
                  chainDepth: item.progress!.chainDepth,
                ),
              TimelineItemKind.divider => TimelineDivider(
                  label: item.dividerLabel ?? '',
                  tone: item.dividerTone,
                ),
            };
          },
        ),
        if (!_stickToBottom)
          Positioned(
            bottom: 12,
            left: 0,
            right: 0,
            child: Center(
              child: TextButton.icon(
                onPressed: _jumpToLatest,
                icon: const Icon(Icons.keyboard_arrow_down, size: 16),
                label: const Text('回到最新'),
                style: TextButton.styleFrom(
                  backgroundColor: colors.surface,
                  foregroundColor: colors.text2,
                ),
              ),
            ),
          ),
      ],
    );
  }
}
