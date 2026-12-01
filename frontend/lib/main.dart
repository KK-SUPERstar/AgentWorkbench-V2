import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:ui' as ui;

import 'package:material_ui/material_ui.dart';
import 'package:flutter/rendering.dart';

import 'core/api_client.dart';
import 'core/app_store.dart';
import 'core/backend_supervisor.dart';
import 'core/event_socket.dart';
import 'core/frontend_log.dart';
import 'ui/app_store_provider.dart';
import 'ui/font_scaler.dart';
import 'ui/shell.dart';
import 'ui/theme.dart';
import 'windows/session_window.dart';

/// Entry point of the secondary engine used by independent session windows
/// (B8-09). The runner starts it with `--session-id=`, `--port=` and `--token=`.
/// `@pragma('vm:entry-point')` keeps it alive through AOT tree shaking.
@pragma('vm:entry-point')
void sessionWindowMain(List<String> args) => runSessionWindow(args);

/// Diagnostic entrypoint: proves a second engine/window works without touching
/// the store or the backend (used to bisect native issues).
@pragma('vm:entry-point')
void minimalSessionMain(List<String> args) {
  runApp(const _MinimalSessionProbe());
}

class _MinimalSessionProbe extends StatelessWidget {
  const _MinimalSessionProbe();

  @override
  Widget build(BuildContext context) {
    return const Directionality(
      textDirection: TextDirection.ltr,
      child: ColoredBox(
        color: Color(0xFF101010),
        child: Center(
          child: Text('secondary engine probe',
              style: TextStyle(color: Color(0xFFD6FF3F), fontSize: 24)),
        ),
      ),
    );
  }
}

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
  runApp(AgentWorkbenchApp(
    initialPage: _argInt(args, '--page'),
    captureDir: _argValue(args, '--capture'),
    initialDialog: _argValue(args, '--dialog'),
    probe: _argValue(args, '--probe'),
    initialGroup: _argValue(args, '--group'),
  ));
  if (args.contains('--crash-test')) {
    // Acceptance hook: raises a real framework error so the crash pipeline
    // (FlutterError.onError → crash.log with stack + last action) is exercised.
    Timer(const Duration(seconds: 3), () {
      FlutterError.reportError(FlutterErrorDetails(
        exception: StateError('S6 crash probe: intentional error for crash-log acceptance'),
        stack: StackTrace.current,
        library: 's6_acceptance',
        context: ErrorDescription('crash capture probe'),
      ));
    });
  }
}

int _argInt(List<String> args, String flag) {
  final value = _argValue(args, flag);
  return int.tryParse(value ?? '') ?? 0;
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
  const AgentWorkbenchApp({
    super.key,
    this.initialPage = 0,
    this.captureDir,
    this.initialDialog,
    this.probe,
    this.initialGroup,
  });

  /// Test hook: launch directly on a page (`--page=1..5`) for per-page capture.
  final int initialPage;

  /// Test hook: render the live widget tree to PNG (`--capture=<dir>`). This
  /// reads back the real raster output instead of relying on screen capture,
  /// which is unavailable on headless/VM desktops.
  final String? captureDir;

  /// Test hook: open a dialog after the backend is ready (`--dialog=model`).
  final String? initialDialog;

  /// Test hook: run one interaction (`--probe=palette|inspector|lang|theme|sidebar`).
  final String? probe;

  /// Test hook: 直接选中某个群组（`--group=<group_id>`），用于群组详情页截图。
  /// 与 `--page=5 --capture=<dir>` 配套：先等群组列表加载，再选，再截图。
  final String? initialGroup;


  @override
  State<AgentWorkbenchApp> createState() => _AgentWorkbenchAppState();
}

class _AgentWorkbenchAppState extends State<AgentWorkbenchApp> {
  late final BackendSupervisor _supervisor = BackendSupervisor();
  late final AppStore _store = AppStore(supervisor: _supervisor);
  final _captureKey = GlobalKey();
  bool _captureStarted = false;
  late final AppLifecycleListener _lifecycle;
  Timer? _perfTimer;
  DateTime? _lastPerfTick;

@override
  void initState() {
    super.initState();
    _store.boot();
    if (widget.initialPage > 0) _store.setPage(widget.initialPage);
    if (widget.captureDir != null) {
      if (widget.initialGroup == null) {
        _store.addListener(_tryCapture);
        Timer(const Duration(seconds: 30), _tryCapture);
      } else {
        // 指定群组时：等列表加载 → 选中 → 再截图，避免截到空态/加载态。
        _captureInitialGroup();
      }
    }
    _lifecycle = AppLifecycleListener(
      onExitRequested: () async {
        // Frontend exit → ask the backend to stop and reap its subprocesses.
        await _store.shutdown();
        FrontendLog.write('process', 'ui_exit', data: {
          'backend_pid': _supervisor.backendPid,
        });
        return ui.AppExitResponse.exit;
      },
    );
    _startPerfSampling();
  }

