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
class WorkbenchPage extends StatefulWidget {
  const WorkbenchPage({super.key, required this.store});

  final AppStore store;

  @override
  State<WorkbenchPage> createState() => _WorkbenchPageState();
}

class _WorkbenchPageState extends State<WorkbenchPage> {
  List<MessageModel> _messages = const [];
  String? _loadedSessionId;
  String? _error;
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
    if (id != _loadedSessionId) {
      _loadedSessionId = id;
      if (id == null) {
        setState(() {
          _messages = const [];
          _error = null;
        });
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
      // 执行事件（工具/变更/测试卡片数据源）随消息一起刷新
      unawaited(store.loadSessionEvents(id));
    } catch (error) {
      if (!mounted) return;
      setState(() => _error = '$error');
    }
  }

  Future<void> _send(String text) async {
    final session = store.selectedSession;
    if (session == null) return;
    await store.sendMessage(session.id, text);
    unawaited(store.loadSessionMetrics(session.id));
    unawaited(store.loadSessionEvents(session.id));
    await _loadMessages(session.id);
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
    final live = store.liveFor(session.id);
    final apiError = store.errorFor(session.id);
    final loadError = _error;
    final running = live?.running == true || session.isRunning;

    // 统一时间线：消息 + 真实执行事件（工具/命令/文件变更/测试）按时间合并
    final events = store.sessionEventsOf(session.id) ?? const <Map<String, dynamic>>[];
    final items = <TimelineItem>[
      for (final message in _messages)
        TimelineItem(
            kind: TimelineItemKind.message,
            at: message.createdAt ?? '',
            message: message),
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

    return ChatScaffold(
      mode: ChatComposerMode.normal,
      session: session,
      title: session.name,
      subtitle: session.modelDisplayName.isEmpty ? session.adapterType : session.modelDisplayName,
      permissions: permissions,
      running: running,
      modelLabel: session.modelDisplayName.isEmpty ? session.adapterType : session.modelDisplayName,
      metrics: store.sessionMetricsOf(session.id),
      items: items,
      onSend: _send,
      onStop: () => store.stop(session.id),
      onPermission: (permission, grant) =>
          store.setPermission(session.id, permission, grant),
      onWorkspace: (path) => store.setWorkspace(session.id, path, reason: 'composer'),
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
      errorCard: apiError == null
          ? null
          : ChatErrorCard(
              payload: apiError,
              sessionId: session.id,
              onRetry: () =>
                  store.retryTurn(session.id, (apiError['turn_id'] as String?)),
              onContinue: () => store.continueRequest(session.id),
            ),
      readAdvice: store.readAdviceFor(session.id),
      loadError: loadError,
      onRetryLoad: () => _loadMessages(session.id),
      onDismissReadAdvice: () => store.dismissReadAdvice(session.id),
    );
  }

  String _payloadText(Map<String, dynamic>? payload, String key) {
    if (payload == null) return '';
    final value = payload[key];
    return value is String ? value : '';
  }

  String _testSummary(Map<String, dynamic> e) {
    final summary = _firstPayloadText(e['payload'], ['summary', 'message']);
    return summary.isEmpty ? (e['tool_name'] as String? ?? '测试结果') : summary;
  }

  String _firstPayloadText(Map<String, dynamic>? payload, List<String> keys) {
    for (final key in keys) {
      final value = _payloadText(payload, key);
      if (value.isNotEmpty) return value;
    }
    return '';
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
