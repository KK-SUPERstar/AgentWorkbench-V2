import 'dart:async';
import 'dart:io' show Platform;

import 'package:flutter/foundation.dart';

import 'api_client.dart';
import 'backend_supervisor.dart';
import 'event_socket.dart';
import 'frontend_log.dart';
import 'live_turn.dart';
import 'models.dart';
import 'unified_message.dart';

export 'event_socket.dart' show SocketState;

/// Single source of truth for the shell: sessions, live turn state, connection
/// and backend lifecycle. Pages listen instead of polling on their own.
class AppStore extends ChangeNotifier {
  AppStore({required this.supervisor});

  final BackendSupervisor supervisor;

  ApiClient? _api;
  EventSocket? _socket;
  List<SessionModel> _sessions = const [];
  final Map<String, Map<String, dynamic>> _contexts = {};
  final Map<String, LiveTurn> _live = {};
  final Map<String, Map<String, dynamic>> _errors = {};
  final List<Map<String, dynamic>> _recentEvents = [];
  final Set<String> _unreadSessions = {};
  final Map<String, Map<String, dynamic>> _indexStates = {};
  final Map<String, List<Map<String, dynamic>>> _readAdvice = {};
  String? _selectedId;
  String _search = '';
  String _filter = 'all';
  int _page = 0;
  bool _loadingSessions = false;
  String? _lastError;
  BackendStatus _backendStatus = BackendStatus.stopped;
  String _backendDetail = '';
SocketState _socketState = SocketState.disconnected;
  bool _draining = false;
  String _languageMode = 'system';
  String _themeMode = 'dark';
  double _sidebarWidth = 292;
  double _inspectorWidth = 320;
  bool _inspectorVisible = false;
  double _fontScale = 1.0;
  double _monoFontScale = 1.0;
  String? _workspacePromptSession;
  int _workspacePromptSeq = 0;
  String? _memoryFocusSpaceId;
  List<GroupModel> _groups = const [];
  String? _selectedGroupId;
  final Map<String, List<Map<String, dynamic>>> _groupMessages = {};
  final Map<String, Map<String, dynamic>> _groupProgressCache = {};
  String? _groupDraft = '';
  List<String> _groupMentions = const [];
  /// 插话模式：safe = 入队等下一棒（默认，不破坏执行链）；
  /// interrupt = 立刻打断当前发言者。
  String _groupInterjectMode = 'safe';
  /// 群组发送后的一次性提示（插话已排队/已打断），随下一次发送更新。
  String? _groupNotice;

  ApiClient? get api => _api;

  /// 仅测试使用：把 ApiClient 指向一个真实 HTTP 端点，避免 widget 测试只能验证
  /// 「方法存在」而验证不到「点了按钮真的发了请求」。
  @visibleForTesting
  void attachApi(ApiClient client) {
    _api = client;
    notifyListeners();
  }

  /// 仅测试使用：注入一条真实形态的 WS 事件帧（kind=group），验证
  /// 「group 事件 → store 增量刷新 → UI 更新」链路，不需要真实后端。
  @visibleForTesting
  void debugDeliverSocketEvent(Map<String, dynamic> event) {
    _onSocketEvent(event);
  }
  List<SessionModel> get sessions => _sessions;
  String? get selectedId => _selectedId;
  SessionModel? get selectedSession {
    for (final session in _sessions) {
      if (session.id == _selectedId) return session;
    }
    return null;
  }

  List<GroupModel> get groups => _groups;
  String? get selectedGroupId => _selectedGroupId;
  GroupModel? get selectedGroup {
    for (final group in _groups) {
      if (group.id == _selectedGroupId) return group;
    }
    return null;
  }

  List<Map<String, dynamic>> groupMessages(String id) =>
      List.unmodifiable(_groupMessages[id] ?? const <Map<String, dynamic>>[]);
  Map<String, dynamic>? groupProgressOf(String id) => _groupProgressCache[id];
  String? get groupDraft => _groupDraft;
  List<String> get groupMentions => _groupMentions;
  String get groupInterjectMode => _groupInterjectMode;
  String? get groupNotice => _groupNotice;

  /// 切换插话模式；只影响后续发送，不打断正在跑的轮次。
  void setGroupInterjectMode(String mode) {
    if (mode != 'safe' && mode != 'interrupt') return;
    if (_groupInterjectMode == mode) return;
    _groupInterjectMode = mode;
    notifyListeners();
  }

  void clearGroupNotice() {
    if (_groupNotice == null) return;
    _groupNotice = null;
    notifyListeners();
  }

  String get search => _search;
  String get filter => _filter;
  int get page => _page;
  bool get loadingSessions => _loadingSessions;
  String? get lastError => _lastError;
  BackendStatus get backendStatus => _backendStatus;
  String get backendDetail => _backendDetail;
  SocketState get socketState => _socketState;
  List<Map<String, dynamic>> get recentEvents => List.unmodifiable(_recentEvents);
  Map<String, dynamic>? contextFor(String id) => _contexts[id];
  LiveTurn? liveFor(String id) => _live[id];
  Map<String, dynamic>? errorFor(String id) => _errors[id];
  bool isUnread(String id) => _unreadSessions.contains(id);

