import 'package:material_ui/material_ui.dart';

import 'dart:async';

import '../../core/app_store.dart';
import '../../core/models.dart';
import '../dialogs/session_diagnostics_dialog.dart';
import '../dialogs/session_info_dialog.dart';
import '../widgets.dart';
import '../workbench/chat_composer.dart';
import '../workbench/chat_scaffold.dart';
import '../workbench/message_timeline.dart';

/// 工作台：普通会话统一骨架（ChatScaffold：头部 + 时间线 + ChatComposer）。
///
/// 性能与语义树稳定性：流式增量（assistant_delta / 工具事件）只重建
/// [MessageTimelineArea]（自监听 store），头部与 Composer 骨架只在结构
/// 变更（会话切换 / 轮次结束 / 错误 / 工作区提示）时重建——避免整树
/// 每帧重建导致的 AXTree 语义节点风暴。
class WorkbenchPage extends StatefulWidget {
  const WorkbenchPage({super.key, required this.store});

  final AppStore store;

  @override
  State<WorkbenchPage> createState() => _WorkbenchPageState();
}

class _WorkbenchPageState extends State<WorkbenchPage> {
  String? _loadedSessionId;
  Map<String, dynamic>? _lastError;
  int _workspacePromptSeq = 0;

  AppStore get store => widget.store;

  @override
  void initState() {
    super.initState();
    store.addListener(_onStoreChanged);
  }

  @override
  void dispose() {
    store.removeListener(_onStoreChanged);
    super.dispose();
  }

  void _onStoreChanged() {
    final id = store.selectedId;
    final error = id == null ? null : store.errorFor(id);
    var structural = false;
    if (id != _loadedSessionId) {
      _loadedSessionId = id;
      structural = true;
    } else if (id != null) {
      final live = store.liveFor(id);
      if (live != null && !live.running && _hasTurnFinished(id)) {
          structural = true; // 轮次结束：骨架刷新（时间线自行重载消息）
        }
    }
    if (error != _lastError) {
      _lastError = error;
      structural = true;
    }
    if (structural) {
      setState(() {});
    }
    _maybePromptWorkspace();
  }

  bool _hasTurnFinished(String id) {
    for (final e in store.recentEvents.reversed) {
      if (e['session_id'] == id) {
        return e['kind'] == 'turn_finished';
      }
    }
    return false;
  }

  /// Parity with legacy `_prompt_workspace_required`: a tool refused to run
  /// because the session has no working directory, so ask for one and rebind.
  Future<void> _maybePromptWorkspace() async {
    final seq = store.workspacePromptSeq;
    final session = store.selectedSession;
    if (session == null || seq == 0 || seq <= _workspacePromptSeq) return;
    _workspacePromptSeq = seq;
    if (session.workspacePath != null) return;
    final granted = await showDialog<bool>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        title: const Text('绑定工作目录'),
        content: const Text('本地工具需要工作目录。是否现在绑定？'),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(dialogContext, false),
            child: const Text('稍后'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(dialogContext, true),
            child: const Text('去绑定'),
          ),
        ],
      ),
    );
    if (granted == true && mounted) {
      store.setPage(0);
    }
  }

  @override
  Widget build(BuildContext context) {
    final session = store.selectedSession;
    if (session == null) {
      return const EmptyState(
        icon: Icons.forum_outlined,
        title: '选择一个会话',
        detail: '会话由后端 Runtime 驱动，切换会话不会打断正在执行的任务',
      );
    }
    final contextPayload = store.contextFor(session.id);
    final permissions = ((contextPayload?['permissions'] as Map?) ?? session.permissions)
        .map((key, value) => MapEntry(key.toString(), value == true));

    return ChatScaffold(
      mode: ChatComposerMode.normal,
      session: session,
      title: session.name,
      subtitle: session.modelDisplayName.isEmpty ? session.adapterType : session.modelDisplayName,
      permissions: permissions,
      running: store.liveFor(session.id)?.running == true || session.isRunning,
      modelLabel: session.modelDisplayName.isEmpty ? session.adapterType : session.modelDisplayName,
      metrics: store.sessionMetricsOf(session.id),
      items: const [],
      timelineArea: MessageTimelineArea(
        store: store,
        sessionId: session.id,
      ),
      onSend: (text) async {
        await store.sendMessage(session.id, text);
        unawaited(store.loadSessionMetrics(session.id));
      },
      onPermission: (permission, grant) =>
          store.setPermission(session.id, permission, grant),
      onWorkspace: (path) => _workspaceDialog(session.id, path),
      errorCard: _lastError == null
          ? null
          : ChatErrorCard(
              payload: _lastError!,
              sessionId: session.id,
              onRetry: () => store.retryTurn(
                  session.id, _lastError!['turn_id'] as String?),
              onContinue: () => store.continueRequest(session.id),
            ),
      onOpenInfo: () => showSessionInfo(
        context,
        store: store,
        session: session,
        onChanged: () => store.refreshSessions(),
      ),
      onOpenDiagnostics: () => showSessionDiagnostics(
        context,
        store: store,
        sessionId: session.id,
        sessionName: session.name,
      ),
      readAdvice: store.readAdviceFor(session.id),
      onDismissReadAdvice: () => store.dismissReadAdvice(session.id),
    );
  }

  Future<void> _workspaceDialog(String sessionId, String? current) async {
    final controller = TextEditingController(text: current ?? '');
    final result = await showDialog<String>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        title: const Text('绑定工作目录'),
        content: SizedBox(
          width: 520,
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              const Text('输入本机绝对路径；切换目录会撤销写入/终端授权。留空表示解除绑定。',
                  style: TextStyle(fontSize: 11)),
              const SizedBox(height: 8),
              TextField(
                controller: controller,
                style: const TextStyle(fontSize: 12),
                decoration: const InputDecoration(hintText: r'例如 G:\work\project'),
              ),
            ],
          ),
        ),
        actions: [
          TextButton(
              onPressed: () => Navigator.pop(dialogContext),
              child: const Text('取消')),
          TextButton(
              onPressed: () => Navigator.pop(dialogContext, ''),
              child: const Text('解除绑定')),
          FilledButton(
            onPressed: () => Navigator.pop(dialogContext, controller.text.trim()),
            child: const Text('应用'),
          ),
        ],
      ),
    );
    controller.dispose();
    if (result == null) return;
    await store.setWorkspace(sessionId, result.isEmpty ? null : result, reason: 'composer');
  }
}

