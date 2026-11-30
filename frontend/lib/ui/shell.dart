import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';

import '../core/app_paths.dart';
import '../core/app_store.dart';
import '../core/backend_supervisor.dart';
import '../core/models.dart';
import 'dialogs/accounts_dialog.dart';
import 'dialogs/agent_dialog.dart';
import 'dialogs/collaboration_dialog.dart';
import 'dialogs/model_dialog.dart';
import 'dialogs/new_session_dialog.dart';
import 'dialogs/session_dialogs.dart';
import 'dialogs/subscription_dialog.dart';
import 'pages/memory_page.dart';
import 'pages/settings_page.dart';
import 'pages/supervision_page.dart';
import 'pages/tasks_page.dart';
import 'pages/topology_page.dart';
import 'pages/workbench_page.dart';
import 'theme.dart';
import 'widgets.dart';

const _pageTitles = ['工作台', '拓扑', '任务', '监督', '记忆中心', '设置'];

class Shell extends StatefulWidget {
  const Shell({
    super.key,
    required this.store,
    required this.onToggleTheme,
    required this.isDark,
    this.initialDialog,
  });

  final AppStore store;
  final VoidCallback onToggleTheme;
  final bool isDark;

  /// Test hook used by `scripts/acceptance_ui_s5.ps1`.
  final String? initialDialog;

  @override
  State<Shell> createState() => _ShellState();
}

class _ShellState extends State<Shell> {
  final _searchController = TextEditingController();
  bool _markedReady = false;