  /// Index coverage / build progress for one session's workspace. `phase` is
  /// one of `idle|building|ready|failed`; absent means "not loaded yet".
  Map<String, dynamic>? indexFor(String id) => _indexStates[id];

  /// Every duplicate/stale read hint seen in this turn, newest last.
  List<Map<String, dynamic>> readAdviceFor(String id) =>
      List.unmodifiable(_readAdvice[id] ?? const <Map<String, dynamic>>[]);

  void dismissReadAdvice(String id) {
    if (_readAdvice.remove(id) == null) return;
    notifyListeners();
  }

  int get runningCount => _sessions.where((s) => s.isRunning).length;
  int get attentionCount => _sessions.where((s) => s.needsAttention).length;

  List<SessionModel> get visibleSessions {
    final query = _search.trim().toLowerCase();
    return _sessions.where((session) {
      if (_filter == 'running' && !session.isRunning) return false;
      if (_filter == 'attention' && !session.needsAttention) return false;
      if (query.isEmpty) return true;
      return session.name.toLowerCase().contains(query) ||
          session.adapterType.toLowerCase().contains(query);
    }).toList();
  }

  Future<void> boot() async {
    supervisor.onStatus = _onBackendStatus;
    supervisor.onLog = (stream, line) {
      if (stream == 'stderr') debugPrint('[backend] $line');
    };
final ok = await supervisor.start();
    if (!ok) return;
    _api = ApiClient(baseUrl: supervisor.baseUrl, token: supervisor.token);
    _bindSocket();
    await refreshSessions();
    await refreshGroups();
    await loadPreferences();
  }

  void _bindSocket() {
    _socket = EventSocket(
      port: supervisor.port,
      token: supervisor.token,
      onEvent: _onSocketEvent,
      onState: (state, {attempt = 0, String? reason}) {
        final wasConnected = _socketState == SocketState.connected;
        _socketState = state;
        if (state == SocketState.connected && !wasConnected) {
          // 断线重连：补拉一次全量（不靠轮询、不靠手动下拉）。
          unawaited(_afterSocketReconnect());
        }
        notifyListeners();
      },
      onError: (error) => debugPrint('[ws] $error'),
    )..connect(sessionId: _selectedId);
  }

  Future<void> _afterSocketReconnect() async {
    final api = _api;
    if (api == null) return;
    try {
      await refreshSessions();
      await refreshGroups();
      if (_selectedGroupId != null) await loadGroupMessages(_selectedGroupId!);
    } catch (_) {
      // 补拉失败不崩溃；页面三态会提示重试。
    }
  }

  void _onBackendStatus(BackendStatus status, {String? detail}) {
    _backendStatus = status;
    _backendDetail = detail ?? '';
    notifyListeners();
  }

  Future<void> restartBackend() async {
    _draining = true;
    await _socket?.close();
    _socket = null;
    _draining = false;
    final ok = await supervisor.restart();
    if (!ok) return;
    _api = ApiClient(baseUrl: supervisor.baseUrl, token: supervisor.token);
    _bindSocket();
    await refreshSessions();
  }

  Future<void> refreshSessions() async {
    final api = _api;
    if (api == null) return;
    _loadingSessions = true;
    notifyListeners();
    try {
      final rows = await api.sessions(includeArchived: false);
      _sessions = rows;
      _lastError = null;
      if (_selectedId == null && rows.isNotEmpty) {
        _selectedId = rows.first.id;
      }
    } catch (error) {
      _lastError = error is ApiException ? '${error.message}（trace ${error.traceId}）' : '$error';
    } finally {
      _loadingSessions = false;
      notifyListeners();
    }
  }

  Future<void> selectSession(String? id) async {
    if (_selectedId == id) return;
    _selectedId = id;
    if (id != null) _unreadSessions.remove(id);
    _socket?.subscribe(id);
    notifyListeners();
    if (id != null) {
      await loadContext(id);
      await loadIndexStatus(id);
      await loadSessionMetrics(id);
    }
  }

  /// Pull the server-side index snapshot so the chip is correct right after a
  /// restart, before any `harness_index_*` event arrives.
  Future<void> loadIndexStatus(String id) async {
    final api = _api;
    if (api == null) return;
    try {
      final payload = await api.harnessIndex(id);
      final index = (payload['index'] as Map?)?.cast<String, dynamic>();
      final build = (payload['build'] as Map?)?.cast<String, dynamic>();
      final merged = <String, dynamic>{
        ...?_indexStates[id],
        'available': payload['available'] == true,
        'reason': payload['reason'],
        'workspace': payload['workspace'],
        ...?index,
        ...?build,
        'updated_at': DateTime.now().toIso8601String(),
      };
      _indexStates[id] = merged;
      notifyListeners();
    } catch (error) {
      FrontendLog.write('tool', 'index_status_failed', level: 'warn', sessionId: id, data: {
        'error': '$error',
      });
    }
  }