/// 时间线区：自监听 store——流式增量与工具事件只重建本区域（虚拟列表），
/// 不触及头部/Composer 语义节点。轮次结束自动重载消息。
class MessageTimelineArea extends StatefulWidget {
  const MessageTimelineArea({super.key, required this.store, required this.sessionId});

  final AppStore store;
  final String sessionId;

  @override
  State<MessageTimelineArea> createState() => _MessageTimelineAreaState();
}

class _MessageTimelineAreaState extends State<MessageTimelineArea> {
  List<MessageModel> _messages = const [];
  bool _loading = true;
  bool _loadingMore = false;
  int _loadGeneration = 0; // 异步请求代际：会话切换时使旧请求失效
  Set<String> _processedTurnIds = {}; // 已处理的 turn_id，防重复刷新

  @override
  void initState() {
    super.initState();
    widget.store.addListener(_onStoreChanged);
    _loadMessages();
  }

  @override
  void didUpdateWidget(covariant MessageTimelineArea oldWidget) {
    super.didUpdateWidget(oldWidget);
    // 修复：sessionId 变化时重新加载（旧版缺失此方法导致会话切换后消息不刷新）
    if (oldWidget.sessionId != widget.sessionId) {
      _processedTurnIds = {};
      _loadMessages();
    }
  }

  @override
  void dispose() {
    widget.store.removeListener(_onStoreChanged);
    super.dispose();
  }

  void _onStoreChanged() {
    final s = widget.store;
    if (!mounted) return;
    // 修复：按 turn_id 一次性处理完成事件（旧版 _hasTurnFinished 持续返回 true）
    final live = s.liveFor(widget.sessionId);
    if (live != null && !live.running) {
      final turnId = live.turnId;
      if (turnId != null && _hasTurnFinished(turnId) && !_processedTurnIds.contains(turnId)) {
        _processedTurnIds.add(turnId);
        unawaited(_loadMessages());
        return;
      }
    }
    setState(() {});
  }

  bool _hasTurnFinished(String turnId) {
    for (final e in widget.store.recentEvents.reversed) {
      if (e['session_id'] == widget.sessionId && e['kind'] == 'turn_finished') {
        final eventTurnId = e['turn_id'] as String?;
        if (eventTurnId == turnId || turnId.isEmpty) return true;
      }
    }
    return false;
  }