  bool _sessionMarkerWritten = false;
  bool _dialogOpened = false;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) => _markReady());
    widget.store.addListener(_onStoreChangedForMarker);
    if (widget.initialDialog != null) widget.store.addListener(_openInitialDialog);
  }

  void _onStoreChangedForMarker() {
    if (!_sessionMarkerWritten && widget.store.sessions.isNotEmpty) {
      _sessionMarkerWritten = true;
      _markReady();
    }
  }

  void _markReady() {
    _markedReady = true;
    try {
      final file = File('${AppPaths.runtimeDir}/ui_ready.json');
      file.parent.createSync(recursive: true);
      final tree = WidgetsBinding.instance.rootElement?.toStringDeep() ?? '';
      final view = WidgetsBinding.instance.platformDispatcher.views.first;
      final renderObject = WidgetsBinding.instance.renderViewElement?.renderObject;
      file.writeAsStringSync(jsonEncode({
        'ready': true,
        'at': DateTime.now().toUtc().toIso8601String(),
        'pid': pid,
        'sessions': widget.store.sessions.length,
'sessions_loaded': widget.store.sessions.isNotEmpty,
        'selected': widget.store.selectedId,
        'page': widget.store.page,
        'view_physical': '${view.physicalSize.width}x${view.physicalSize.height}',
        'dpr': view.devicePixelRatio,
        'render_size': renderObject == null ? null : '${renderObject.paintBounds.width}x${renderObject.paintBounds.height}',
        'tree_chars': tree.length,
        'tree_has_scaffold': tree.contains('Scaffold'),
        'tree_has_shell': tree.contains('_ShellState') || tree.contains('Shell'),
        'tree_head': tree.length > 400 ? tree.substring(0, 400) : tree,
      }));
    } catch (_) {
      // Marker is diagnostic only.
    }
  }

  @override
  void dispose() {
    widget.store.removeListener(_onStoreChangedForMarker);
    widget.store.removeListener(_openInitialDialog);
    _searchController.dispose();
    super.dispose();
  }

  void _openInitialDialog() {
    if (_dialogOpened) return;
    if (widget.store.api == null || widget.store.sessions.isEmpty) return;
    _dialogOpened = true;
    WidgetsBinding.instance.addPostFrameCallback((_) => _presentInitialDialog(widget.initialDialog!));
  }

  Future<void> _presentInitialDialog(String name) async {
    if (!mounted) return;
    final store = widget.store;
    final firstId = store.selectedId ?? (store.sessions.isEmpty ? null : store.sessions.first.id);
    switch (name) {
      case 'model':
        await showDialog<void>(context: context, builder: (context) => ModelManagerDialog(store: store));
      case 'agent':
        await showDialog<void>(context: context, builder: (context) => AgentManagerDialog(store: store));
      case 'new_session':
        await showDialog<void>(context: context, builder: (context) => NewSessionDialog(store: store));
      case 'collaboration':
        await showDialog<void>(context: context, builder: (context) => CollaborationBuilderDialog(store: store));
      case 'subscription':
        if (firstId == null) return;
        await showDialog<void>(
          context: context,
          builder: (context) => SubscriptionDialog(store: store, sessionId: firstId),
        );
      case 'accounts':
        await showDialog<void>(context: context, builder: (context) => AccountsDialog(store: store));
      case 'memory_archive':
        await showDialog<void>(context: context, builder: (context) => MemoryArchiveDialog(store: store));
      case 'session_delete':
        {
          final session = store.selectedSession;
          await showDialog<String>(
            context: context,
            builder: (context) => SessionDeleteDialog(sessionName: session?.name ?? 'S5 session'),
          );
        }
    }
  }

  @override
  Widget build(BuildContext context) {
    final store = widget.store;
    final colors = Palette.of(context);
    return AnimatedBuilder(
      animation: store,
      builder: (context, _) {
        return Scaffold(
          backgroundColor: colors.canvas,
          body: Row(
            children: [
              _Rail(store: store),
              _Sidebar(store: store, searchController: _searchController),
              Expanded(
                child: Column(
                  children: [
                    _TopBar(
                      store: store,
                      onToggleTheme: widget.onToggleTheme,
                      isDark: widget.isDark,
                    ),
                    if (store.backendStatus == BackendStatus.degraded ||
                        store.backendStatus == BackendStatus.failed)
                      StatusBanner(
                        title: store.backendStatus == BackendStatus.failed ? '后端未运行' : '后端连接异常',
                        detail: store.backendDetail,
                        onRetry: () => store.restartBackend(),
                      ),
                    if (store.lastError != null && store.backendStatus == BackendStatus.ready)
                      Padding(
                        padding: const EdgeInsets.fromLTRB(16, 8, 16, 0),
                        child: Text(
                          store.lastError!,
                          style: TextStyle(fontSize: 11, color: colors.danger),
                        ),
                      ),
                    Expanded(
                      child: IndexedStack(
                        index: store.page,
                        children: [
                          WorkbenchPage(store: store),
                          TopologyPage(store: store),
                          TasksPage(store: store),
                          SupervisionPage(store: store),
                          MemoryPage(store: store),
                          SettingsPage(store: store, isDark: widget.isDark, onToggleTheme: widget.onToggleTheme),
                        ],
                      ),
                    ),
                  ],
                ),
              ),
            ],
          ),
        );
      },
    );
  }
}

class _Rail extends StatelessWidget {
  const _Rail({required this.store});

  final AppStore store;

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    return Container(
      width: 64,
      decoration: BoxDecoration(
        color: colors.surface,
        border: Border(right: BorderSide(color: colors.lineSoft)),
      ),
      child: Column(
        children: [
          const SizedBox(height: 14),
          Container(
            width: 32,
            height: 32,
            decoration: BoxDecoration(color: colors.lime, borderRadius: BorderRadius.circular(9)),
            alignment: Alignment.center,
            child: Text(
              'A',
              style: TextStyle(fontSize: 16, fontWeight: FontWeight.w800, color: const Color(0xFF101828)),
            ),
          ),
          const SizedBox(height: 10),
          ...List.generate(5, (index) {
            final icons = [
              Icons.grid_view_rounded,
              Icons.account_tree_outlined,
              Icons.checklist_rtl_rounded,
              Icons.shield_outlined,
              Icons.psychology_outlined,
            ];
            return Padding(
              padding: const EdgeInsets.symmetric(vertical: 3),
              child: RailButton(
                icon: icons[index],
                tooltip: _pageTitles[index],
                selected: store.page == index,
                onTap: () => store.setPage(index),
              ),
            );
          }),
          const Spacer(),
          RailButton(
            icon: Icons.settings_outlined,
            tooltip: '设置',
            selected: store.page == 5,
            onTap: () => store.setPage(5),
          ),
          const SizedBox(height: 10),
          Container(
            width: 30,
            height: 30,
            decoration: BoxDecoration(color: colors.surface3, shape: BoxShape.circle),
            alignment: Alignment.center,
            child: Text('AW', style: TextStyle(fontSize: 9, fontWeight: FontWeight.w700, color: colors.text2)),
          ),
          const SizedBox(height: 12),
        ],
      ),
    );
  }
}

