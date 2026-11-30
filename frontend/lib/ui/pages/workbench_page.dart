import 'package:flutter/material.dart';

import '../../core/api_client.dart';
import '../../core/app_store.dart';
import '../../core/models.dart';
import '../theme.dart';
import '../widgets.dart';

/// Workbench: session header, message stream and composer.
///
/// S2 renders history and sends plain requests; S3 adds streamed deltas, tool
/// cards, the error card and the composer's memory/permission menus.
class WorkbenchPage extends StatefulWidget {
  const WorkbenchPage({super.key, required this.store});

  final AppStore store;

  @override
  State<WorkbenchPage> createState() => _WorkbenchPageState();
}

class _WorkbenchPageState extends State<WorkbenchPage> {
  final _composer = TextEditingController();
  final _scroll = ScrollController();
  List<MessageModel> _messages = const [];
  String? _loadedSessionId;
  bool _sending = false;
  String? _error;

  AppStore get store => widget.store;

  @override
  void initState() {
    super.initState();
    store.addListener(_onStoreChanged);
  }

  @override
  void dispose() {
    store.removeListener(_onStoreChanged);
    _composer.dispose();
    _scroll.dispose();
    super.dispose();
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
    }
    final last = store.recentEvents.isEmpty ? null : store.recentEvents.last;
    if (last != null && last['kind'] == 'turn_finished' && last['session_id'] == id) {
      _loadMessages(id!);
    }
    setState(() {});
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
      _scrollToBottom();
    } catch (error) {
      if (!mounted) return;
      setState(() => _error = error is ApiException ? error.message : '$error');
    }
  }

  void _scrollToBottom() {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!_scroll.hasClients) return;
      _scroll.animateTo(
        _scroll.position.maxScrollExtent,
        duration: const Duration(milliseconds: 180),
        curve: Curves.easeOut,
      );
    });
  }

  Future<void> _send() async {
    final api = store.api;
    final id = store.selectedId;
    final text = _composer.text.trim();
    if (api == null || id == null || text.isEmpty || _sending) return;
    setState(() => _sending = true);
    try {
      await api.sendMessage(id, text);
      _composer.clear();
      await _loadMessages(id);
    } catch (error) {
      if (mounted) {
        setState(() => _error = error is ApiException ? '${error.message}（trace ${error.traceId}）' : '$error');
      }
    } finally {
      if (mounted) setState(() => _sending = false);
    }
  }

  Future<void> _stop() async {
    final api = store.api;
    final id = store.selectedId;
    if (api == null || id == null) return;
    try {
      await api.stopSession(id);
      await _loadMessages(id);
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    }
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
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Container(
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
              Pill(label: memoryAuthorized ? '记忆可读' : '记忆未授权', tone: memoryAuthorized ? Tone.live : Tone.idle),
            ],
          ),
        ),
        if (_error != null)
          Padding(
            padding: const EdgeInsets.fromLTRB(20, 8, 20, 0),
            child: Text(_error!, style: TextStyle(fontSize: 11, color: colors.danger)),
          ),
        Expanded(
          child: _messages.isEmpty
              ? const EmptyState(
                  icon: Icons.chat_bubble_outline,
                  title: '还没有消息',
                  detail: '在下方输入内容，消息会通过 REST 发到 Python Runtime',
                )
              : ListView.builder(
                  controller: _scroll,
                  padding: const EdgeInsets.fromLTRB(20, 14, 20, 14),
                  itemCount: _messages.length,
                  itemBuilder: (context, index) => _Bubble(message: _messages[index]),
                ),
        ),
        Container(
          padding: const EdgeInsets.fromLTRB(20, 6, 20, 12),
          child: Column(
            children: [
              Container(
                decoration: BoxDecoration(
                  color: colors.surface,
                  borderRadius: BorderRadius.circular(10),
                  border: Border.all(color: colors.lineSoft),
                ),
                padding: const EdgeInsets.fromLTRB(12, 6, 8, 6),
                child: Row(
                  crossAxisAlignment: CrossAxisAlignment.end,
                  children: [
                    Expanded(
                      child: TextField(
                        controller: _composer,
                        minLines: 1,
                        maxLines: 6,
                        style: TextStyle(fontSize: 12.5, color: colors.text),
                        decoration: InputDecoration(
                          hintText: session.workspacePath == null
                              ? '输入消息（本地工具需先绑定工作目录）'
                              : '输入消息 · Enter 发送，Shift+Enter 换行',
                          border: InputBorder.none,
                          filled: false,
                          isDense: true,
                          contentPadding: const EdgeInsets.symmetric(vertical: 8),
                        ),
                        onSubmitted: (_) => _send(),
                      ),
                    ),
                    const SizedBox(width: 8),
                    if (session.isRunning)
                      OutlinedButton(
                        onPressed: _stop,
                        style: OutlinedButton.styleFrom(
                          minimumSize: const Size(0, 32),
                          padding: const EdgeInsets.symmetric(horizontal: 10),
                        ),
                        child: const Text('停止', style: TextStyle(fontSize: 11)),
                      )
                    else
                      FilledButton(
                        onPressed: _sending ? null : _send,
                        style: FilledButton.styleFrom(
                          minimumSize: const Size(0, 32),
                          padding: const EdgeInsets.symmetric(horizontal: 14),
                        ),
                        child: Text(_sending ? '发送中…' : '发送', style: const TextStyle(fontSize: 11)),
                      ),
                  ],
                ),
              ),
              const SizedBox(height: 5),
              Text(
                'Enter 发送 · Shift+Enter 换行 · 本地工具在绑定工作目录内执行',
                style: TextStyle(fontSize: 9, color: colors.text3),
              ),
            ],
          ),
        ),
      ],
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
            SelectableText(
              message.content,
              style: TextStyle(fontSize: 12.5, height: 1.5, color: colors.text),
            ),
          ],
        ),
      ),
    );
  }
}