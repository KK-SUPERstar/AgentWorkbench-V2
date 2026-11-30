import 'dart:convert';
import 'dart:io';

import 'app_paths.dart';

/// Frontend-side structured logging into the same seven JSONL files the
/// backend writes. `side: "ui"` tells the two processes apart; trace/session
/// ids join them.
class FrontendLog {
  FrontendLog._();

  static bool _ready = false;
  static final Map<String, RandomAccessFile> _files = {};

  static void init() {
    if (_ready) return;
    try {
      AppPaths.ensureDirs();
      for (final category in ['comm', 'process', 'agent', 'tool', 'perf', 'audit', 'crash']) {
        final file = File('${AppPaths.logsDir}/$category.log');
        if (!file.existsSync()) file.createSync(recursive: true);
        _files[category] = file.openSync(mode: FileMode.append);
      }
      _ready = true;
    } catch (_) {
      _ready = false;
    }
  }

  static void write(
    String category,
    String event, {
    String level = 'info',
    String? traceId,
    String? sessionId,
    String? taskId,
    String? turnId,
    Map<String, dynamic>? data,
  }) {
    if (!_ready) init();
    final handle = _files[category];
    if (handle == null) return;
    final record = <String, dynamic>{
      'ts': DateTime.now().toUtc().toIso8601String(),
      'side': 'ui',
      'cat': category,
      'event': event,
      'level': level,
      'pid': pid,
      'trace_id': traceId,
      'span_id': null,
      'session_id': sessionId,
      'task_id': taskId,
      'turn_id': turnId,
      ...?data,
    };
    try {
      handle.writeStringSync('${jsonEncode(record)}\n');
    } catch (_) {
      // Logging must never break the UI.
    }
  }

  static void crash(Object error, StackTrace stack, {String? lastPosition}) {
    write(
      'crash',
      'ui_crash',
      level: 'error',
      data: {
        'error': '$error',
        'stack': stack.toString().split('\n').take(40).join('\n'),
        'last_position': lastPosition,
      },
    );
  }

  static void close() {
    for (final handle in _files.values) {
      try {
        handle.closeSync();
      } catch (_) {}
    }
    _files.clear();
    _ready = false;
  }
}