  Future<void> loadContext(String id) async {
    final api = _api;
    if (api == null) return;
    try {
      final context = await api.sessionContext(id);
      _contexts[id] = context;
      final latest = context['latest_error'];
      if (latest is Map && latest.isNotEmpty) {
        _errors[id] = latest.cast<String, dynamic>();
      }
      notifyListeners();
    } catch (error) {
      _lastError = error is ApiException ? error.message : '$error';
      notifyListeners();
    }
  }

  void setSearch(String value) {
    _search = value;
    notifyListeners();
  }

  void setFilter(String value) {
    _filter = value;
    notifyListeners();
  }

void setPage(int value) {
    _page = value;
    notifyListeners();
  }

  // ---- language / theme / layout ---------------------------------------
  String get languageMode => _languageMode;
  String get themeMode => _themeMode;
  double get sidebarWidth => _sidebarWidth;
  double get inspectorWidth => _inspectorWidth;
  bool get inspectorVisible => _inspectorVisible;
  double get fontScale => _fontScale;
  double get monoFontScale => _monoFontScale;

  /// Session that just reported `workspace_required`; the shell prompts for a
  /// working directory and calls [setWorkspace] on confirm.
  String? get workspacePromptSession => _workspacePromptSession;
  int get workspacePromptSeq => _workspacePromptSeq;

  void clearWorkspacePrompt() {
    _workspacePromptSession = null;
    _workspacePromptSeq = 0;
  }

  /// Space the topology panel asked the memory centre to open.
  String? get memoryFocusSpaceId => _memoryFocusSpaceId;

  void focusMemorySpace(String spaceId) {
    _memoryFocusSpaceId = spaceId;
    _page = 4;
    notifyListeners();
  }

  void clearMemoryFocus() {
    if (_memoryFocusSpaceId == null) return;
    _memoryFocusSpaceId = null;
    notifyListeners();
  }

  /// `system` follows the OS locale, matching the legacy `i18n.language()`.
  bool get isZh {
    if (_languageMode == 'zh') return true;
    if (_languageMode == 'en') return false;
    return Platform.localeName.toLowerCase().startsWith('zh');
  }

  String t(String zh, String en) => isZh ? zh : en;

  Future<void> setLanguage(String mode) async {
    if (mode != 'system' && mode != 'zh' && mode != 'en') return;
    _languageMode = mode;
    notifyListeners();
    await _saveSetting('language', mode);
  }

  Future<void> setThemeMode(String mode) async {
    if (mode != 'system' && mode != 'dark' && mode != 'light') return;
    _themeMode = mode;
    notifyListeners();
    await _saveSetting('theme', mode);
  }

  void setSidebarWidth(double value) {
    _sidebarWidth = value.clamp(220.0, 420.0).toDouble();
    notifyListeners();
  }

  void setInspectorWidth(double value) {
    _inspectorWidth = value.clamp(260.0, 520.0).toDouble();
    notifyListeners();
  }

  void toggleInspector([bool? visible]) {
    _inspectorVisible = visible ?? !_inspectorVisible;
    notifyListeners();
  }

  /// 拖动过程中只改内存并重绘，不发请求——否则每一帧都会落一次 PUT。
  void previewFontScale(double value) {
    _fontScale = value.clamp(0.85, 1.5).toDouble();
    notifyListeners();
  }

  /// 松手（或点预设）时落一次持久化。
  Future<void> setFontScale(double value) async {
    final clamped = value.clamp(0.85, 1.5).toDouble();
    _fontScale = clamped;
    notifyListeners();
    await _saveSetting('font_scale', clamped.toStringAsFixed(2));
  }

  void previewMonoFontScale(double value) {
    _monoFontScale = value.clamp(0.85, 1.5).toDouble();
    notifyListeners();
  }

  Future<void> setMonoFontScale(double value) async {
    final clamped = value.clamp(0.85, 1.5).toDouble();
    _monoFontScale = clamped;
    notifyListeners();
    await _saveSetting('mono_font_scale', clamped.toStringAsFixed(2));
  }

  Future<void> saveLayout() async {
    await _saveSetting('sidebar_width', '${_sidebarWidth.round()}');
    await _saveSetting('inspector_width', '${_inspectorWidth.round()}');
    await _saveSetting('layout_inspector_visible', _inspectorVisible ? '1' : '0');
    await _saveSetting('font_scale', _fontScale.toStringAsFixed(2));
    await _saveSetting('mono_font_scale', _monoFontScale.toStringAsFixed(2));
  }

  Future<void> _saveSetting(String key, String value) async {
    try {
      await _api?.put('/settings/$key', body: {'value': value});
    } catch (_) {
      // Persistence must never break the UI.
    }
  }

