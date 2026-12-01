import 'package:material_ui/material_ui.dart';

import 'dart:async';

import '../../core/app_store.dart';
import '../../core/live_turn.dart';
import '../../core/models.dart';
import '../theme.dart';
import '../widgets.dart';
import '../dialogs/session_diagnostics_dialog.dart';
import '../dialogs/session_info_dialog.dart';
import '../workbench/chat_composer.dart';
import '../workbench/error_card.dart';
import '../workbench/markdown_text.dart';
import '../workbench/status_bar.dart';
import '../workbench/tool_card.dart';
import '../../windows/session_window.dart';

/// Workbench: session header, message stream with live deltas and tool cards,
/// error card, execution status bar and the composer.
class WorkbenchPage extends StatefulWidget {
  const WorkbenchPage({super.key, required this.store});

  final AppStore store;

  @override
  State<WorkbenchPage> createState() => _WorkbenchPageState();
}

class _WorkbenchPageState extends State<WorkbenchPage> {
  final _scroll = ScrollController();
  List<MessageModel> _messages = const [];
  bool _sessionWindows = false;
String? _loadedSessionId;
  String? _error;
  bool _stickToBottom = true;
  int _workspacePromptSeq = 0;

  AppStore get store => widget.store;

  @override
  void initState() {
    super.initState();
    store.addListener(_onStoreChanged);
    _scroll.addListener(_onScroll);
    unawaited(sessionWindowsSupported().then((supported) {
      if (mounted && supported) setState(() => _sessionWindows = true);
    }));
  }

  @override
  void dispose() {
    store.removeListener(_onStoreChanged);
    _scroll.dispose();
    super.dispose();
  }

  void _onScroll() {
    if (!_scroll.hasClients) return;
    final distance = _scroll.position.maxScrollExtent - _scroll.position.pixels;
    _stickToBottom = distance < 80;
  }

  void _onStoreChanged() {
    final id = store.selectedId;
    if (id != _loadedSessionId) {
      _loadedSessionId = id;
      if (id == null) {
        setState(() => _messages = const []);
      } else {
        _loadMessages(id);
      }
    } else if (id != null) {
      final live = store.liveFor(id);
      if (live != null && !live.running && _messages.isNotEmpty) {
        final last = store.recentEvents.isEmpty ? null : store.recentEvents.last;
        if (last != null && last['kind'] == 'turn_finished' && last['session_id'] == id) {
          _loadMessages(id);
        }
      }
    }
setState(() {});
    _maybePromptWorkspace();
  }