  Future<void> _loadMessages() async {
    final generation = ++_loadGeneration; // 代际校验：会话切换后旧请求失效
    final api = widget.store.api;
    if (api == null) return;
    try {
      final rows = await api.messages(widget.sessionId);
      if (!mounted || generation != _loadGeneration) return; // 过期响应丢弃
      setState(() {
        _messages = rows;
        _loading = false;
      });
      unawaited(widget.store.loadSessionEvents(widget.sessionId));
    } catch (_) {
      if (!mounted || generation != _loadGeneration) return;
      setState(() => _loading = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final events = widget.store.sessionEventsOf(widget.sessionId) ?? const <Map<String, dynamic>>[];
    final live = widget.store.liveFor(widget.sessionId);
    final items = <TimelineItem>[
      for (final message in _messages)
        TimelineItem(
            kind: TimelineItemKind.message,
            at: message.createdAt ?? '',
            message: message,
            unified: widget.store.messageStatusOf(message.id)),
      for (final e in events)
        if ((e['kind'] == 'tool_call' || e['kind'] == 'tool_result' || e['kind'] == 'command') &&
            (e['tool_name'] as String?)?.isNotEmpty == true)
          TimelineItem(
            kind: TimelineItemKind.tool,
            at: (e['created_at'] as String?) ?? '',
            tool: ToolEventData(
              name: e['tool_name'] as String? ?? '',
              status: (e['status'] as String?) ?? '',
              args: _payloadText(e['payload'], 'args'),
              result: _firstPayloadText(e['payload'], ['result', 'result_text']),
              durationMs: _payloadInt(e['payload'], 'duration_ms'),
              exitCode: _payloadInt(e['payload'], 'exit_code'),
            ),
          ),
      for (final e in events)
        if (e['kind'] == 'file_change' && (e['tool_name'] as String?)?.isNotEmpty == true)
          TimelineItem(
            kind: TimelineItemKind.diff,
            at: (e['created_at'] as String?) ?? '',
            diff: FileDiffData(
              path: e['tool_name'] as String? ?? '',
              patch: _payloadText(e['payload'], 'patch'),
              status: (e['status'] as String?) ?? '',
            ),
          ),
      for (final e in events)
        if (e['kind'] == 'test_result')
          TimelineItem(
            kind: TimelineItemKind.test,
            at: (e['created_at'] as String?) ?? '',
            test: TestResultData(
              summary: _testSummary(e),
              passed: _payloadInt(e['payload'], 'passed'),
              failed: _payloadInt(e['payload'], 'failed'),
              status: (e['status'] as String?) ?? '',
            ),
          ),
      if (live != null && live.text.trim().isNotEmpty)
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
    ]..sort((a, b) => a.at.compareTo(b.at));

    return MessageTimeline(
      items: items,
      emptyTitle: _loading ? '加载中…' : '还没有消息',
      emptyDetail: '输入内容后，消息经 REST 发到 Python Runtime',
      onLoadMore: _loadOlder,
      loadingMore: _loadingMore,
    );
  }

  /// 文档 §7：历史分页——加载更早消息。
  Future<void> _loadOlder() async {
    if (_loadingMore) return;
    setState(() => _loadingMore = true);
    try {
      final api = widget.store.api;
      if (api == null) return;
      final older = await api.messages(widget.sessionId, limit: 50);
      final existingIds = _messages.map((m) => m.id).toSet();
      final newOnes = older.where((m) => !existingIds.contains(m.id)).toList();
      if (newOnes.isNotEmpty && mounted) {
        setState(() => _messages = [...newOnes, ..._messages]);
      }
    } finally {
      if (mounted) setState(() => _loadingMore = false);
    }
  }

  String _payloadText(Map<String, dynamic>? payload, String key) {
    if (payload == null) return '';
    final value = payload[key];
    return value is String ? value : '';
  }

  String _firstPayloadText(Map<String, dynamic>? payload, List<String> keys) {
    for (final key in keys) {
      final value = _payloadText(payload, key);
      if (value.isNotEmpty) return value;
    }
    return '';
  }

  String _testSummary(Map<String, dynamic> e) {
    final summary = _firstPayloadText(e['payload'], ['summary', 'message']);
    return summary.isEmpty ? (e['tool_name'] as String? ?? '测试结果') : summary;
  }

  int? _payloadInt(Map<String, dynamic>? payload, String key) {
    if (payload == null) return null;
    final value = payload[key];
    if (value is int) return value;
    if (value is num) return value.toInt();
    if (value is String) return int.tryParse(value);
    return null;
  }
}