  Future<void> loadPreferences() async {
    final api = _api;
    if (api == null) return;
    Future<String> read(String key) async {
      try {
        final data = await api.setting(key);
        return (data['value'] ?? '').toString();
      } catch (_) {
        return '';
      }
    }

    final language = await read('language');
    if (language.isNotEmpty) _languageMode = language;
    final theme = await read('theme');
    if (theme.isNotEmpty) _themeMode = theme;
    final sidebar = double.tryParse(await read('sidebar_width'));
    if (sidebar != null) _sidebarWidth = sidebar.clamp(220.0, 420.0).toDouble();
    final inspector = double.tryParse(await read('inspector_width'));
    if (inspector != null) _inspectorWidth = inspector.clamp(260.0, 520.0).toDouble();
    final visible = await read('layout_inspector_visible');
    if (visible.isNotEmpty) _inspectorVisible = visible == '1' || visible.toLowerCase() == 'true';
    final fontScale = double.tryParse(await read('font_scale'));
    if (fontScale != null) _fontScale = fontScale.clamp(0.85, 1.5).toDouble();
    final monoFontScale = double.tryParse(await read('mono_font_scale'));
    if (monoFontScale != null) _monoFontScale = monoFontScale.clamp(0.85, 1.5).toDouble();
    notifyListeners();
  }

  // ---- actions ---------------------------------------------------------
  Future<void> sendMessage(String id, String text) => sendUnifiedMessage(id, text);

  Future<void> sendUnifiedMessage(String id, String text) async {
    final api = _api;
    if (api == null || text.trim().isEmpty) return;
    final live = _live.putIfAbsent(id, () => LiveTurn(sessionId: id));
    live.reset();
    notifyListeners();
    try {
      // 走统一消息入口（契约 §API-CONTRACT）：后端按 conversation_id 分派，
      // Direct 会话内部仍复用既有 send_message，行为不变但前端不再绕过统一层。
      await api.sendUnifiedMessage('direct:$id', text);
    } on ApiException catch (error) {
      // 统一入口不存在（旧后端 404/405/501）时退回会话消息接口。
      // 只在这类"请求未被执行"的状态下回退，避免重复投递。
      if (const {404, 405, 501}.contains(error.status)) {
        await api.sendMessage(id, text);
        return;
      }
      live.running = false;
      _lastError = '${error.message}（trace ${error.traceId}）';
      notifyListeners();
    } catch (error) {
      live.running = false;
      _lastError = '$error';
      notifyListeners();
    }
  }

  Future<void> stop(String id) async {
    final api = _api;
    if (api == null) return;
    await api.stopSession(id);
  }

  Future<void> retryTurn(String id, String? turnId) async {
    final api = _api;
    if (api == null) return;
    try {
      await api.post('/sessions/$id/retry', query: {'turn_id': turnId});
      _live.putIfAbsent(id, () => LiveTurn(sessionId: id)).reset();
      _errors.remove(id);
      notifyListeners();
    } catch (error) {
      _lastError = error is ApiException ? error.message : '$error';
      notifyListeners();
    }
  }

  Future<void> continueRequest(String id) async {
    final api = _api;
    if (api == null) return;
    await api.post('/sessions/$id/continue');
  }

  // ---- 真实运行指标（Composer 指标栏） -------------------------------
  final Map<String, Map<String, dynamic>> _sessionMetrics = {};
  final Map<String, List<Map<String, dynamic>>> _sessionEvents = {};

  Map<String, dynamic>? sessionMetricsOf(String id) => _sessionMetrics[id];

  /// 执行事件（工具/文件变更/测试/轮次）：会话时间线的结构化卡片数据源。
  List<Map<String, dynamic>>? sessionEventsOf(String id) => _sessionEvents[id];

  Future<void> loadSessionMetrics(String id) async {
    final api = _api;
    if (api == null) return;
    try {
      _sessionMetrics[id] = await api.sessionMetrics(id);
    } catch (_) {
      // 指标失败不阻断输入；指标栏显示 —。
    }
  }

  Future<void> loadSessionEvents(String id) async {
    final api = _api;
    if (api == null) return;
    try {
      _sessionEvents[id] = await api.sessionEvents(id);
    } catch (_) {
      // 事件加载失败不阻断消息展示。
    }
  }

  /// 文档 §7：历史分页——加载更早的消息。
  /// 分页由页面级组件（MessageTimelineArea / GroupsPage）自行管理：
  /// 它们持有消息列表并在滚到顶时调用 api.messages(limit, offset)。
  /// 本方法保留为 store 层预留接口，后端补齐 offset 参数后可直接使用。
  Future<bool> loadOlderMessages(
    String sessionId, {
    int pageSize = 50,
    int offset = 0,
  }) async {
    final api = _api;
    if (api == null) return false;
    try {
      // 后端暂无 offset 参数；页面级组件已实现分页逻辑。
      // 此处返回 false 表示无更多数据，页面级组件自行处理。
      return false;
    } catch (_) {
      return false;
    }
  }

  // ---- 多 Agent 群组 ------------------------------------------------------
  /// 群组列表加载失败标记：三态（加载中/空/失败）用；失败必须给重试，
  /// 不得渲染成空列表。
  bool _groupsLoadFailed = false;
  bool get groupsLoadFailed => _groupsLoadFailed;

