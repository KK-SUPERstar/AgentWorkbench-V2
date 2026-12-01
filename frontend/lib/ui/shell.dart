import 'dart:convert';
import 'dart:io';

import 'package:material_ui/material_ui.dart';

import '../core/app_paths.dart';
import '../core/app_store.dart';
import '../core/backend_supervisor.dart';
import '../core/models.dart';
import 'boot_splash.dart';
import 'dialogs/accounts_dialog.dart';
import 'package:flutter/services.dart';

import 'dialogs/agent_dialog.dart';
import 'dialogs/collaboration_dialog.dart';
import 'dialogs/command_palette.dart';
import 'dialogs/memory_file_dialog.dart';
import 'dialogs/model_dialog.dart';
import 'dialogs/new_session_dialog.dart';
import 'dialogs/session_dialogs.dart';
import 'dialogs/subscription_dialog.dart';
import 'pages/groups_page.dart';
import 'pages/memory_page.dart';
import 'pages/settings_page.dart';
import 'pages/supervision_page.dart';
import 'pages/tasks_page.dart';
import 'pages/topology_page.dart';
import 'pages/workbench_page.dart';
import 'theme.dart';
import 'workbench/inspector.dart';
import 'widgets.dart';
import '../windows/session_window.dart';

const _pageTitles = ['工作台', '拓扑', '任务', '监督', '记忆中心', '群组', '设置'];

class Shell extends StatefulWidget {
  const Shell({
    super.key,
    required this.store,
    required this.onToggleTheme,
    required this.isDark,
    this.initialDialog,
    this.probe,
  });

  final AppStore store;
  final VoidCallback onToggleTheme;
  final bool isDark;

  /// Test hook used by `scripts/acceptance_ui_s5.ps1`.
  final String? initialDialog;

  /// Test hook used by `scripts/acceptance_ui_s7a.py` (`--probe=palette|inspector|lang|theme|sidebar`).
  final String? probe;

  @override
  State<Shell> createState() => _ShellState();
}

class _ShellState extends State<Shell> {
  final _searchController = TextEditingController();