class _Sidebar extends StatelessWidget {
  const _Sidebar({required this.store, required this.searchController});

  final AppStore store;
  final TextEditingController searchController;

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    final sessions = store.visibleSessions;
    return Container(
      width: 292,
      decoration: BoxDecoration(
        color: colors.surface,
        border: Border(right: BorderSide(color: colors.lineSoft)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(14, 16, 14, 8),
            child: Row(
              children: [
                Text('会话', style: TextStyle(fontSize: 14, fontWeight: FontWeight.w700, color: colors.text)),
                const SizedBox(width: 6),
                Container(
                  padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 1),
                  decoration: BoxDecoration(color: colors.surface2, borderRadius: BorderRadius.circular(8)),
                  child: Text('${store.sessions.length}', style: TextStyle(fontSize: 9, color: colors.text3)),
                ),
                const Spacer(),
                TextButton(
                  onPressed: () => showDialog<void>(
                    context: context,
                    builder: (context) => AgentManagerDialog(store: store),
                  ),
                  style: TextButton.styleFrom(
                    padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
                    minimumSize: Size.zero,
                    tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                  ),
                  child: Text('配置库', style: TextStyle(fontSize: 9.5, color: colors.text2)),
                ),
              ],
            ),
          ),
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 12),
            child: TextField(
              controller: searchController,
              onChanged: store.setSearch,
              style: TextStyle(fontSize: 12, color: colors.text),
              decoration: InputDecoration(
                hintText: '搜索会话',
                prefixIcon: Icon(Icons.search, size: 15, color: colors.text3),
                isDense: true,
                prefixIconConstraints: const BoxConstraints(minWidth: 30),
              ),
            ),
          ),
          const SizedBox(height: 8),
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 12),
            child: Row(
              children: [
                _FilterChip(label: '全部', value: 'all', store: store),
                const SizedBox(width: 4),
                _FilterChip(label: '运行中', value: 'running', store: store),
                const SizedBox(width: 4),
                _FilterChip(label: '需关注', value: 'attention', store: store),
              ],
            ),
          ),
          const SizedBox(height: 6),
          Expanded(
            child: store.loadingSessions && store.sessions.isEmpty
                ? const Center(child: CircularProgressIndicator(strokeWidth: 2))
                : sessions.isEmpty
                    ? const EmptyState(icon: Icons.forum_outlined, title: '暂无会话', detail: '后端就绪后，这里会列出全部会话')
                    : ListView.builder(
                        padding: const EdgeInsets.symmetric(horizontal: 8),
                        itemCount: sessions.length,
                        itemBuilder: (context, index) {
                          final session = sessions[index];
                          return _SessionTile(
                            session: session,
                            selected: session.id == store.selectedId,
                            onTap: () => store.selectSession(session.id),
                            onContextMenu: (position) => _showSessionMenu(context, session, position),
                          );
                        },
                      ),
          ),
          Padding(
            padding: const EdgeInsets.fromLTRB(14, 6, 14, 10),
            child: Text(
              '本地 Runtime · Flutter 外壳',
              style: TextStyle(fontSize: 9, color: colors.text3),
            ),
          ),
        ],
      ),
    );
  }

  Future<void> _showSessionMenu(BuildContext context, SessionModel session, Offset position) async {
    final overlay = Overlay.of(context).context.findRenderObject() as RenderBox?;
    final rect = RelativeRect.fromRect(
      Rect.fromLTWH(position.dx, position.dy, 0, 0),
      Offset.zero & (overlay?.size ?? const Size(1, 1)),
    );
    final action = await showMenu<String>(
      context: context,
      position: rect,
      items: const [
        PopupMenuItem(value: 'open', child: Text('打开工作台', style: TextStyle(fontSize: 11.5))),
        PopupMenuItem(value: 'subscribe', child: Text('订阅 / 监听…', style: TextStyle(fontSize: 11.5))),
        PopupMenuItem(value: 'supervise', child: Text('监督此会话', style: TextStyle(fontSize: 11.5))),
        PopupMenuItem(value: 'review', child: Text('人工核验', style: TextStyle(fontSize: 11.5))),
        PopupMenuItem(value: 'archive-memory', child: Text('记忆归档…', style: TextStyle(fontSize: 11.5))),
        PopupMenuItem(value: 'archive', child: Text('归档会话', style: TextStyle(fontSize: 11.5))),
        PopupMenuItem(value: 'delete', child: Text('删除会话…', style: TextStyle(fontSize: 11.5))),
        PopupMenuItem(value: 'refresh', child: Text('刷新', style: TextStyle(fontSize: 11.5))),
      ],
    );
    if (!context.mounted || action == null) return;
    final api = store.api;
    switch (action) {
      case 'open':
        store.setPage(0);
        await store.selectSession(session.id);
      case 'subscribe':
        await showDialog<void>(
          context: context,
          builder: (context) => SubscriptionDialog(store: store, sessionId: session.id),
        );
      case 'supervise':
        store.setPage(3);
        await store.selectSession(session.id);
      case 'review':
        store.setPage(2);
      case 'archive-memory':
        await showDialog<void>(
          context: context,
          builder: (context) => MemoryArchiveDialog(store: store),
        );
      case 'archive':
        if (api == null) return;
        try {
          await api.post('/sessions/${session.id}/archive');
          await store.selectSession(null);
          await store.refreshSessions();
        } catch (error) {
          if (context.mounted) {
            ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('归档失败：$error')));
          }
        }
      case 'delete':
        if (api == null) return;
        final mode = await showDialog<String>(
          context: context,
          builder: (context) => SessionDeleteDialog(sessionName: session.name),
        );
        if (mode == null) return;
        try {
          await api.delete('/sessions/${session.id}', query: {'memory_mode': mode});
          await store.selectSession(null);
          await store.refreshSessions();
        } catch (error) {
          if (context.mounted) {
            ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('删除未完成：$error')));
          }
        }
      case 'refresh':
        await store.refreshSessions();
    }
  }

  void _notYet(BuildContext context, String feature) {
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(content: Text('$feature 将在后续阶段接入'), duration: const Duration(seconds: 2)),
    );
  }
}