  Future<void> refreshGroups() async {
    final api = _api;
    if (api == null) return;
    try {
      _groups = await api.groups();
      _lastError = null;
      _groupsLoadFailed = false;
      // D1：列表卡片轮次走真实进度——列表接口不带 delivery_count，
      // 加载后批量补拉一次（失败不阻断列表本身）。
      for (final group in _groups) {
        unawaited(loadGroupProgress(group.id));
      }
    } catch (error) {
      _lastError = error is ApiException ? '${error.message}（trace ${error.traceId}）' : '$error';
      _groupsLoadFailed = true;
    }
    notifyListeners();
  }

  Future<void> selectGroup(String? id) async {
    _selectedGroupId = id;
    notifyListeners();
    if (id != null) {
      final api = _api;
      if (api != null) {
        try {
          final detail = await api.group(id);
          final index = _groups.indexWhere((g) => g.id == id);
          if (index >= 0) {
            _groups[index] = GroupModel.fromJson(detail);
          }
        } catch (_) {
          // 详情失败不阻塞消息流。
        }
      }
      await loadGroupMessages(id);
    }
  }

  Future<void> updateGroup(String id, Map<String, dynamic> changes) async {
    final api = _api;
    if (api == null) return;
    try {
      await api.updateGroup(id, changes);
      await refreshGroups();
      if (_selectedGroupId == id) await loadGroupMessages(id);
    } catch (error) {
      _lastError = error is ApiException ? error.message : '$error';
      notifyListeners();
    }
  }

  Future<void> archiveGroup(String id) async {
    final api = _api;
    if (api == null) return;
    try {
      await api.archiveGroup(id);
      await refreshGroups();
      if (_selectedGroupId == id) {
        await loadGroupMessages(id);
      }
    } catch (error) {
      _lastError = error is ApiException ? error.message : '$error';
      notifyListeners();
    }
  }

  Future<void> deleteGroup(String id) async {
    final api = _api;
    if (api == null) return;
    try {
      await api.deleteGroup(id);
      if (_selectedGroupId == id) _selectedGroupId = null;
      await refreshGroups();
    } catch (error) {
      _lastError = error is ApiException ? error.message : '$error';
      notifyListeners();
    }
  }

  Future<void> loadGroupProgress(String id) async {
    final api = _api;
    if (api == null) return;
    try {
      _groupProgressCache[id] = await api.groupProgress(id);
    } catch (_) {
      // 进度拉取失败：卡片显示「—」，不伪造 0。
    }
    notifyListeners();
  }

  Future<void> loadGroupMessages(String id) async {
    final api = _api;
    if (api == null) return;
    try {
      _groupMessages[id] = await api.groupMessages(id);
      final progress = await api.groupProgress(id);
      _groupProgressCache[id] = progress;
    } catch (error) {
      _lastError = error is ApiException ? error.message : '$error';
    }
    notifyListeners();
  }

  Future<Map<String, dynamic>?> createGroup({
    required String name,
    required String objective,
    required List<String> memberSessionIds,
    Map<String, String> roles = const {},
    String? workspacePath,
    int maxRounds = 0,
  }) async {
    final api = _api;
    if (api == null) return null;
    try {
      final detail = await api.createGroup({
        'name': name,
        'objective': objective,
        'member_session_ids': memberSessionIds,
        'roles': roles,
        'workspace_path': ?workspacePath,
        'max_rounds': maxRounds,
      });
      await refreshGroups();
      final created = GroupModel.fromJson(detail);
      await selectGroup(created.id);
      return detail;
    } catch (error) {
      _lastError = error is ApiException ? '${error.message}（trace ${error.traceId}）' : '$error';
      notifyListeners();
      return null;
    }
  }

  Future<void> sendGroupMessage(
    String groupId,
    String text, {
    List<String> mentions = const [],
    String mode = 'safe',
  }) async {
    final api = _api;
    if (api == null || text.trim().isEmpty) return;
    // 修复：群组发言者用群组内的 user 会话，不用全局 selectedId
    // （全局 selectedId 可能指向其他会话，导致发送者不在群组中被拒）
    final group = _groups.firstWhere(
      (g) => g.id == groupId,
      orElse: () => throw StateError('Group not found'),
    );
    final userMember = group.members.firstWhere(
      (m) => m.role == 'user',
      orElse: () => throw StateError('No user member in group'),
    );
    final senderId = userMember.sessionId;
    try {
      final result = await api.sendGroupMessage(
        groupId,
        senderId,
        text,
        mentionSessionIds: mentions,
        mode: mode,
      );
      if (result['status'] == 'denied' || result['status'] == 'error') {
      _lastError = (result['error'] ?? '发送失败').toString();
      notifyListeners();
      return;
    }
      // 执行中插话：后端入队，等下一棒派发时并入输入。给出明确反馈，
      // 避免用户以为消息丢了而重复发送。
      if (result['status'] == 'queued_interjection') {
        _groupNotice = mode == 'interrupt'
            ? '已中断当前发言者，消息将在其停止后进入接力'
            : '当前发言者正在执行，消息已排队，将在下一棒派发时并入';
        notifyListeners();
      } else if (result['interrupted'] == true) {
        _groupNotice = '已打断当前发言者，消息已投递给下一棒';
        notifyListeners();
      }
      _groupDraft = '';
      _groupMentions = const [];
      await loadGroupMessages(groupId);
    } catch (error) {
      _lastError = error is ApiException ? '${error.message}（trace ${error.traceId}）' : '$error';
      notifyListeners();
    }
  }

