import 'dart:convert';
import 'dart:io';

/// Filesystem and toolchain discovery for the desktop shell.
///
/// The backend keeps using `%LOCALAPPDATA%\AgentWorkbench` as its state root so
/// the Flutter UI sees the same sessions, memories and settings as the legacy
/// PySide6 build.
class AppPaths {
  AppPaths._();

  static String get localAppData {
    final env = Platform.environment;
    final value = env['LOCALAPPDATA'];
    if (value != null && value.isNotEmpty) return value;
    final home = env['USERPROFILE'] ?? env['HOME'] ?? Directory.current.path;
    return '$home\\AppData\\Local';
  }

  /// Root that owns `data/`, `logs/` and `runtime/`.
  static String get baseDir {
    final override = Platform.environment['AW_BASE_DIR'];
    if (override != null && override.isNotEmpty) return override;
    return '$localAppData\\AgentWorkbench';
  }

  static String get dataDir => '$baseDir\\data';
  static String get logsDir => '$baseDir\\logs';
  static String get runtimeDir => '$baseDir\\runtime';
  static String get handshakePath => '$runtimeDir\\backend.json';

  /// Repository root (contains `pyproject.toml` and `src/agent_workbench`).
  static String? findRepoRoot() {
    final explicit = Platform.environment['AW_REPO_ROOT'];
    if (explicit != null && explicit.isNotEmpty && Directory(explicit).existsSync()) {
      return explicit;
    }
    var dir = Directory.current;
    for (var i = 0; i < 8; i += 1) {
      if (File('${dir.path}\\pyproject.toml').existsSync() &&
          Directory('${dir.path}\\src\\agent_workbench').existsSync()) {
        return dir.path;
      }
      final parent = dir.parent;
      if (parent.path == dir.path) break;
      dir = parent;
    }
    final exeDir = File(Platform.resolvedExecutable).parent.path;
    for (final candidate in [exeDir, '$exeDir\\..\\..', '$exeDir\\..\\..\\..']) {
      if (File('$candidate\\pyproject.toml').existsSync()) {
        return Directory(candidate).absolute.path;
      }
    }
    return null;
  }

  static String? findPython(String? repoRoot) {
    final explicit = Platform.environment['AW_PYTHON'];
    if (explicit != null && explicit.isNotEmpty && File(explicit).existsSync()) {
      return explicit;
    }
    if (repoRoot != null) {
      final venv = '$repoRoot\\.venv\\Scripts\\python.exe';
      if (File(venv).existsSync()) return venv;
    }
    for (final name in ['python.exe', 'python']) {
      final result = Process.runSync('where', [name]);
      if (result.exitCode == 0) {
        final first = (result.stdout as String).split(RegExp(r'\r?\n')).first.trim();
        if (first.isNotEmpty) return first;
      }
    }
    return null;
  }

  static void ensureDirs() {
    for (final path in [dataDir, logsDir, runtimeDir]) {
      final dir = Directory(path);
      if (!dir.existsSync()) dir.createSync(recursive: true);
    }
  }

  /// Reads `{port, pid}` written by the backend once it listens.
  static Map<String, dynamic>? readHandshake() {
    final file = File(handshakePath);
    if (!file.existsSync()) return null;
    try {
      final decoded = jsonDecode(file.readAsStringSync());
      if (decoded is Map<String, dynamic> && decoded['port'] is int) {
        return decoded;
      }
    } catch (_) {
      return null;
    }
    return null;
  }

  static void clearHandshake() {
    final file = File(handshakePath);
    if (file.existsSync()) {
      try {
        file.deleteSync();
      } catch (_) {
        // Best effort: a stale file is ignored once the port check fails.
      }
    }
  }
}