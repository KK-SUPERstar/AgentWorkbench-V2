import 'dart:async';
import 'dart:convert';

import 'package:web_socket_channel/web_socket_channel.dart';

import 'frontend_log.dart';

enum SocketState { disconnected, connecting, connected }

/// Event stream client with exponential-backoff reconnect.
///
/// Reconnect policy: 0.5s, 1s, 2s, 4s, 8s (capped). After a reconnect the shell
/// re-reads `/sessions` because events are not replayed.
class EventSocket {
  EventSocket({
    required this.port,
    required this.token,
    this.onEvent,
    this.onState,
    this.onError,
  });

  final int port;
  final String token;
  final void Function(Map<String, dynamic> event)? onEvent;
  final void Function(SocketState state, {int attempt, String? reason})? onState;
  final void Function(Object error)? onError;

  WebSocketChannel? _channel;
  StreamSubscription<dynamic>? _subscription;
  Timer? _retryTimer;
  Timer? _watchdog;
  SocketState state = SocketState.disconnected;
  int _attempt = 0;
  bool _closed = false;
  String? _sessionFilter;
  DateTime? _lastMessageAt;

  void connect({String? sessionId}) {
    if (_closed) return;
    _sessionFilter = sessionId ?? _sessionFilter;
    _retryTimer?.cancel();
    _watchdog?.cancel();
    _setState(SocketState.connecting);
    FrontendLog.write('comm', 'ws_connecting', data: {
      'port': port,
      'session_id': _sessionFilter,
      'attempt': _attempt,
    });
    final uri = Uri(
      scheme: 'ws',
      host: '127.0.0.1',
      port: port,
      path: '/events',
      queryParameters: {
        'token': token,
        if (_sessionFilter != null) 'session_id': _sessionFilter!,
      },
    );
    try {
      final channel = WebSocketChannel.connect(uri);
      _channel = channel;
      _subscription = channel.stream.listen(
        _onMessage,
        onError: (Object error) {
          FrontendLog.write('comm', 'ws_error', level: 'warn', data: {'error': '$error'});
          onError?.call(error);
          _scheduleReconnect('error: $error');
        },
        onDone: () {
          FrontendLog.write('comm', 'ws_closed', data: {
            'attempt': _attempt,
            'session_id': _sessionFilter,
          });
          if (!_closed) _scheduleReconnect('closed');
        },
        cancelOnError: true,
      );
      _setState(SocketState.connected);
      FrontendLog.write('comm', 'ws_open', data: {
        'port': port,
        'session_id': _sessionFilter,
      });
      _attempt = 0;
      _lastMessageAt = DateTime.now();
      _watchdog?.cancel();
      _watchdog = Timer.periodic(const Duration(seconds: 10), (_) => _checkSilence());
    } catch (error) {
      onError?.call(error);
      _scheduleReconnect('connect: $error');
    }
  }

  void _onMessage(dynamic raw) {
    _lastMessageAt = DateTime.now();
    if (raw is! String) return;
    final decoded = jsonDecode(raw);
    if (decoded is! Map) return;
    final message = decoded.cast<String, dynamic>();
    switch (message['type']) {
      case 'ping':
        _send({'type': 'pong'});
        return;
      case 'hello':
        return;
      case 'event':
        onEvent?.call(message);
        return;
      default:
        return;
    }
  }

  void _checkSilence() {
    final last = _lastMessageAt;
    if (last == null) return;
    if (DateTime.now().difference(last) > const Duration(seconds: 40)) {
      FrontendLog.write('comm', 'ws_timeout', level: 'warn', data: {
        'silence_ms': DateTime.now().difference(last).inMilliseconds,
      });
      _scheduleReconnect('silence');
    }
  }

  void _scheduleReconnect(String reason) {
    if (_closed) return;
    _setState(SocketState.disconnected, reason: reason);
    _subscription?.cancel();
    _subscription = null;
    _channel = null;
    _watchdog?.cancel();
    _attempt += 1;
    final delayMs = (500 * (1 << (_attempt - 1).clamp(0, 4))).clamp(500, 8000);
    FrontendLog.write('comm', 'ws_reconnect', level: 'warn', data: {
      'reason': reason,
      'attempt': _attempt,
      'delay_ms': delayMs,
    });
    _retryTimer?.cancel();
    _retryTimer = Timer(Duration(milliseconds: delayMs), () {
      connect(sessionId: _sessionFilter);
    });
  }

  void subscribe(String? sessionId) {
    _sessionFilter = sessionId;
    _send({'type': 'subscribe', 'session_id': sessionId});
  }

  void _send(Map<String, dynamic> payload) {
    try {
      _channel?.sink.add(jsonEncode(payload));
    } catch (_) {
      // A closed sink is handled by the reconnect timer.
    }
  }

  void _setState(SocketState next, {String? reason}) {
    state = next;
    onState?.call(next, attempt: _attempt, reason: reason);
  }

  Future<void> close() async {
    _closed = true;
    FrontendLog.write('comm', 'ws_close_requested', data: {'session_id': _sessionFilter});
    _retryTimer?.cancel();
    _watchdog?.cancel();
    await _subscription?.cancel();
    try {
      await _channel?.sink.close();
    } catch (_) {
      // Ignore: process is going away.
    }
  }
}