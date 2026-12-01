import 'dart:async';
import 'dart:io';

import 'package:material_ui/material_ui.dart';
import 'package:flutter/services.dart';

import '../core/app_paths.dart';
import '../core/app_store.dart';
import '../core/backend_supervisor.dart';
import '../core/frontend_log.dart';
import '../ui/pages/workbench_page.dart';
import '../ui/theme.dart';

/// Channel exposed by the Windows runner (`flutter_window.cpp`).
const MethodChannel windowChannel = MethodChannel('agent_workbench/windows');

/// True when the runner is built with independent windows enabled.
///
/// The Windows embedder faults when a second engine starts on this toolchain
/// (ISSUE-022), so the runner reports `false` and the UI hides the entry point.
Future<bool> sessionWindowsSupported() async {
  try {
    return await windowChannel.invokeMethod<bool>('supportsSessionWindows') ??
        false;
  } catch (_) {
    return false;
  }
}

/// Opens (or focuses) an independent chat window for [sessionId].
///
/// The runner starts a second Flutter engine running [sessionWindowMain] and
/// hands it the backend endpoint, so every window talks to the same Python
/// process without spawning another one.
Future<int> openIndependentSession({
  required String sessionId,
  required String title,
  required int port,
  required String token,
}) async {
  try {
    final windows = await windowChannel.invokeMethod<int>('openSession', {
      'session_id': sessionId,
      'title': title,
      'port': port,
      'token': token,
    });
    FrontendLog.write('ui', 'session_window_open', data: {
      'session_id': sessionId,
      'windows': windows,
    });
    return windows ?? 0;
  } catch (error) {
    FrontendLog.write('ui', 'session_window_open_failed', level: 'warn', data: {
      'session_id': sessionId,
      'error': '$error',
    });
    return 0;
  }
}

/// Closes the independent window bound to [sessionId], if any.
Future<void> closeIndependentSession(String sessionId) async {
  try {
    await windowChannel.invokeMethod<bool>('closeSession', {'session_id': sessionId});
  } catch (_) {
    // The window may already be gone; nothing to do.
  }
}

/// Test hook used by `scripts/acceptance_ui_s7d_window.py`: reports the ids of
/// the windows the runner currently owns.
Future<List<String>> listIndependentWindows() async {
  try {
    final ids = await windowChannel.invokeMethod<List<Object?>>('listSessions');
    return ids?.whereType<String>().toList() ?? const [];
  } catch (_) {
    return const [];
  }
}

// ---------------------------------------------------------------------------
// Second engine entrypoint
// ---------------------------------------------------------------------------

/// Entry point of the secondary engine. Declared in main.dart as
/// `sessionWindowMain` and kept by `@pragma('vm:entry-point')`.
void runSessionWindow(List<String> args) {
  WidgetsFlutterBinding.ensureInitialized();
  FrontendLog.init();
  FlutterError.onError = (details) {
    FlutterError.presentError(details);
    FrontendLog.crash(details.exception, details.stack ?? StackTrace.current,
        lastPosition: 'session_window');
  };
  runApp(SessionWindowApp(
    sessionId: _value(args, '--session-id') ?? '',
    port: int.tryParse(_value(args, '--port') ?? '') ?? 0,
    token: _value(args, '--token') ?? '',
  ));
}

String? _value(List<String> args, String flag) {
  final prefix = '$flag=';
  for (final arg in args) {
    if (arg.startsWith(prefix)) return arg.substring(prefix.length);
  }
  return null;
}

/// A window that hosts the workbench for exactly one session.
class SessionWindowApp extends StatefulWidget {
  const SessionWindowApp({
    super.key,
    required this.sessionId,
    required this.port,
    required this.token,
  });

  final String sessionId;
  final int port;
  final String token;

  @override
  State<SessionWindowApp> createState() => _SessionWindowAppState();
}

class _SessionWindowAppState extends State<SessionWindowApp> {
  late final AttachedBackendSupervisor _supervisor =
      AttachedBackendSupervisor(port: widget.port, token: widget.token);
  late final AppStore _store = AppStore(supervisor: _supervisor);
  bool _ready = false;
  String? _failure;

  @override
  void initState() {
    super.initState();
    _store.addListener(_onStore);
    unawaited(_boot());
  }

  Future<void> _boot() async {
    try {
      await _store.boot();
      if (widget.sessionId.isNotEmpty) {
        await _store.selectSession(widget.sessionId);
      }
      if (!mounted) return;
      setState(() => _ready = true);
      FrontendLog.write('ui', 'session_window_ready', data: {
        'session_id': widget.sessionId,
        'sessions': _store.sessions.length,
      });
      // Lets the acceptance script wait for a painted window instead of
      // guessing a delay.
      final file = File('${AppPaths.runtimeDir}\\window_ready.json');
      file.parent.createSync(recursive: true);
      file.writeAsStringSync(
          '{"ready":true,"session_id":"${widget.sessionId}","pid":$pid}');
    } catch (error, stack) {
      FrontendLog.crash(error, stack, lastPosition: 'session_window_boot');
      if (!mounted) return;
      setState(() => _failure = '$error');
    }
  }

  void _onStore() {
    if (mounted) setState(() {});
  }

  @override
  void dispose() {
    _store.removeListener(_onStore);
    unawaited(_store.shutdown());
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final dark = _store.themeMode != 'light';
    final colors = dark ? AppColors.dark : AppColors.light;
    return Palette(
      colors: colors,
      isDark: dark,
      child: MaterialApp(
        debugShowCheckedModeBanner: false,
        theme: AppTheme.build(colors, dark: dark),
        home: Scaffold(
          backgroundColor: colors.canvas,
          body: _body(colors),
        ),
      ),
    );
  }

  Widget _body(AppColors colors) {
    if (_failure != null) {
      return Center(
        child: Padding(
          padding: const EdgeInsets.all(32),
          child: Text(
            '独立窗口无法连接后端：$_failure',
            style: TextStyle(color: colors.danger, fontSize: 12),
          ),
        ),
      );
    }
    if (!_ready) {
      return Center(
        child: SizedBox(
          width: 22,
          height: 22,
          child: CircularProgressIndicator(strokeWidth: 2, color: colors.primary),
        ),
      );
    }
    return WorkbenchPage(store: _store);
  }
}