  Future<void> setGroupDraft(String text) async {
    _groupDraft = text;
    notifyListeners();
  }

  Future<void> toggleGroupMention(String sessionId) async {
    final mentions = [..._groupMentions];
    if (mentions.contains(sessionId)) {
      mentions.remove(sessionId);
    } else {
      mentions.add(sessionId);
    }
    _groupMentions = mentions;
    notifyListeners();
  }

  Future<void> startGroup(String id) async {
    final api = _api;
    if (api == null) return;
    try {
      await api.startGroup(id);
      await loadGroupMessages(id);
      await refreshGroups();
    } catch (error) {
      _lastError = error is ApiException ? error.message : '$error';
      notifyListeners();
    }
  }

  Future<void> pauseGroup(String id) async {
    final api = _api;
    if (api == null) return;
    try {
      await api.pauseGroup(id);
      await loadGroupMessages(id);
      await refreshGroups();
    } catch (error) {
      _lastError = error is ApiException ? error.message : '$error';
      notifyListeners();
    }
  }

  Future<void> resumeGroup(String id) async {
    final api = _api;
    if (api == null) return;
    try {
      await api.resumeGroup(id);
      await loadGroupMessages(id);
      await refreshGroups();
    } catch (error) {
      _lastError = error is ApiException ? error.message : '$error';
      notifyListeners();
    }
  }

  Future<void> stopGroup(String id) async {
    final api = _api;
    if (api == null) return;
    try {
      await api.stopGroup(id);
      await loadGroupMessages(id);
      await refreshGroups();
    } catch (error) {
      _lastError = error is ApiException ? error.message : '$error';
      notifyListeners();
    }
  }

  Future<void> addGroupMember(String groupId, String sessionId, String role) async {
    final api = _api;
    if (api == null) return;
    try {
      await api.addGroupMember(groupId, sessionId, role);
      await refreshGroups();
      if (_selectedGroupId == groupId) await loadGroupMessages(groupId);
    } catch (error) {
      _lastError = error is ApiException ? error.message : '$error';
      notifyListeners();
    }
  }

  Future<void> removeGroupMember(String groupId, String sessionId) async {
    final api = _api;
    if (api == null) return;
    try {
      await api.removeGroupMember(groupId, sessionId);
      await refreshGroups();
      if (_selectedGroupId == groupId) await loadGroupMessages(groupId);
    } catch (error) {
      _lastError = error is ApiException ? error.message : '$error';
      notifyListeners();
    }
  }

  Future<void> reorderGroupMembers(String groupId, List<String> ordered) async {
    final api = _api;
    if (api == null) return;
    try {
      await api.reorderGroup(groupId, ordered);
      await refreshGroups();
    } catch (error) {
      _lastError = error is ApiException ? error.message : '$error';
      notifyListeners();
    }
  }

  Future<void> setGroupWorkspace(String groupId, String? path) async {
    final api = _api;
    if (api == null) return;
    try {
      await api.setGroupWorkspace(groupId, path);
      await refreshGroups();
    } catch (error) {
      _lastError = error is ApiException ? error.message : '$error';
      notifyListeners();
    }
  }

  Future<void> setPermission(String id, String permission, bool grant) async {
    final api = _api;
    if (api == null) return;
    try {
      if (grant) {
        await api.post('/sessions/$id/permissions', body: {'permission': permission});
      } else {
        await api.delete('/sessions/$id/permissions/$permission');
      }
      await loadContext(id);
      await refreshSessions();
    } catch (error) {
      _lastError = error is ApiException ? error.message : '$error';
      notifyListeners();
    }
  }

  Future<void> setWorkspace(String id, String? path, {String? reason}) async {
    final api = _api;
    if (api == null) return;
    try {
      await api.post('/sessions/$id/workspace', body: {'workspace_path': path, 'reason': reason});
      await loadContext(id);
      await refreshSessions();
    } catch (error) {
      _lastError = error is ApiException ? error.message : '$error';
      notifyListeners();
    }
  }

  Future<void> grantMemory(String sessionId, String spaceId, String permission, String mode, {int? ttlSeconds}) async {
    final api = _api;
    if (api == null) return;
    try {
      await api.post('/memory/grants', body: {
        'session_id': sessionId,
        'space_id': spaceId,
        'permission': permission,
        'mode': mode,
        'ttl_seconds': ?ttlSeconds,
      });
      await loadContext(sessionId);
    } catch (error) {
      _lastError = error is ApiException ? error.message : '$error';
      notifyListeners();
    }
  }

