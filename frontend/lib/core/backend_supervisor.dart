import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:math';

import 'package:http/http.dart' as http;

import 'app_paths.dart';
import 'frontend_log.dart';

enum BackendStatus { stopped, starting, ready, degraded, failed, stopping }

/// Owns the Python backend process: start, handshake, health, heartbeat and
/// safe shutdown (including the subprocess tree).
class BackendSupervisor {
  BackendSupervisor({
    this.onStatus,
    this.onLog,
    this.healthInterval = const Duration(seconds: 5),
    this.healthTimeout = const Duration(seconds: 3),
    this.maxMissedHeartbeats = 3,
  });

  void Function(BackendStatus status, {String? detail})? onStatus;
  void Function(String stream, String line)? onLog;
  final Duration healthInterval;
  final Duration healthTimeout;
  final int maxMissedHeartbeats;

  Process? _process;
  String _token = '';
  int _port = 0;
  BackendStatus _status = BackendStatus.stopped;
  Timer? _heartbeat;
  int _missed = 0;
  bool _shuttingDown = false;
  final List<String> _stderrTail = [];

  BackendStatus get status => _status;
  int get port => _port;
  String get token => _token;
  int? get backendPid => _process?.pid;
  List<String> get stderrTail => List.unmodifiable(_stderrTail);

  String get baseUrl => 'http://127.0.0.1:$_port';

  /// Launches the backend and waits until `/system/health` reports ready.
  Future<bool> start({Duration timeout = const Duration(seconds: 90)}) async {
    if (_process != null) return _status == BackendStatus.ready;
    _setStatus(BackendStatus.starting, detail: 'locating python');
    final repoRoot = AppPaths.findRepoRoot();
    final python = AppPaths.findPython(repoRoot);
    if (python == null) {
      _setStatus(BackendStatus.failed, detail: 'Python 解释器未找到（.venv\\Scripts\\python.exe）');
      return false;
    }
    AppPaths.ensureDirs();
    AppPaths.clearHandshake();
    _token = _newToken();

    final args = <String>[
      '-m',
      'agent_workbench.api.server',
      '--host',
      '127.0.0.1',
      '--port',
      '0',
      '--token',
      _token,
      '--parent-pid',
      pid.toString(),  // dart:io pid: the UI process is the parent
      '--handshake',
      AppPaths.handshakePath,
      '--log-dir',
      AppPaths.logsDir,
      '--data-dir',
      AppPaths.baseDir,
    ];
    try {
      _process = await Process.start(
        python,
        args,
        workingDirectory: repoRoot ?? Directory.current.path,
        environment: {
          'PYTHONUTF8': '1',
          'PYTHONIOENCODING': 'utf-8',
          // worktree 无独立 .venv：确保 import agent_workbench 解析到本树 src
          if (repoRoot != null) 'PYTHONPATH': '$repoRoot\\src',
        },
        includeParentEnvironment: true,
      );
    } catch (error) {
      _setStatus(BackendStatus.failed, detail: '无法启动后端：$error');
      return false;
    }
    FrontendLog.write('process', 'backend_spawn', data: {
      'backend_pid': _process!.pid,
      'parent_pid': pid,
      'log_dir': AppPaths.logsDir,
    });
    _process!.stdout.transform(utf8.decoder).listen((line) {
      if (line.trim().isEmpty) return;
      onLog?.call('stdout', line.trimRight());
    });
    _process!.stderr.transform(utf8.decoder).listen((line) {
      final trimmed = line.trimRight();
      if (trimmed.isEmpty) return;
      _stderrTail.add(trimmed);
      if (_stderrTail.length > 60) _stderrTail.removeAt(0);
      onLog?.call('stderr', trimmed);
    });
unawaited(_process!.exitCode.then((code) {
      FrontendLog.write('process', 'backend_exit', level: code == 0 ? 'info' : 'warn', data: {
        'backend_pid': _process?.pid,
        'code': code,
        'expected': _shuttingDown,
        'stderr_tail': _stderrTail.isEmpty ? null : _stderrTail.last,
      });
      _process = null;
      _heartbeat?.cancel();
      if (_shuttingDown) {
        _setStatus(BackendStatus.stopped, detail: 'backend exited ($code)');
      } else {
        _setStatus(BackendStatus.failed, detail: '后端进程退出，code=$code；${_stderrTail.isEmpty ? '' : _stderrTail.last}');
      }
    }));

    _setStatus(BackendStatus.starting, detail: 'waiting for handshake');
    final deadline = DateTime.now().add(timeout);
    while (DateTime.now().isBefore(deadline)) {
      final handshake = AppPaths.readHandshake();
      if (handshake != null) {
        _port = handshake['port'] as int;
        if (await _checkHealth()) {
          FrontendLog.write('process', 'backend_ready', data: {
            'backend_pid': handshake['pid'],
            'port': _port,
          });
          _setStatus(BackendStatus.ready, detail: 'pid=${handshake['pid']} port=$_port');
          _startHeartbeat();
          return true;
        }
      }
      await Future<void>.delayed(const Duration(milliseconds: 400));
    }
    _setStatus(BackendStatus.failed, detail: '后端在 ${timeout.inSeconds}s 内未就绪');
    return false;
  }