class _FilterChip extends StatelessWidget {
  const _FilterChip({required this.label, required this.value, required this.store});

  final String label;
  final String value;
  final AppStore store;

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    final selected = store.filter == value;
    return GestureDetector(
      onTap: () => store.setFilter(value),
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
        decoration: BoxDecoration(
          color: selected ? colors.surface3 : Colors.transparent,
          borderRadius: BorderRadius.circular(5),
        ),
        child: Text(
          label,
          style: TextStyle(
            fontSize: 10,
            color: selected ? colors.text : colors.text3,
            fontWeight: selected ? FontWeight.w600 : FontWeight.w400,
          ),
        ),
      ),
    );
  }
}

class _SessionTile extends StatelessWidget {
  const _SessionTile({
    required this.session,
    required this.selected,
    required this.onTap,
    this.onContextMenu,
  });

  final SessionModel session;
  final bool selected;
  final VoidCallback onTap;
  final void Function(Offset position)? onContextMenu;

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    return GestureDetector(
      onTap: onTap,
      onSecondaryTapDown: onContextMenu == null ? null : (details) => onContextMenu!(details.globalPosition),
      child: Container(
        margin: const EdgeInsets.only(bottom: 3),
        padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 9),
        decoration: BoxDecoration(
          color: selected ? colors.surface2 : Colors.transparent,
          borderRadius: BorderRadius.circular(8),
          border: Border.all(color: selected ? colors.line : Colors.transparent),
        ),
        child: Row(
          children: [
            Dot(tone: statusTone(session.status), size: 7),
            const SizedBox(width: 8),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    session.name,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(fontSize: 12, fontWeight: FontWeight.w600, color: colors.text),
                  ),
                  const SizedBox(height: 2),
                  Text(
                    '${session.modelDisplayName.isEmpty ? session.adapterType : session.modelDisplayName}'
                    '${session.updatedAt == null ? '' : ' · ${relativeTime(session.updatedAt)}'}',
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(fontSize: 9.5, color: colors.text3),
                  ),
                ],
              ),
            ),
            const SizedBox(width: 6),
            Pill(label: routeLabel(session.adapterType), tone: Tone.idle),
          ],
        ),
      ),
    );
  }
}

