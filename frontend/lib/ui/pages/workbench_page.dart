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
  const WorkbenchPage({
    super.key,
    required this.store,
    this.openMessageDetailOnLoad = false,
  });

  final AppStore store;

  /// 验收钩子（`--probe=message-detail`）：加载完消息后自动打开最新一条的详情，
  /// 让 exe 自带的启动截图能拍到详情弹层（截图器只在启动阶段工作）。
  final bool openMessageDetailOnLoad;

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
        autoOpenDetail: widget.openMessageDetailOnLoad,
      ),
      onSend: (text) async {
        await store.sendUnifiedMessage(session.id, text);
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
  const MessageTimelineArea({
    super.key,
    required this.store,
    required this.sessionId,
    this.autoOpenDetail = false,
  });

  final AppStore store;
  final String sessionId;
  /// 验收钩子：加载完自动打开最新消息详情（配合 `--probe=message-detail` 截图）。
  final bool autoOpenDetail;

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

  static const _initialMessageLimit = 120;
  static const _olderMessageLimit = 120;
  /// 统一消息分页游标（上一页最早一条的 sequence）。
  int? _oldestSequence;
  bool _autoOpenedDetail = false;

  Future<void> _loadMessages() async {
    final generation = ++_loadGeneration; // 代际校验：会话切换后旧请求失效
    final api = widget.store.api;
    if (api == null) return;
    try {
      // 首屏只拉最近 120 条：500 条全量 + 全量事件会让 RSS 顶到 400MB+，
      // 也是长会话触发引擎崩溃的主要入口。统一消息接口按 sequence 游标分页。
      final page = await api.unifiedMessages(
        'direct:${widget.sessionId}',
        limit: _initialMessageLimit,
      );
      final rows = _unifiedToMessages(page);
      if (!mounted || generation != _loadGeneration) return; // 过期响应丢弃
      setState(() {
        _messages = rows;
        _oldestSequence = page['next_before'] as int?;
        _loading = false;
      });
      unawaited(widget.store.loadSessionEvents(widget.sessionId));
      _maybeAutoOpenDetail();
    } catch (_) {
      // 统一消息接口不可用时的降级路径：退回会话消息接口（只取末尾一段）。
      try {
        final rows = await api.messages(
          widget.sessionId,
          limit: _initialMessageLimit,
          tail: true,
        );
        if (!mounted || generation != _loadGeneration) return;
        setState(() {
          _messages = rows;
          _oldestSequence = null;
          _loading = false;
        });
        unawaited(widget.store.loadSessionEvents(widget.sessionId));
        _maybeAutoOpenDetail();
      } catch (_) {
        if (!mounted || generation != _loadGeneration) return;
        setState(() => _loading = false);
      }
    }
  }

  void _maybeAutoOpenDetail() {
    if (!widget.autoOpenDetail || _autoOpenedDetail || _messages.isEmpty) return;
    _autoOpenedDetail = true;
    final target = _messages.last;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) unawaited(_openMessageDetail(target));
    });
  }

  /// 统一消息 DTO → 时间线模型（Direct 会话由后端把 session 消息映射成统一结构）。
  List<MessageModel> _unifiedToMessages(Map<String, dynamic> page) {
    final items = (page['items'] as List?) ?? const [];
    return [
      for (final raw in items)
        if (raw is Map)
          MessageModel(
            id: raw['message_id'] as String? ?? '',
            role: raw['sender_type'] == 'user' ? 'user' : 'assistant',
            kind: 'text',
            content: raw['content'] as String? ?? '',
            turnId: raw['source_turn_id'] as String?,
            createdAt: raw['created_at'] as String?,
            metadata: ((raw['metadata'] as Map?) ?? const {}).cast<String, dynamic>(),
          ),
    ];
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
      onOpenMessage: _openMessageDetail,
    );
  }

  /// 统一消息详情：GET /messages/{id} + GET /messages/{id}/deliveries，
  /// 失败/不确定的投递给「重试」按钮（POST /messages/{id}/retry）。
  Future<void> _openMessageDetail(MessageModel message) async {
    final api = widget.store.api;
    if (api == null) return;
    Map<String, dynamic> detail;
    List<Map<String, dynamic>> deliveries;
    try {
      detail = await api.messageDetail(message.id);
      deliveries = await api.messageDeliveries(message.id);
    } catch (error) {
      if (!mounted) return;
      showDialog<void>(
        context: context,
        builder: (_) => AlertDialog(
          title: const Text('消息详情不可用'),
          content: Text('$error'),
          actions: [
            TextButton(onPressed: () => Navigator.of(context).pop(), child: const Text('关闭')),
          ],
        ),
      );
      return;
    }
    if (!mounted) return;
    await showDialog<void>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        title: const Text('消息详情'),
        content: SizedBox(
          width: 520,
          child: SingleChildScrollView(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              mainAxisSize: MainAxisSize.min,
              children: [
                Text('message_id：${message.id}',
                    style: const TextStyle(fontSize: 11.5, fontFamily: 'monospace')),
                const SizedBox(height: 6),
                Text('status：${(detail['message'] as Map?)?['status'] ?? '-'}',
                    style: const TextStyle(fontSize: 11.5)),
                const SizedBox(height: 10),
                Text('投递（${deliveries.length}）',
                    style: const TextStyle(fontWeight: FontWeight.w600, fontSize: 12)),
                const SizedBox(height: 4),
                if (deliveries.isEmpty)
                  const Text('无关联投递（Direct 会话不经投递表）',
                      style: TextStyle(fontSize: 11.5)),
                for (final delivery in deliveries)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 4),
                    child: Text(
                      '${delivery['target_session_id'] ?? '-'} · '
                      '${delivery['stage'] ?? delivery['status'] ?? '-'} · '
                      'attempts=${delivery['attempts'] ?? 0}'
                      '${(delivery['last_error'] ?? '').toString().isEmpty ? '' : ' · ${delivery['last_error']}'}',
                      style: const TextStyle(fontSize: 11.5),
                    ),
                  ),
              ],
            ),
          ),
        ),
        actions: [
          if (deliveries.any((d) => d['status'] == 'failed' || d['status'] == 'uncertain'))
            TextButton(
              onPressed: () async {
                try {
                  final result = await api.retryMessage(message.id);
                  if (!mounted) return;
                  ScaffoldMessenger.of(context).showSnackBar(
                    SnackBar(content: Text('已重试 ${result['count'] ?? 0} 条投递')),
                  );
                } catch (error) {
                  if (!mounted) return;
                  ScaffoldMessenger.of(context).showSnackBar(
                    SnackBar(content: Text('重试被拒绝：$error')),
                  );
                }
                if (dialogContext.mounted) Navigator.of(dialogContext).pop();
              },
              child: const Text('重试失败投递'),
            ),
          TextButton(
            onPressed: () => Navigator.of(dialogContext).pop(),
            child: const Text('关闭'),
          ),
        ],
      ),
    );
  }

  /// 文档 §7：历史分页——加载更早消息。
  Future<void> _loadOlder() async {
    if (_loadingMore) return;
    setState(() => _loadingMore = true);
    try {
      final api = widget.store.api;
      if (api == null) return;
      final anchor = _oldestSequence;
      if (anchor == null) return;
      // 统一消息游标：before = 当前最早一条的 sequence，真正拿"更早"的一段。
      final page = await api.unifiedMessages(
        'direct:${widget.sessionId}',
        limit: _olderMessageLimit,
        before: anchor,
      );
      final older = _unifiedToMessages(page);
      final existingIds = _messages.map((m) => m.id).toSet();
      final newOnes = older.where((m) => !existingIds.contains(m.id)).toList();
      final next = page['next_before'] as int?;
      if (mounted) {
        setState(() {
          if (newOnes.isNotEmpty) _messages = [...newOnes, ..._messages];
          _oldestSequence = next ?? (newOnes.isEmpty ? null : _oldestSequence);
        });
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