  Future<bool> _checkHealth() async {
    try {
      final response = await http
          .get(
            Uri.parse('$baseUrl/system/health'),
            headers: {'Authorization': 'Bearer $_token'},
          )
          .timeout(healthTimeout);
      if (response.statusCode != 200) return false;
      final body = jsonDecode(response.body);
      return body is Map && body['status'] == 'ready';
    } catch (_) {
      return false;
    }
  }

  void _startHeartbeat() {
    _heartbeat?.cancel();
    _missed = 0;
    _heartbeat = Timer.periodic(healthInterval, (_) async {
      if (_shuttingDown) return;
      final healthy = await _checkHealth();
      if (healthy) {
        _missed = 0;
        if (_status == BackendStatus.degraded) {
          _setStatus(BackendStatus.ready, detail: 'heartbeat recovered');
        }
        return;
      }
      _missed += 1;
      if (_missed >= maxMissedHeartbeats && _status != BackendStatus.failed) {
// Fault isolation: the UI stays alive and offers an explicit restart.
        FrontendLog.write('process', 'backend_degraded', level: 'warn', data: {
          'backend_pid': _process?.pid,
          'missed_heartbeats': _missed,
        });
        _setStatus(BackendStatus.degraded, detail: '心跳连续 $_missed 次失败');
      }
    });
  }

  /// Explicit recovery action exposed by the UI.
  Future<bool> restart() async {
    await shutdown();
    return start();
  }

  /// Graceful shutdown: HTTP request, wait, then kill the whole tree.
  Future<void> shutdown({Duration grace = const Duration(seconds: 12)}) async {
    final process = _process;
    _shuttingDown = true;
    _heartbeat?.cancel();
    _setStatus(BackendStatus.stopping, detail: 'requesting /system/shutdown');
    if (process == null) {
      _setStatus(BackendStatus.stopped);
      return;
    }
    if (_port > 0) {
      try {
        final client = HttpClient()
          ..connectionTimeout = const Duration(seconds: 3);
        final request = await client.postUrl(Uri.parse('$baseUrl/system/shutdown'));
        request.headers.add('Authorization', 'Bearer $_token');
        await request.close().timeout(const Duration(seconds: 4));
        client.close(force: true);
      } catch (_) {
        // The backend may already be gone; the exit wait below decides.
      }
    }
    try {
      await process.exitCode.timeout(grace);
    } on TimeoutException {
      _killTree(process.pid);
      try {
        await process.exitCode.timeout(const Duration(seconds: 5));
      } catch (_) {
        // Nothing else can be done; the pid is dead or unreachable.
      }
    }
AppPaths.clearHandshake();
    _process = null;
    FrontendLog.write('process', 'backend_stop', data: {'port': _port});
    _setStatus(BackendStatus.stopped, detail: 'shutdown complete');
  }

  void _killTree(int pid) {
    if (Platform.isWindows) {
      try {
        Process.runSync('taskkill', ['/PID', '$pid', '/T', '/F']);
      } catch (_) {
        // Fall through to a direct kill.
      }
    } else {
      try {
        Process.killPid(pid, ProcessSignal.sigkill);
      } catch (_) {}
    }
  }

  String _newToken() {
    final random = Random.secure();
    final bytes = List<int>.generate(32, (_) => random.nextInt(256));
    return base64Url.encode(bytes).replaceAll('=', '');
  }

  void _setStatus(BackendStatus next, {String? detail}) {
    _status = next;
    onStatus?.call(next, detail: detail);
  }
}

/// Front-end that attaches to a backend owned by another process.
///
/// The main window spawns and supervises the single Python backend; secondary
/// windows (B8-09) reuse it through the endpoint and token handed over by the
/// runner. Nothing here may spawn or shut the backend down: closing one window
/// must never take the shared service away from the others.
class AttachedBackendSupervisor extends BackendSupervisor {
  /// 直接复用父类的 `_port` / `_token`：另立同名字段会遮蔽基类状态，
  /// 让 `status` / `baseUrl` 读到两份真相。
  AttachedBackendSupervisor({required int port, required String token}) {
    _port = port;
    _token = token;
  }

  @override
  BackendStatus get status => BackendStatus.ready;

  @override
  int get port => _port;

  @override
  String get token => _token;

  @override
  String get baseUrl => 'http://127.0.0.1:$_port';

  @override
  Future<bool> start({Duration timeout = const Duration(seconds: 90)}) async {
    if (_port <= 0 || _token.isEmpty) {
      _setStatus(BackendStatus.failed, detail: '未收到后端端点');
      return false;
    }
    _setStatus(BackendStatus.ready, detail: 'attached');
    return true;
  }

  @override
  Future<bool> restart() async => start();

  @override
  Future<void> shutdown({Duration grace = const Duration(seconds: 12)}) async {
    // Detach only: the backend belongs to the main window.
  }
}