  /// Parity with legacy `_prompt_workspace_required`: a tool refused to run
  /// because the session has no working directory, so ask for one and rebind.
  Future<void> _maybePromptWorkspace() async {
    final seq = store.workspacePromptSeq;
    final sessionId = store.workspacePromptSession;
    if (sessionId == null || seq == 0 || seq == _workspacePromptSeq) return;
    _workspacePromptSeq = seq;
    store.clearWorkspacePrompt();
    if (!mounted) return;
    final controller = TextEditingController();
    final path = await showDialog<String>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('需要工作目录'),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text('该会话尚未绑定工作目录，本地工具无法执行。请输入目录绝对路径后继续。'),
            const SizedBox(height: 12),
            TextField(
              controller: controller,
              decoration: const InputDecoration(
                labelText: '工作目录',
                hintText: '例如 C:\\work\\project',
              ),
              onSubmitted: (value) => Navigator.of(context).pop(value),
            ),
          ],
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(context).pop(),
            child: const Text('取消'),
          ),
          FilledButton(
            onPressed: () => Navigator.of(context).pop(controller.text),
            child: const Text('绑定'),
          ),
        ],
      ),
    );
    final trimmed = path?.trim() ?? '';
    if (trimmed.isEmpty) return;
    await store.setWorkspace(sessionId, trimmed, reason: 'workspace_required');
    if (mounted) setState(() {});
  }

  Future<void> _loadMessages(String id) async {
    final api = store.api;
    if (api == null) return;
    try {
      final rows = await api.messages(id);
      if (!mounted) return;
      setState(() {
        _messages = rows;
        _error = null;
      });
      store.clearLiveText(id);
      _scrollToBottom();
    } catch (error) {
      if (!mounted) return;
      setState(() => _error = error is Exception ? '$error' : '$error');
    }
  }

  void _scrollToBottom() {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!_scroll.hasClients) return;
      _scroll.animateTo(
        _scroll.position.maxScrollExtent,
        duration: const Duration(milliseconds: 160),
        curve: Curves.easeOut,
      );
    });
  }

  Future<void> _send(String text) async {
    final id = store.selectedId;
    if (id == null) return;
    await store.sendMessage(id, text);
    _stickToBottom = true;
    _scrollToBottom();
  }

  Future<void> _openIndependentWindow(SessionModel session) async {
    final supervisor = store.supervisor;
    if (supervisor.port <= 0 || supervisor.token.isEmpty) return;
    await openIndependentSession(
      sessionId: session.id,
      title: session.name,
      port: supervisor.port,
      token: supervisor.token,
    );
  }

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    final session = store.selectedSession;
    if (session == null) {
      return const EmptyState(
        icon: Icons.forum_outlined,
        title: '选择一个会话',
        detail: '会话由后端 Runtime 驱动，切换会话不会打断正在执行的任务',
      );
    }
    final contextPayload = store.contextFor(session.id);
    final memory = (contextPayload?['memory'] as Map?)?.cast<String, dynamic>();
    final memoryAuthorized = memory?['authorized'] == true;
    final permissions = ((contextPayload?['permissions'] as Map?) ?? session.permissions)
        .map((key, value) => MapEntry(key.toString(), value == true));
    final live = store.liveFor(session.id);
    final error = store.errorFor(session.id);
    final streaming = live != null && (live.text.isNotEmpty || live.running);
    final running = live?.running == true || session.isRunning;

    if (streaming && _stickToBottom) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (_scroll.hasClients && _stickToBottom) {
          _scroll.jumpTo(_scroll.position.maxScrollExtent);
        }
      });
    }

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        _Header(
          session: session,
          memoryAuthorized: memoryAuthorized,
          permissions: permissions,
          onOpenWindow: _sessionWindows ? () => _openIndependentWindow(session) : null,
          onOpenDiagnostics: () => showSessionDiagnostics(
            context,
            store: store,
            sessionId: session.id,
            sessionName: session.name,
          ),
          onOpenInfo: () => showSessionInfo(
            context,
            store: store,
            session: session,
            onChanged: () => store.refreshSessions(),
          ),
        ),
        if (_error != null)
          Padding(
            padding: const EdgeInsets.fromLTRB(20, 8, 20, 0),
            child: Text(_error!, style: TextStyle(fontSize: 11, color: colors.danger)),
          ),
        Expanded(
          child: _messages.isEmpty && !streaming
              ? const EmptyState(
                  icon: Icons.chat_bubble_outline,
                  title: '还没有消息',
                  detail: '输入内容后，消息经 REST 发到 Python Runtime，流式结果经 WebSocket 返回',
                )
              : ListView(
                  controller: _scroll,
                  padding: const EdgeInsets.fromLTRB(20, 12, 20, 12),
                  children: [
                    for (final message in _messages) _Bubble(message: message),
                    if (streaming) ...[
                      if (live.tools.isNotEmpty)
                        Padding(
                          padding: const EdgeInsets.only(top: 6),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [for (final tool in live.tools) ToolCard(tool: tool)],
                          ),
                        ),
                      _StreamingBubble(live: live),
                    ],
                    if (error != null)
                      ErrorCard(
                        payload: error,
                        sessionId: session.id,
                        api: store.api,
                        onRetry: () => store.retryTurn(session.id, error['turn_id'] as String?),
                        onContinue: () => store.continueRequest(session.id),
                      ),
                  ],
                ),
        ),
        if (store.readAdviceFor(session.id).isNotEmpty)
          _ReadAdviceBanner(
            advice: store.readAdviceFor(session.id),
            onDismiss: () => store.dismissReadAdvice(session.id),
          ),
        ExecutionStatusBar(
          live: live,
          sessionStatus: session.status,
          index: store.indexFor(session.id),
          readAdvice: store.readAdviceFor(session.id),
        ),
        ChatComposer(
          mode: ChatComposerMode.normal,
          session: session,
          permissions: permissions,
          running: running,
          modelLabel: session.modelDisplayName.isEmpty
              ? session.adapterType
              : session.modelDisplayName,
          metrics: store.sessionMetricsOf(session.id),
          onSend: _send,
          onStop: () => store.stop(session.id),
          onPermission: (permission, grant) =>
            store.setPermission(session.id, permission, grant),
          onWorkspace: (path) =>
            store.setWorkspace(session.id, path, reason: 'composer'),
          onMemoryGrant: (permission, mode, ttl) => store.grantMemory(
            session.id, session.id, permission, mode, ttlSeconds: ttl),
          onOpenMemoryCenter: () => store.setPage(4),
          onMemorySettings: () => store.setPage(4),
        ),
      ],
    );
  }
}