  Future<void> dismissError(String id) async {
    _errors.remove(id);
    notifyListeners();
  }

  // ---- events ----------------------------------------------------------
  void _onSocketEvent(Map<String, dynamic> event) {
    _recentEvents.add(event);
    if (_recentEvents.length > 200) _recentEvents.removeAt(0);
    final kind = event['kind'] as String? ?? '';
    final sessionId = event['session_id'] as String?;
    final data = (event['data'] as Map?)?.cast<String, dynamic>() ?? const <String, dynamic>{};
    if (sessionId != null) _applyLiveEvent(kind, sessionId, data);

    if (const {
      'session_created',
      'session_updated',
      'session_archived',
      'session_workspace_changed',
      'turn_started',
      'turn_finished',
      'task',
    }.contains(kind)) {
      unawaited(refreshSessions());
    }
    if (kind == 'workspace_required' && sessionId != null) {
      // Legacy `_prompt_workspace_required`: the worker refused a local tool
      // because no workspace is bound. Surface it so the UI can ask for one.
      _workspacePromptSession = sessionId;
      _workspacePromptSeq += 1;
    }
    if (kind == 'group' || kind.startsWith('group.')) {
      // 群组状态迁移（创建/接力/暂停/归档/删除/消息）：刷新群组列表与当前群组消息流。
      // `group.round_completed` / `group.task_completed` 是独立事件名，必须一起处理，
      // 否则验收通过后徽标会停在"待验收"，界面和后端状态对不上。
      // 去重语义：loadGroupMessages 是全量替换（按 message id 覆盖），重复事件
      // 不会产生重复消息；断线重连走 _afterSocketReconnect 的补拉。
      unawaited(refreshGroups());
      if (_selectedGroupId != null) {
        unawaited(loadGroupMessages(_selectedGroupId!));
      }
    }
    // 文档 §3：message.* 事件——前端只根据事件更新视图，不自行推断后端状态。
    // 事件帧携带 conversation_id + message_id + sequence + occurred_at。
    if (kind.startsWith('message.') && data['message_id'] != null) {
      _applyMessageEvent(kind, data);
    }
    if (kind == 'session_workspace_changed' && sessionId != null) {
      unawaited(loadIndexStatus(sessionId));
    }
    if (sessionId != null && sessionId == _selectedId) {
      unawaited(loadContext(sessionId));
    }
    notifyListeners();
  }

  /// 文档 §3：message.* 事件处理——前端只根据事件更新视图，不自行推断后端状态。
  /// 缓存消息状态（按 message_id），供 UI 渲染状态徽标。
  final Map<String, UnifiedMessage> _messageStatusCache = {};

  UnifiedMessage? messageStatusOf(String messageId) =>
      _messageStatusCache[messageId];

  void _applyMessageEvent(String kind, Map<String, dynamic> data) {
    final msgId = data['message_id'] as String? ?? data['id'] as String?;
    if (msgId == null || msgId.isEmpty) return;
    final convId = data['conversation_id'] as String?;
    final statusStr = kind.split('.').last; // 'message.delivered' → 'delivered'
    final status = MessageStatus.fromString(statusStr);
    final seq = data['sequence'] as int? ?? 0;
    final occurredAt = data['occurred_at'] as String? ?? data['created_at'] as String?;

    final existing = _messageStatusCache[msgId];
    _messageStatusCache[msgId] = UnifiedMessage(
      id: msgId,
      content: data['content'] as String? ?? existing?.content ?? '',
      conversationType: data['conversation_type'] as String? ?? existing?.conversationType ?? 'direct',
      conversationId: convId ?? existing?.conversationId,
      senderId: data['sender_id'] as String? ?? existing?.senderId,
      senderType: data['sender_type'] as String? ?? existing?.senderType,
      sourceSessionId: data['source_session_id'] as String? ?? existing?.sourceSessionId,
      sourceTurnId: data['source_turn_id'] as String? ?? existing?.sourceTurnId,
      deliveryId: data['delivery_id'] as String? ?? existing?.deliveryId,
      causationId: data['causation_id'] as String? ?? existing?.causationId,
      status: status,
      sequence: seq > (existing?.sequence ?? 0) ? seq : (existing?.sequence ?? 0),
      createdAt: existing?.createdAt ?? data['created_at'] as String?,
      occurredAt: occurredAt,
      metadata: existing?.metadata ?? const {},
      role: existing?.role ?? 'assistant',
      kind: existing?.kind ?? 'text',
    );
    // 触发相关会话刷新（群组消息流或直聊消息流）
    if (convId != null && convId == _selectedGroupId) {
      unawaited(loadGroupMessages(convId));
    } else if (convId != null && convId == _selectedId) {
      unawaited(loadContext(convId));
    }
  }

