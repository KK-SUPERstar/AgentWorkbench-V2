import 'dart:async';

import 'package:flutter/foundation.dart';

import 'api_client.dart';
import 'backend_supervisor.dart';
import 'event_socket.dart';

export 'event_socket.dart' show SocketState;
import 'models.dart';

/// Single source of truth for the shell: sessions, connection state and
/// backend lifecycle. Pages listen instead of polling on their own.
class AppStore extends ChangeNotifier {
  AppStore({required this.supervisor});

  final BackendSupervisor supervisor;

  ApiClient? _api;
  EventSocket? _socket;
  List<SessionModel> _sessions = const [];
  final Map<String, Map<String, dynamic>> _contexts = {};
  final List<Map<String, dynamic>> _recentEvents = [];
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

  ApiClient? get api => _api;
  List<SessionModel> get sessions => _sessions;
  String? get selectedId => _selectedId;
  SessionModel? get selectedSession {
    for (final session in _sessions) {
      if (session.id == _selectedId) return session;
    }
    return null;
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
    final socket = EventSocket(
      port: supervisor.port,
      token: supervisor.token,
      onEvent: _onSocketEvent,
      onState: (state, {attempt = 0, String? reason}) {
        _socketState = state;
        notifyListeners();
      },
      onError: (error) => debugPrint('[ws] $error'),
    );
    _socket = socket;
    socket.connect();
    await refreshSessions();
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
    _socket = EventSocket(
      port: supervisor.port,
      token: supervisor.token,
      onEvent: _onSocketEvent,
      onState: (state, {attempt = 0, String? reason}) {
        _socketState = state;
        notifyListeners();
      },
    )..connect(sessionId: _selectedId);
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
    _socket?.subscribe(id);
    notifyListeners();
    if (id != null) await loadContext(id);
  }

  Future<void> loadContext(String id) async {
    final api = _api;
    if (api == null) return;
    try {
      final context = await api.sessionContext(id);
      _contexts[id] = context;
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

  void _onSocketEvent(Map<String, dynamic> event) {
    _recentEvents.add(event);
    if (_recentEvents.length > 200) _recentEvents.removeAt(0);
    final kind = event['kind'] as String? ?? '';
    final sessionId = event['session_id'] as String?;
    if (const {
      'session_created',
      'session_updated',
      'session_status',
      'session_archived',
      'session_workspace_changed',
      'turn_started',
      'turn_finished',
      'task',
    }.contains(kind)) {
      unawaited(refreshSessions());
    }
    if (sessionId != null && sessionId == _selectedId) {
      unawaited(loadContext(sessionId));
    }
    notifyListeners();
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