class _TopBar extends StatelessWidget {
  const _TopBar({required this.store, required this.onToggleTheme, required this.isDark});

  final AppStore store;
  final VoidCallback onToggleTheme;
  final bool isDark;

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    final session = store.selectedSession;
    return Container(
      height: 56,
      padding: const EdgeInsets.symmetric(horizontal: 16),
      decoration: BoxDecoration(
        color: colors.surface,
        border: Border(bottom: BorderSide(color: colors.lineSoft)),
      ),
      child: Row(
        children: [
          Text(
            _pageTitles[store.page],
            style: TextStyle(fontSize: 13, fontWeight: FontWeight.w700, color: colors.text),
          ),
          if (session != null && store.page == 0) ...[
            const SizedBox(width: 6),
            Icon(Icons.chevron_right, size: 14, color: colors.text3),
            const SizedBox(width: 6),
            Flexible(
              child: Text(
                session.name,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(fontSize: 11, color: colors.text3),
              ),
            ),
          ],
          const Spacer(),
          Pill(label: '${store.runningCount} 运行中', tone: store.runningCount > 0 ? Tone.live : Tone.idle),
          const SizedBox(width: 8),
          Pill(
            label: switch (store.backendStatus) {
              BackendStatus.ready => '本地 · 已连接',
              BackendStatus.starting => '后端启动中',
              BackendStatus.degraded => '后端异常',
              BackendStatus.failed => '后端未运行',
              BackendStatus.stopping => '后端关闭中',
              BackendStatus.stopped => '后端已停止',
            },
            tone: store.backendStatus == BackendStatus.ready
                ? Tone.live
                : (store.backendStatus == BackendStatus.failed ? Tone.error : Tone.warn),
          ),
          const SizedBox(width: 8),
          Pill(
            label: switch (store.socketState) {
              SocketState.connected => 'WS 已连接',
              SocketState.connecting => 'WS 连接中',
              SocketState.disconnected => 'WS 断开',
            },
            tone: switch (store.socketState) {
              SocketState.connected => Tone.brand,
              SocketState.connecting => Tone.warn,
              SocketState.disconnected => Tone.idle,
            },
          ),
          const SizedBox(width: 10),
          IconButton(
            tooltip: isDark ? '切换浅色' : '切换深色',
            onPressed: onToggleTheme,
            icon: Icon(isDark ? Icons.light_mode_outlined : Icons.dark_mode_outlined, size: 18),
          ),
          const SizedBox(width: 4),
          FilledButton.icon(
            onPressed: () async {
              final id = await showDialog<String>(
                context: context,
                builder: (context) => NewSessionDialog(store: store),
              );
              if (id == null) return;
              await store.refreshSessions();
              await store.selectSession(id);
              store.setPage(0);
            },
            icon: const Icon(Icons.add, size: 15),
            label: const Text('新建会话', style: TextStyle(fontSize: 11.5)),
            style: FilledButton.styleFrom(
              padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 0),
              minimumSize: const Size(0, 34),
            ),
          ),
        ],
      ),
    );
  }
}