  bool _sessionMarkerWritten = false;
  bool _dialogOpened = false;
  bool _probeDone = false;
  bool _paletteOpen = false;
  int _openedWindows = 0;
  int _probeSessionCount = -1;
  String? _probeSelectedId;
  String? _probeFontPersisted;
  String? _windowError;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) => _markReady());
    widget.store.addListener(_onStoreChangedForMarker);
    if (widget.initialDialog != null) widget.store.addListener(_openInitialDialog);
    if (widget.probe != null) widget.store.addListener(_maybeRunProbe);
  }

  void _onStoreChangedForMarker() {
    if (!_sessionMarkerWritten && widget.store.sessions.isNotEmpty) {
      _sessionMarkerWritten = true;
      _markReady();
    }
  }

  void _markReady() {
    try {
      final file = File('${AppPaths.runtimeDir}/ui_ready.json');
      file.parent.createSync(recursive: true);
      // 注意：Element.toStringDeep() 依赖 debug 描述，Release 构建下必为空串。
      // 该组字段只在 debug/profile 探针里有意义，Release 的"已渲染"证据是
      // render_size / pageN.json(width,height,bytes) 与截图，不是 tree_*。
      final tree = WidgetsBinding.instance.rootElement?.toStringDeep() ?? '';
      final view = WidgetsBinding.instance.platformDispatcher.views.first;
      final renderObject = WidgetsBinding.instance.rootElement?.renderObject;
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
    if (widget.probe != null) widget.store.removeListener(_maybeRunProbe);
    _searchController.dispose();
    super.dispose();
  }

  /// Acceptance hook: run one real interaction (`--probe=...`) once the store
  /// is ready, then persist the observed UI state for the verifier.
  Future<void> _maybeRunProbe() async {
    if (_probeDone || widget.probe == null) return;
    final store = widget.store;
    if (store.api == null) return;
    _probeDone = true;
    final probe = widget.probe!;
    switch (probe) {
      case 'palette':
        WidgetsBinding.instance.addPostFrameCallback((_) => _showPalette());
      case 'inspector':
        store.toggleInspector(true);
      case 'lang':
        await store.setLanguage('en');
      case 'theme':
        await store.setThemeMode('light');
      case 'sidebar':
        store.setSidebarWidth(340);
        await store.saveLayout();
      case 'font':
        // 真实改一次字号：内存 + 后端各留一份证据，验证 PUT /settings/font_scale 真的发生。
        await store.setFontScale(1.25);
        try {
          final persisted = await store.api?.setting('font_scale');
          _probeFontPersisted = (persisted?['value'] ?? '').toString();
        } catch (error) {
          _probeFontPersisted = 'error: $error';
        }
      case 'window':
        // The probe can fire on the very first notification (before the session
        // list arrives), so wait for a real session instead of racing it.
        final deadline = DateTime.now().add(const Duration(seconds: 30));
        while (store.sessions.isEmpty && DateTime.now().isBefore(deadline)) {
          await Future<void>.delayed(const Duration(milliseconds: 300));
        }
        final id = store.selectedId ?? (store.sessions.isEmpty ? null : store.sessions.first.id);
        _probeSessionCount = store.sessions.length;
        _probeSelectedId = id;
        if (id != null) {
          final session = store.sessions.firstWhere((s) => s.id == id, orElse: () => store.sessions.first);
          try {
            _openedWindows = await windowChannel.invokeMethod<int>('openSession', {
              'session_id': session.id,
              'title': session.name,
              'port': store.supervisor.port,
              'token': store.supervisor.token,
            }) ??
                0;
          } catch (error) {
            _windowError = '$error';
          }
          await Future<void>.delayed(const Duration(seconds: 6));
        } else {
          _windowError = 'no session selected';
        }
    }
    await Future<void>.delayed(const Duration(milliseconds: 900));
    _writeProbe(probe);
  }

  void _writeProbe(String probe) {
    final store = widget.store;
    try {
      final file = File('${AppPaths.runtimeDir}/ui_probe.json');
      file.parent.createSync(recursive: true);
      file.writeAsStringSync(jsonEncode({
        'probe': probe,
        'at': DateTime.now().toUtc().toIso8601String(),
        'pid': pid,
        'palette_open': _paletteOpen,
        'inspector_visible': store.inspectorVisible,
        'inspector_width': store.inspectorWidth,
        'sidebar_width': store.sidebarWidth,
        'language_mode': store.languageMode,
        'is_zh': store.isZh,
        'theme_mode': store.themeMode,
        'session_windows': _openedWindows,
        'session_count': _probeSessionCount,
        'selected_id': _probeSelectedId,
        'window_error': _windowError,
        'font_scale': store.fontScale,
        'mono_font_scale': store.monoFontScale,
        'font_scale_persisted': _probeFontPersisted,
      }));
    } catch (_) {
      // Probe output is diagnostic only.
    }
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

  Future<void> _showPalette() async {
    _paletteOpen = true;
    await showDialog<void>(
      context: context,
      builder: (context) => CommandPalette(store: widget.store, onAction: _runPaletteAction),
    );
    _paletteOpen = false;
  }

  Future<void> _runPaletteAction(String action, String? sessionId) async {
    final store = widget.store;
    if (action.startsWith('page:')) {
      store.setPage(int.tryParse(action.substring(5)) ?? 0);
      return;
    }
    if (action.startsWith('session:') && sessionId != null) {
      store.setPage(0);
      await store.selectSession(sessionId);
      return;
    }
    switch (action) {
      case 'new_session':
        await _openNewSession();
      case 'models':
        await showDialog<void>(context: context, builder: (context) => ModelManagerDialog(store: store));
      case 'agents':
        await showDialog<void>(context: context, builder: (context) => AgentManagerDialog(store: store));
      case 'accounts':
        await showDialog<void>(context: context, builder: (context) => AccountsDialog(store: store));
      case 'toggle_inspector':
        store.toggleInspector();
    }
  }

  Future<void> _openNewSession() async {
    final store = widget.store;
    final id = await showDialog<String>(context: context, builder: (context) => NewSessionDialog(store: store));
    if (id == null) return;
    await store.refreshSessions();
    await store.selectSession(id);
    store.setPage(0);
  }

  @override
  Widget build(BuildContext context) {
    // 结构键自监听：流式 delta 只重建页面内部（页面自监听），
    // 壳层 chrome 与页序只在结构变化时重建——消除 AXTree 语义树 churn。
    return _ShellBody(
      store: widget.store,
      searchController: _searchController,
      onToggleTheme: widget.onToggleTheme,
      isDark: widget.isDark,
      onOpenPalette: _showPalette,
      onNewSession: _openNewSession,
      probe: widget.probe,
    );
  }
}

/// 壳层主体：结构键自监听（页序 / 后端状态 / 错误 / 就绪）。
class _ShellBody extends StatefulWidget {
  const _ShellBody({
    required this.store,
    required this.searchController,
    required this.onToggleTheme,
    required this.isDark,
    required this.onOpenPalette,
    required this.onNewSession,
    this.probe,
  });

  final AppStore store;
  final TextEditingController searchController;
  final VoidCallback onToggleTheme;
  final bool isDark;
  final VoidCallback onOpenPalette;
  final VoidCallback onNewSession;
  final String? probe;

  @override
  State<_ShellBody> createState() => _ShellBodyState();
}

class _ShellBodyState extends State<_ShellBody> {
  String? _signature;

  @override
  void initState() {
    super.initState();
    widget.store.addListener(_onStoreChanged);
  }

  @override
  void dispose() {
    widget.store.removeListener(_onStoreChanged);
    super.dispose();
  }

  void _onStoreChanged() {
    if (!mounted) return;
    final s = widget.store;
    final sig = <String>[
      'page:${s.page}',
      'backend:${s.backendStatus.name}',
      'error:${s.lastError ?? ""}',
      'ready:${s.api != null}',
    ].join('|');
    if (sig != _signature) {
      _signature = sig;
      setState(() {});
    }
  }

  @override
  Widget build(BuildContext context) {
    final store = widget.store;
    final colors = Palette.of(context);
    return CallbackShortcuts(
      bindings: <ShortcutActivator, VoidCallback>{
        const SingleActivator(LogicalKeyboardKey.keyK, control: true): widget.onOpenPalette,
        const SingleActivator(LogicalKeyboardKey.keyI, control: true, shift: true): () => store.toggleInspector(),
        const SingleActivator(LogicalKeyboardKey.digit1, control: true): () => store.setPage(0),
        const SingleActivator(LogicalKeyboardKey.digit2, control: true): () => store.setPage(1),
        const SingleActivator(LogicalKeyboardKey.digit3, control: true): () => store.setPage(2),
        const SingleActivator(LogicalKeyboardKey.digit4, control: true): () => store.setPage(3),
        const SingleActivator(LogicalKeyboardKey.digit5, control: true): () => store.setPage(4),
        const SingleActivator(LogicalKeyboardKey.digit6, control: true): () => store.setPage(5),
        const SingleActivator(LogicalKeyboardKey.digit7, control: true): () => store.setPage(6),
      },
      child: Focus(
        autofocus: true,
        child: Scaffold(
          backgroundColor: colors.canvas,
          body: Stack(
            children: [
              _ShellChrome(
                store: store,
                searchController: widget.searchController,
                child: Column(
                  children: [
                    _TopBar(
                      store: store,
                      onToggleTheme: widget.onToggleTheme,
                      isDark: widget.isDark,
                      onOpenPalette: widget.onOpenPalette,
                      onNewSession: widget.onNewSession,
                    ),
                    if (store.backendStatus == BackendStatus.degraded ||
                        store.backendStatus == BackendStatus.failed)
                      StatusBanner(
                        title: store.backendStatus == BackendStatus.failed
                            ? store.t('后端未运行', 'Backend not running')
                            : store.t('后端连接异常', 'Backend connection degraded'),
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
                      // 对照实验：IndexedStack → 惰性页面切换
                      // IndexedStack 保持全部 7 页同时在 AXTree 中，页面切换/
                      // 消息更新时全量重建语义节点 → flutter_windows.dll 访问冲突。
                      // 改为只构建当前页：AXTree 只含当前页节点，消除跨页 churn。
                      child: _LazyPage(
                        index: store.page,
                        store: store,
                        isDark: widget.isDark,
                        onToggleTheme: widget.onToggleTheme,
                        probe: widget.probe,
                      ),
                    ),
                  ],
                ),
              ),
              if (store.api == null)
                Positioned.fill(child: BootSplash(store: store)),
            ],
          ),
        ),
      ),
    );
  }
}

/// 壳层 chrome（rail / sidebar / topbar）：自监听 store，但只在**结构键**
/// 变化时重建——流式 delta（assistant_delta / 工具事件）只通知内容变化，
/// 不重建 rail/sidebar/topbar 的语义节点，大幅降低 AXTree 语义树 churn。
class _ShellChrome extends StatefulWidget {
  const _ShellChrome({
    required this.store,
    required this.searchController,
    required this.child,
  });

  final AppStore store;
  final TextEditingController searchController;
  final Widget child;

  @override
  State<_ShellChrome> createState() => _ShellChromeState();
}

class _ShellChromeState extends State<_ShellChrome> {
  String? _signature;

  @override
  void initState() {
    super.initState();
    widget.store.addListener(_onStoreChanged);
  }

  @override
  void dispose() {
    widget.store.removeListener(_onStoreChanged);
    super.dispose();
  }

  void _onStoreChanged() {
    if (!mounted) return;
    final s = widget.store;
    // 结构键：会话列表 / 选中 / 页序 / 计数 / 后端状态 / 错误 / 布局
    final sig = <String>[
      'sessions:${s.sessions.length}',
      'selected:${s.selectedId ?? ""}',
      'page:${s.page}',
      'running:${s.runningCount}',
      'attention:${s.attentionCount}',
      'backend:${s.backendStatus.name}',
      'error:${s.lastError ?? ""}',
      'inspector:${s.inspectorVisible}',
      'sidebar:${s.sidebarWidth.round()}',
      'inspectorW:${s.inspectorWidth.round()}',
    ].join('|');
    if (sig != _signature) {
      _signature = sig;
      setState(() {});
    }
  }

  @override
  Widget build(BuildContext context) {
    final store = widget.store;
    return Row(
      children: [
        _Rail(store: store),
        _Sidebar(store: store, searchController: widget.searchController),
        Expanded(child: widget.child),
        if (store.inspectorVisible) RunInspector(store: store, width: store.inspectorWidth),
      ],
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
          ...List.generate(6, (index) {
            final icons = [
              Icons.grid_view_rounded,
              Icons.account_tree_outlined,
              Icons.checklist_rtl_rounded,
              Icons.shield_outlined,
              Icons.psychology_outlined,
              Icons.group_outlined,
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
            selected: store.page == 6,
            onTap: () => store.setPage(6),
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
    return Stack(
      children: [
        Container(
          width: store.sidebarWidth,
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
                    Text(store.t('会话', 'Sessions'),
                        style: TextStyle(fontSize: 14, fontWeight: FontWeight.w700, color: colors.text)),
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
                      child: Text(store.t('配置库', 'Library'), style: TextStyle(fontSize: 9.5, color: colors.text2)),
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
                    hintText: store.t('搜索会话', 'Search sessions'),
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
                    _FilterChip(label: store.t('全部', 'All'), value: 'all', store: store),
                    const SizedBox(width: 4),
                    _FilterChip(label: store.t('运行中', 'Running'), value: 'running', store: store),
                    const SizedBox(width: 4),
                    _FilterChip(label: store.t('需关注', 'Attention'), value: 'attention', store: store),
                  ],
                ),
              ),
              const SizedBox(height: 6),
              Expanded(
                child: store.loadingSessions && store.sessions.isEmpty
                    ? const Center(child: CircularProgressIndicator(strokeWidth: 2))
                    : sessions.isEmpty
                        ? EmptyState(
                            icon: Icons.forum_outlined,
                            title: store.t('暂无会话', 'No sessions'),
                            detail: store.t('后端就绪后，这里会列出全部会话', 'Sessions appear once the backend is ready'),
                          )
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
                  store.t('本地 Runtime · Flutter 外壳', 'Local runtime · Flutter shell'),
                  style: TextStyle(fontSize: 9, color: colors.text3),
                ),
              ),
            ],
          ),
        ),
        // Drag handle: width is persisted through `settings.sidebar_width`.
        Positioned(
          right: 0,
          top: 0,
          bottom: 0,
          child: MouseRegion(
            cursor: SystemMouseCursors.resizeLeftRight,
            child: GestureDetector(
              behavior: HitTestBehavior.opaque,
              onHorizontalDragUpdate: (details) => store.setSidebarWidth(store.sidebarWidth + details.delta.dx),
              onHorizontalDragEnd: (_) => store.saveLayout(),
              child: Container(width: 5, color: Colors.transparent),
            ),
          ),
        ),
      ],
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
        PopupMenuItem(value: 'memory-file', child: Text('记忆文件（MEMORY.md）…', style: TextStyle(fontSize: 11.5))),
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
      case 'memory-file':
        await showDialog<void>(
          context: context,
          builder: (context) => MemoryFileDialog(store: store, initialScope: 'session-${session.id}'),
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
  const _TopBar({
    required this.store,
    required this.onToggleTheme,
    required this.isDark,
    required this.onOpenPalette,
    required this.onNewSession,
  });

  final AppStore store;
  final VoidCallback onToggleTheme;
  final bool isDark;
  final VoidCallback onOpenPalette;
  final VoidCallback onNewSession;

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    final session = store.selectedSession;
    final titles = [
      store.t('工作台', 'Workbench'),
      store.t('拓扑', 'Topology'),
      store.t('任务', 'Tasks'),
      store.t('监督', 'Supervision'),
      store.t('记忆中心', 'Memory'),
      store.t('群组', 'Groups'),
      store.t('设置', 'Settings'),
    ];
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
            titles[store.page.clamp(0, 6)],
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
          IconButton(
            tooltip: store.t('命令面板 (Ctrl+K)', 'Command palette (Ctrl+K)'),
            onPressed: onOpenPalette,
            icon: Icon(Icons.search, size: 18, color: colors.text2),
          ),
          IconButton(
            tooltip: store.t('Inspector (Ctrl+Shift+I)', 'Inspector (Ctrl+Shift+I)'),
            onPressed: () => store.toggleInspector(),
            icon: Icon(
              Icons.view_sidebar_outlined,
              size: 18,
              color: store.inspectorVisible ? colors.text : colors.text3,
            ),
          ),
          Pill(
            label: store.t('${store.runningCount} 运行中', '${store.runningCount} running'),
            tone: store.runningCount > 0 ? Tone.live : Tone.idle,
          ),
          const SizedBox(width: 8),
          Pill(
            label: switch (store.backendStatus) {
              BackendStatus.ready => store.t('本地 · 已连接', 'Local · connected'),
              BackendStatus.starting => store.t('后端启动中', 'Backend starting'),
              BackendStatus.degraded => store.t('后端异常', 'Backend degraded'),
              BackendStatus.failed => store.t('后端未运行', 'Backend down'),
              BackendStatus.stopping => store.t('后端关闭中', 'Backend stopping'),
              BackendStatus.stopped => store.t('后端已停止', 'Backend stopped'),
            },
            tone: store.backendStatus == BackendStatus.ready
                ? Tone.live
                : (store.backendStatus == BackendStatus.failed ? Tone.error : Tone.warn),
          ),
          const SizedBox(width: 8),
          Pill(
            label: switch (store.socketState) {
              SocketState.connected => store.t('WS 已连接', 'WS connected'),
              SocketState.connecting => store.t('WS 连接中', 'WS connecting'),
              SocketState.disconnected => store.t('WS 断开', 'WS disconnected'),
            },
            tone: switch (store.socketState) {
              SocketState.connected => Tone.brand,
              SocketState.connecting => Tone.warn,
              SocketState.disconnected => Tone.idle,
            },
          ),
          const SizedBox(width: 10),
          IconButton(
            tooltip: isDark ? store.t('切换浅色', 'Switch to light') : store.t('切换深色', 'Switch to dark'),
            onPressed: onToggleTheme,
            icon: Icon(isDark ? Icons.light_mode_outlined : Icons.dark_mode_outlined, size: 18),
          ),
          const SizedBox(width: 4),
          FilledButton.icon(
            onPressed: onNewSession,
            icon: const Icon(Icons.add, size: 15),
            label: Text(store.t('新建会话', 'New session'), style: const TextStyle(fontSize: 11.5)),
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

/// 惰性页面切换：只构建当前页（对照实验替代 IndexedStack）。
class _LazyPage extends StatelessWidget {
  const _LazyPage({
    required this.index,
    required this.store,
    required this.isDark,
    required this.onToggleTheme,
    this.probe,
  });

  final int index;
  final AppStore store;
  final bool isDark;
  final VoidCallback onToggleTheme;
  final String? probe;

  @override
  Widget build(BuildContext context) {
    return switch (index) {
      0 => WorkbenchPage(
          store: store,
          openMessageDetailOnLoad: probe == 'message-detail',
        ),
      1 => TopologyPage(store: store),
      2 => TasksPage(store: store),
      3 => SupervisionPage(store: store),
      4 => MemoryPage(store: store),
      5 => GroupsPage(store: store),
      _ => SettingsPage(store: store, isDark: isDark, onToggleTheme: onToggleTheme),
    };
  }
}