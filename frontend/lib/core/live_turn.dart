/// Ephemeral state for the turn currently streaming in a session.
/// Persisted history always comes from REST; this is only the live overlay.
class LiveTool {
  LiveTool({
    required this.callId,
    required this.name,
    this.args = const {},
    this.status = 'running',
    this.resultText,
    this.error,
    this.durationMs,
    this.stdout,
  });

  final String callId;
  final String name;
  final Map<String, dynamic> args;
  String status;
  String? resultText;
  String? error;
  int? durationMs;
  String? stdout;

  bool get failed =>
      const {'failed', 'denied', 'timeout', 'error'}.contains(status) || (error != null && error!.isNotEmpty);

  /// Backend uses several success words (`success`, `completed`, `done`).
  /// Anything that is no longer running counts as finished, which keeps the
  /// status bar from sticking on "工具执行中" after a successful call.
  bool get finished => !const {'running', 'pending', 'queued'}.contains(status);
}

class LiveTurn {
  LiveTurn({required this.sessionId, this.running = false, this.status = 'idle', this.turnId}) : startedAt = DateTime.now();

  final String sessionId;
  String? turnId;
  String text = '';
  final List<LiveTool> tools = [];
  bool running;
  String status;
  DateTime startedAt;
  String? lastEvent;

  void reset({String? turnId}) {
    this.turnId = turnId;
    text = '';
    tools.clear();
    running = true;
    status = 'running';
    startedAt = DateTime.now();
  }

  LiveTool upsertTool(Map<String, dynamic> raw) {
    final callId = raw['call_id'] as String? ?? raw['id'] as String? ?? '';
    final tool = LiveTool(
      callId: callId,
      name: raw['tool_name'] as String? ?? 'unknown',
      args: ((raw['args'] as Map?) ?? const {}).cast<String, dynamic>(),
      status: raw['status'] as String? ?? 'running',
      resultText: raw['result_text'] as String?,
      error: raw['error'] as String?,
      durationMs: raw['duration_ms'] as int?,
      stdout: raw['stdout'] as String?,
    );
    final index = tools.indexWhere((t) => t.callId == callId);
    if (index >= 0) {
      tools[index] = tool;
    } else {
      tools.add(tool);
    }
    return tool;
  }

  int get elapsedSeconds => DateTime.now().difference(startedAt).inSeconds;
}