class _Header extends StatelessWidget {
  const _Header({
    required this.session,
    required this.memoryAuthorized,
    required this.permissions,
    required this.onOpenDiagnostics,
    required this.onOpenInfo,
    this.onOpenWindow,
  });

  final SessionModel session;
  final bool memoryAuthorized;
  final Map<String, bool> permissions;
  final VoidCallback? onOpenWindow;
  final VoidCallback onOpenDiagnostics;
  final VoidCallback onOpenInfo;

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    final write = permissions['write'] == true;
    final terminal = permissions['terminal'] == true;
    return Container(
      height: 44,
      padding: const EdgeInsets.symmetric(horizontal: 20),
      decoration: BoxDecoration(border: Border(bottom: BorderSide(color: colors.lineSoft))),
      child: Row(
        children: [
          Flexible(
            child: Text(
              session.name,
              overflow: TextOverflow.ellipsis,
              style: TextStyle(fontSize: 12, fontWeight: FontWeight.w600, color: colors.text),
            ),
          ),
          const SizedBox(width: 8),
          Text(
            session.modelDisplayName.isEmpty ? session.adapterType : session.modelDisplayName,
            style: TextStyle(fontSize: 10, color: colors.text3),
          ),
          const Spacer(),
          Pill(label: routeLabel(session.adapterType), tone: Tone.brand),
          const SizedBox(width: 6),
          Pill(label: session.isRunning ? '执行中' : '空闲', tone: statusTone(session.status)),
          const SizedBox(width: 6),
          Pill(
            label: session.workspacePath == null || session.workspacePath!.isEmpty ? '未绑定目录' : '已绑定目录',
            tone: session.workspacePath == null ? Tone.warn : Tone.idle,
            icon: Icons.folder_outlined,
          ),
          const SizedBox(width: 6),
          Pill(
            label: write || terminal ? '${write ? '写入' : ''}${write && terminal ? '+' : ''}${terminal ? '终端' : ''}权限' : '只读',
            tone: write || terminal ? Tone.warn : Tone.idle,
            icon: Icons.lock_outline,
          ),
          const SizedBox(width: 6),
          Pill(label: memoryAuthorized ? '记忆可读' : '记忆未授权', tone: memoryAuthorized ? Tone.live : Tone.idle),
          const SizedBox(width: 6),
          Tooltip(
            message: '会话诊断：事件回放 / 失败轮次 / 待处理投递',
            child: IconButton(
              onPressed: onOpenDiagnostics,
              iconSize: 15,
              visualDensity: VisualDensity.compact,
              padding: const EdgeInsets.all(4),
              constraints: const BoxConstraints(minWidth: 26, minHeight: 26),
              icon: Icon(Icons.monitor_heart_outlined, color: colors.text3),
            ),
          ),
          Tooltip(
            message: '会话信息：重命名 / 记忆注入 / 权限明细 / 恢复归档',
            child: IconButton(
              onPressed: onOpenInfo,
              iconSize: 15,
              visualDensity: VisualDensity.compact,
              padding: const EdgeInsets.all(4),
              constraints: const BoxConstraints(minWidth: 26, minHeight: 26),
              icon: Icon(Icons.info_outline, color: colors.text3),
            ),
          ),
          if (onOpenWindow != null) ...[
            const SizedBox(width: 6),
            Tooltip(
              message: '在独立窗口中打开',
              child: IconButton(
                onPressed: onOpenWindow,
                iconSize: 15,
                visualDensity: VisualDensity.compact,
                padding: const EdgeInsets.all(4),
                constraints: const BoxConstraints(minWidth: 26, minHeight: 26),
                icon: Icon(Icons.open_in_new, color: colors.text3),
              ),
            ),
          ],
        ],
      ),
    );
  }
}

class _Bubble extends StatelessWidget {
  const _Bubble({required this.message});