  void _applyLiveEvent(String kind, String sessionId, Map<String, dynamic> data) {
    final live = _live.putIfAbsent(sessionId, () => LiveTurn(sessionId: sessionId));
    live.lastEvent = kind;
    switch (kind) {
      case 'turn_started':
        live.reset(turnId: data['turn_id'] as String?);
        _errors.remove(sessionId);
        _readAdvice.remove(sessionId);
        return;
      case 'assistant_delta':
        final delta = data['text'] as String? ?? '';
        if (delta.isNotEmpty) {
          if (!live.running) live.reset();
          live.text += delta;
          FrontendLog.write(
            'agent', 'ui_stream_delta',
            traceId: data['trace_id'] as String?,
            sessionId: sessionId,
            turnId: data['turn_id'] as String?,
            data: {'chars': live.text.length, 'delta': delta},
          );
        }
        return;
      case 'assistant_done':
        live.text = data['text'] as String? ?? live.text;
        return;
      case 'assistant_interrupted':
        live.text = data['text'] as String? ?? live.text;
        live.running = false;
        return;
      case 'tool_call':
        final raw = (data['tool_call'] as Map?)?.cast<String, dynamic>();
        if (raw != null) {
          live.upsertTool(raw);
          FrontendLog.write(
            'tool', 'ui_tool_card_opened',
            traceId: data['trace_id'] as String?,
            sessionId: sessionId,
            turnId: data['turn_id'] as String?,
            data: {'tool': raw['tool_name'], 'call_id': raw['call_id']},
          );
        }
        return;
      case 'tool_result':
        final raw = (data['tool_call'] as Map?)?.cast<String, dynamic>();
        if (raw != null) live.upsertTool(raw);
        return;
      case 'turn_finished':
        live.running = false;
        live.status = data['status'] as String? ?? 'completed';
        if (sessionId != _selectedId) _unreadSessions.add(sessionId);
        return;
      case 'turn_error':
        final payload = (data['payload'] as Map?)?.cast<String, dynamic>();
        if (payload != null) _errors[sessionId] = payload;
        live.running = false;
        live.status = 'failed';
        return;
      case 'session_status':
        final status = data['status'] as String?;
        if (status != null) {
          _sessions = _sessions.map((s) => s.id == sessionId
              ? SessionModel(
                  id: s.id,
                  name: s.name,
                  status: status,
                  adapterType: s.adapterType,
                  workspacePath: s.workspacePath,
                  modelDisplayName: s.modelDisplayName,
                  agentId: s.agentId,
                  permissions: s.permissions,
                  memoryEnabled: s.memoryEnabled,
                  updatedAt: s.updatedAt,
                  archived: s.archived,
                  sessionOverrides: s.sessionOverrides,
                )
              : s).toList();
          if (status != 'running' && status != 'queued' && status != 'tool') {
            live.running = false;
          }
        }
        return;
      case 'harness_index_started':
        _mergeIndex(sessionId, {'phase': 'building', 'building': true, 'scanned': 0, 'last_error': ''});
        return;
      case 'harness_index_progress':
        _mergeIndex(sessionId, {...data, 'phase': 'building', 'building': true});
        return;
      case 'harness_index_completed':
        _mergeIndex(sessionId, {
          ...data,
          'phase': 'ready',
          'building': false,
          'last_error': '',
          'updated_at': DateTime.now().toIso8601String(),
        });
        return;
      case 'harness_index_failed':
        _mergeIndex(sessionId, {
          'phase': 'failed',
          'building': false,
          'last_error': data['error'] ?? '未知错误',
          'updated_at': DateTime.now().toIso8601String(),
        });
        return;
      case 'harness_file_read_advice':
        _pushReadAdvice(sessionId, data);
        return;
    }
  }

  void _mergeIndex(String sessionId, Map<String, dynamic> patch) {
    _indexStates[sessionId] = {...?_indexStates[sessionId], ...patch};
  }

  /// The backend emits one event per read; the UI only needs one entry per
  /// (file, window, version, turn) so the banner does not flicker.
  void _pushReadAdvice(String sessionId, Map<String, dynamic> data) {
    final key = '${data['path']}:${data['first_line']}-${data['last_line']}:'
        '${data['version']}:${data['turn_id']}';
    final rows = _readAdvice.putIfAbsent(sessionId, () => <Map<String, dynamic>>[]);
    if (rows.any((row) => '${row['path']}:${row['first_line']}-${row['last_line']}:'
        '${row['version']}:${row['turn_id']}' == key)) {
      return;
    }
    rows.add({...data, 'key': key, 'at': DateTime.now().toIso8601String()});
    if (rows.length > 20) rows.removeAt(0);
  }

  void clearLiveText(String sessionId) {
    final live = _live[sessionId];
    if (live != null) live.text = '';
  }

  Future<void> shutdown() async {
    if (_draining) return;
    _draining = true;
    await _socket?.close();
    await supervisor.shutdown();
    _setStopped();
  }

  void _setStopped() {
    _backendStatus = BackendStatus.stopped;
    notifyListeners();
  }
}