  /// 轮询等待群组列表就绪 → 选中目标群组 → 留出渲染时间后触发一次截图。
  Future<void> _captureInitialGroup() async {
    final target = widget.initialGroup;
    if (target == null) return;
    for (var attempt = 0; attempt < 60; attempt++) {
      if (_store.groups.any((group) => group.id == target)) {
        await _store.selectGroup(target);
        await Future<void>.delayed(const Duration(seconds: 3));
        await _tryCapture();
        return;
      }
      await Future<void>.delayed(const Duration(milliseconds: 500));
    }
    // 群组没出现也要落一张图，避免验收时"没有产物"无法判断。
    await _tryCapture();
  }

  /// Samples Dart-side memory and event-loop lag into `perf.log` every 15s.
  void _startPerfSampling() {
    _lastPerfTick = DateTime.now();
    _perfTimer = Timer.periodic(const Duration(seconds: 15), (_) {
      final now = DateTime.now();
      final lagMs = now.difference(_lastPerfTick!).inMilliseconds;
      _lastPerfTick = now;
      FrontendLog.write('perf', 'ui_perf', data: {
        'rss_mb': (ProcessInfo.currentRss / (1024 * 1024)).toStringAsFixed(1),
        'max_rss_mb': (ProcessInfo.maxRss / (1024 * 1024)).toStringAsFixed(1),
        'event_loop_lag_ms': lagMs,
        'backend_pid': _supervisor.backendPid,
        'sessions': _store.sessions.length,
      });
    });
  }

  @override
  void dispose() {
    if (widget.captureDir != null) _store.removeListener(_tryCapture);
    _perfTimer?.cancel();
    _lifecycle.dispose();
    _store.dispose();
    super.dispose();
  }

  Future<void> _tryCapture() async {
    if (_captureStarted || widget.captureDir == null) return;
    if (_store.backendStatus != BackendStatus.ready) return;
    _captureStarted = true;
    // 详情弹层依赖"消息列表已加载 + 详情请求返回"，比普通页面慢，留更长的稳定期。
    await Future<void>.delayed(
      Duration(seconds: widget.probe == 'message-detail' ? 18 : 2),
    );
    String? error;
    try {
      final boundary = _captureKey.currentContext?.findRenderObject();
      if (boundary is! RenderRepaintBoundary) {
        error = 'no RepaintBoundary render object';
      } else {
        final image = await boundary.toImage(pixelRatio: 1.0);
        final data = await image.toByteData(format: ui.ImageByteFormat.png);
        if (data == null) {
          error = 'toByteData returned null';
        } else {
          final dir = Directory(widget.captureDir!);
          dir.createSync(recursive: true);
          final file = File('${dir.path}/page${widget.initialPage}.png');
          file.writeAsBytesSync(data.buffer.asUint8List());
          File('${dir.path}/page${widget.initialPage}.json').writeAsStringSync(jsonEncode({
            'page': widget.initialPage,
            'bytes': file.lengthSync(),
            'width': image.width,
            'height': image.height,
            'sessions': _store.sessions.length,
            'at': DateTime.now().toUtc().toIso8601String(),
          }));
        }
        image.dispose();
      }
    } catch (exception) {
      error = '$exception';
    }
    FrontendLog.write('process', 'ui_capture', data: {
      'page': widget.initialPage,
      'ok': error == null,
      'error': ?error,
    });
  }

  @override
  Widget build(BuildContext context) {
    // Store-driven: theme mode and language changes rebuild the whole tree,
    // which is the Flutter equivalent of the Qt "rebuild for theme" patch.
    return ListenableBuilder(
      listenable: _store,
      builder: (context, _) {
        final mode = _store.themeMode;
        final dark = mode == 'system'
            ? MediaQuery.platformBrightnessOf(context) == Brightness.dark
            : mode == 'dark';
        final colors = dark ? AppColors.dark : AppColors.light;
        return AppStoreProvider(
          store: _store,
          child: Palette(
            colors: colors,
            isDark: dark,
            child: RepaintBoundary(
              key: _captureKey,
              child: MaterialApp(
                title: 'AgentWorkbench',
                debugShowCheckedModeBanner: false,
                theme: AppTheme.build(colors, dark: dark),
                home: Shell(
                  store: _store,
                  isDark: dark,
                  onToggleTheme: () => _store.setThemeMode(dark ? 'light' : 'dark'),
                  initialDialog: widget.initialDialog,
                  probe: widget.probe,
                ),
                builder: applyGlobalTextScale,
              ),
            ),
          ),
        );
      },
    );
  }
}