  final MessageModel message;

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    final isUser = message.isUser;
    return Align(
      alignment: isUser ? Alignment.centerRight : Alignment.centerLeft,
      child: Container(
        constraints: const BoxConstraints(maxWidth: 760),
        margin: const EdgeInsets.symmetric(vertical: 4),
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 9),
        decoration: BoxDecoration(
          color: isUser ? colors.primary.withValues(alpha: 0.16) : colors.surface,
          borderRadius: BorderRadius.circular(10),
          border: Border.all(color: isUser ? colors.primary.withValues(alpha: 0.35) : colors.lineSoft),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                Text(
                  isUser ? '你' : (message.role == 'system' ? '系统' : 'Agent'),
                  style: TextStyle(fontSize: 9.5, fontWeight: FontWeight.w700, color: colors.text3),
                ),
                if (message.createdAt != null) ...[
                  const SizedBox(width: 6),
                  Text(relativeTime(message.createdAt), style: TextStyle(fontSize: 9, color: colors.text3)),
                ],
              ],
            ),
            const SizedBox(height: 4),
            MarkdownText(message.content),
          ],
        ),
      ),
    );
  }
}

class _StreamingBubble extends StatelessWidget {
  const _StreamingBubble({required this.live});

  final LiveTurn live;

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    final text = live.text;
    return Align(
      alignment: Alignment.centerLeft,
      child: Container(
        constraints: const BoxConstraints(maxWidth: 760),
        margin: const EdgeInsets.symmetric(vertical: 4),
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 9),
        decoration: BoxDecoration(
          color: colors.surface,
          borderRadius: BorderRadius.circular(10),
          border: Border.all(color: colors.primary.withValues(alpha: 0.35)),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                Text('Agent', style: TextStyle(fontSize: 9.5, fontWeight: FontWeight.w700, color: colors.text3)),
                const SizedBox(width: 6),
                if (live.running)
                  Text('流式输出中…', style: TextStyle(fontSize: 9, color: colors.primary)),
              ],
            ),
            const SizedBox(height: 4),
            if (text.isEmpty)
              Text('等待首个增量…', style: TextStyle(fontSize: 11, color: colors.text3))
            else
              MarkdownText(text),
          ],
        ),
      ),
    );
  }
}
/// Non-blocking banner for duplicate / stale reads. It mirrors the system
/// note the Agent already received; dismissing it only clears the UI.
class _ReadAdviceBanner extends StatelessWidget {
  const _ReadAdviceBanner({required this.advice, required this.onDismiss});

  final List<Map<String, dynamic>> advice;
  final VoidCallback onDismiss;

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    final latest = advice.last;
    final changed = latest['changed'] == true;
    final path = latest['path']?.toString() ?? '';
    final window = '${latest['first_line'] ?? '?'}-${latest['last_line'] ?? '?'}';
    final count = (latest['repeat_count'] as num?)?.toInt() ?? 0;
    final hint = latest['hint']?.toString() ?? '';
    final headline = changed
        ? '文件已变更（此前版本 ${latest['previous_version'] ?? '未知'}）'
        : (count > 0 ? '同一区间已读过 $count 次，内容未变' : '读取提示');
    return Container(
      margin: const EdgeInsets.fromLTRB(24, 4, 24, 0),
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
      decoration: BoxDecoration(
        color: colors.surface2,
        borderRadius: BorderRadius.circular(7),
        border: Border.all(color: colors.warning.withValues(alpha: 0.35)),
      ),
      child: Row(
        children: [
          Icon(Icons.content_copy_outlined, size: 12, color: colors.warning),
          const SizedBox(width: 6),
          Expanded(
            child: Text(
              '读取提示 · $path L$window · $headline${hint.isEmpty ? '' : ' · $hint'}'
              '${advice.length > 1 ? '（本轮共 ${advice.length} 条）' : ''}',
              maxLines: 2,
              overflow: TextOverflow.ellipsis,
              style: TextStyle(fontSize: 10, color: colors.text2),
            ),
          ),
          Text('仅提示', style: TextStyle(fontSize: 9, color: colors.text3)),
          IconButton(
            visualDensity: VisualDensity.compact,
            iconSize: 13,
            tooltip: '收起',
            onPressed: onDismiss,
            icon: Icon(Icons.close, size: 13, color: colors.text3),
          ),
        ],
      ),
    );
  }
}
