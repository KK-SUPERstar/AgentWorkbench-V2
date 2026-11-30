import 'dart:convert';
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter/widgets.dart';

import 'core/api_client.dart';
import 'core/app_store.dart';
import 'core/backend_supervisor.dart';
import 'core/event_socket.dart';
import 'core/frontend_log.dart';
import 'ui/shell.dart';
import 'ui/theme.dart';

Future<void> main(List<String> args) async {
  WidgetsFlutterBinding.ensureInitialized();
  FrontendLog.init();
  FrontendLog.write('process', 'ui_start', data: {'args': args});
  FlutterError.onError = (details) {
    FlutterError.presentError(details);
    FrontendLog.crash(details.exception, details.stack ?? StackTrace.current,
        lastPosition: details.library ?? details.context?.toString());
  };
  ui.PlatformDispatcher.instance.onError = (error, stack) {
    FrontendLog.crash(error, stack, lastPosition: 'PlatformDispatcher');
    return false;
  };
  if (args.contains('--selftest')) {
    final code = await _selfTest(args);
    exit(code);
  }
  runApp(const AgentWorkbenchApp());
}

/// Headless lifecycle check used by `scripts/acceptance_ui_s2.ps1`.
/// Starts the real backend, calls REST + WS, shuts it down and reports JSON.
Future<int> _selfTest(List<String> args) async {
  final result = <String, dynamic>{'ok': false, 'checks': <String, dynamic>{}};
  final supervisor = BackendSupervisor();
  try {
    final ready = await supervisor.start();
    result['checks']['backend_ready'] = ready;
    if (!ready) {
      result['detail'] = supervisor.stderrTail.join('\n');
      stdout.writeln(jsonEncode(result));
      return 1;
    }
    result['checks']['port'] = supervisor.port;
    result['checks']['pid'] = supervisor.backendPid;
    final api = ApiClient(baseUrl: supervisor.baseUrl, token: supervisor.token);
    result['checks']['health'] = await api.health();
    final sessions = await api.sessions();
    result['checks']['sessions'] = sessions.length;

    final socket = EventSocket(port: supervisor.port, token: supervisor.token);
    socket.connect();
    await Future<void>.delayed(const Duration(seconds: 2));
    result['checks']['ws_connected'] = socket.state == SocketState.connected;
    await socket.close();

    final processLogs = await api.get('/system/logs/process', query: {'limit': 5});
    result['checks']['process_logs'] = processLogs is Map ? processLogs['total'] : 0;
    result['ok'] = result['checks']['backend_ready'] == true &&
        result['checks']['health'] == true &&
        result['checks']['ws_connected'] == true;
    await supervisor.shutdown();
    result['checks']['backend_stopped'] = supervisor.backendPid == null;
  } catch (error, stack) {
    result['error'] = '$error';
    result['stack'] = '$stack';
    await supervisor.shutdown();
  }
  final encoded = jsonEncode(result);
  stdout.writeln(encoded);
  // GUI-subsystem builds cannot always attach to a console; always persist.
  try {
final outIndex = _argValue(args, '--selftest-out');
    final file = File(outIndex ?? '${Directory.systemTemp.path}/aw_ui_selftest.json');
    file.parent.createSync(recursive: true);
    file.writeAsStringSync(encoded);
  } catch (error) {
    stderr.writeln('selftest write failed: $error');
  }
  return result['ok'] == true ? 0 : 1;
}

String? _argValue(List<String> args, String flag) {
  for (final arg in args) {
    if (arg.startsWith('$flag=')) return arg.substring(flag.length + 1);
  }
  return null;
}

class AgentWorkbenchApp extends StatefulWidget {
  const AgentWorkbenchApp({super.key});

  @override
  State<AgentWorkbenchApp> createState() => _AgentWorkbenchAppState();
}

class _AgentWorkbenchAppState extends State<AgentWorkbenchApp> {
  late final BackendSupervisor _supervisor = BackendSupervisor();
  late final AppStore _store = AppStore(supervisor: _supervisor);
  bool _dark = true;
  late final AppLifecycleListener _lifecycle;

  @override
  void initState() {
    super.initState();
    _store.boot();
    _lifecycle = AppLifecycleListener(
      onExitRequested: () async {
        // Frontend exit → ask the backend to stop and reap its subprocesses.
        await _store.shutdown();
        return ui.AppExitResponse.exit;
      },
    );
  }

  @override
  void dispose() {
    _lifecycle.dispose();
    _store.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final colors = _dark ? AppColors.dark : AppColors.light;
    return Palette(
      colors: colors,
      isDark: _dark,
      child: MaterialApp(
        title: 'AgentWorkbench',
        debugShowCheckedModeBanner: false,
        theme: AppTheme.build(colors, dark: _dark),
        home: Shell(
          store: _store,
          isDark: _dark,
          onToggleTheme: () => setState(() => _dark = !_dark),
        ),
        builder: (context, child) {
          // Lock text scaling: the Qt shell used a fixed 13px baseline.
          return MediaQuery(
            data: MediaQuery.of(context).copyWith(textScaler: const TextScaler.linear(1.0)),
            child: child ?? const SizedBox.shrink(),
          );
        },
      ),
    );
  }
}