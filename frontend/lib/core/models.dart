/// Typed views over backend JSON. Unknown fields are preserved so a backend
/// addition never crashes the shell.
class SessionModel {
  SessionModel({
    required this.id,
    required this.name,
    required this.status,
    required this.adapterType,
    this.workspacePath,
    this.modelDisplayName = '',
    this.agentId,
    this.permissions = const {},
    this.memoryEnabled = false,
    this.updatedAt,
    this.archived = false,
    this.sessionOverrides = const {},
  });

  final String id;
  final String name;
  final String status;
  final String adapterType;
  final String? workspacePath;
  final String modelDisplayName;
  final String? agentId;
  final Map<String, bool> permissions;
  final bool memoryEnabled;
  final String? updatedAt;
  final bool archived;
  final Map<String, dynamic> sessionOverrides;

  bool get isRunning => const {'running', 'queued', 'tool'}.contains(status);
  bool get needsAttention => const {'failed', 'paused'}.contains(status);

  static SessionModel fromJson(Map<String, dynamic> json) {
    final snapshot = (json['model_snapshot'] as Map?)?.cast<String, dynamic>() ?? const {};
    return SessionModel(
      id: json['id'] as String? ?? '',
      name: json['name'] as String? ?? '未命名会话',
      status: json['status'] as String? ?? 'idle',
      adapterType: json['adapter_type'] as String? ?? 'pydantic_ai',
      workspacePath: json['workspace_path'] as String?,
      modelDisplayName: snapshot['display_name'] as String? ?? snapshot['model_id'] as String? ?? '',
      agentId: json['agent_id'] as String?,
      permissions: ((json['permissions'] as Map?) ?? const {}).map(
        (key, value) => MapEntry(key.toString(), value == true),
      ),
      memoryEnabled: json['memory_enabled'] == true,
      updatedAt: json['updated_at'] as String?,
      archived: json['archived'] == true,
      sessionOverrides: ((json['session_overrides'] as Map?) ?? const {}).cast<String, dynamic>(),
    );
  }
}

class ModelConfig {
  ModelConfig({
    required this.id,
    required this.displayName,
    required this.provider,
    required this.modelId,
    this.baseUrl = '',
    this.enabled = true,
  });

  final String id;
  final String displayName;
  final String provider;
  final String modelId;
  final String baseUrl;
  final bool enabled;

  static ModelConfig fromJson(Map<String, dynamic> json) => ModelConfig(
        id: json['id'] as String? ?? '',
        displayName: json['display_name'] as String? ?? '',
        provider: json['provider'] as String? ?? '',
        modelId: json['model_id'] as String? ?? '',
        baseUrl: json['base_url'] as String? ?? '',
        enabled: json['enabled'] != false,
      );
}

class MessageModel {
  MessageModel({
    required this.id,
    required this.role,
    required this.kind,
    required this.content,
    this.turnId,
    this.createdAt,
    this.metadata = const {},
  });

  final String id;
  final String role;
  final String kind;
  final String content;
  final String? turnId;
  final String? createdAt;
  final Map<String, dynamic> metadata;

  bool get isUser => role == 'user';

  static MessageModel fromJson(Map<String, dynamic> json) => MessageModel(
        id: json['id'] as String? ?? '',
        role: json['role'] as String? ?? 'assistant',
        kind: json['kind'] as String? ?? 'text',
        content: json['content'] as String? ?? '',
        turnId: json['turn_id'] as String?,
        createdAt: json['created_at'] as String?,
        metadata: ((json['metadata'] as Map?) ?? const {}).cast<String, dynamic>(),
      );
}

class ToolCallModel {
  ToolCallModel({
    required this.id,
    required this.callId,
    required this.toolName,
    required this.status,
    this.args = const {},
    this.stdout,
    this.stderr,
    this.resultText,
    this.error,
    this.exitCode,
    this.durationMs,
    this.createdAt,
    this.finishedAt,
  });

  final String id;
  final String callId;
  final String toolName;
  final String status;
  final Map<String, dynamic> args;
  final String? stdout;
  final String? stderr;
  final String? resultText;
  final String? error;
  final int? exitCode;
  final int? durationMs;
  final String? createdAt;
  final String? finishedAt;

  static ToolCallModel fromJson(Map<String, dynamic> json) => ToolCallModel(
        id: json['id'] as String? ?? '',
        callId: json['call_id'] as String? ?? '',
        toolName: json['tool_name'] as String? ?? '',
        status: json['status'] as String? ?? 'running',
        args: ((json['args'] as Map?) ?? const {}).cast<String, dynamic>(),
        stdout: json['stdout'] as String?,
        stderr: json['stderr'] as String?,
        resultText: json['result_text'] as String?,
        error: json['error'] as String?,
        exitCode: json['exit_code'] as int?,
        durationMs: json['duration_ms'] as int?,
        createdAt: json['created_at'] as String?,
        finishedAt: json['finished_at'] as String?,
      );
}

class TaskModel {
  TaskModel({
    required this.id,
    required this.title,
    required this.status,
    this.goal = '',
    this.progress = const {},
    this.budget = const {},
    this.ownerSessionId,
    this.updatedAt,
  });

  final String id;
  final String title;
  final String status;
  final String goal;
  final Map<String, dynamic> progress;
  final Map<String, dynamic> budget;
  final String? ownerSessionId;
  final String? updatedAt;

  static TaskModel fromJson(Map<String, dynamic> json) => TaskModel(
        id: json['id'] as String? ?? '',
        title: json['title'] as String? ?? '',
        status: json['status'] as String? ?? 'draft',
        goal: json['goal'] as String? ?? '',
        progress: ((json['progress'] as Map?) ?? const {}).cast<String, dynamic>(),
        budget: ((json['budget'] as Map?) ?? const {}).cast<String, dynamic>(),
        ownerSessionId: json['owner_session_id'] as String?,
        updatedAt: json['updated_at'] as String?,
      );
}

class GroupMemberModel {
  GroupMemberModel({
    required this.sessionId,
    required this.role,
    required this.speakOrder,
    this.name = '',
    this.status = '',
    this.modelDisplayName = '',
    this.workspacePath,
  });

  final String sessionId;
  final String role;
  final int speakOrder;
  final String name;
  final String status;
  final String modelDisplayName;
  final String? workspacePath;

  static GroupMemberModel fromJson(Map<String, dynamic> json) => GroupMemberModel(
        sessionId: json['session_id'] as String? ?? '',
        role: json['role'] as String? ?? 'member',
        speakOrder: json['speak_order'] as int? ?? 0,
        name: json['name'] as String? ?? '',
        status: json['status'] as String? ?? '',
        modelDisplayName: json['model_display_name'] as String? ?? '',
        workspacePath: json['workspace_path'] as String?,
      );
}

class GroupModel {
  GroupModel({
    required this.id,
    required this.name,
    required this.status,
    this.objective = '',
    this.workspacePath,
    this.speakPolicy = 'round_robin',
    this.maxRounds = 0,
    this.autoRelay = true,
    this.collaborationId,
    this.taskId,
    this.endedReason,
    this.members = const [],
    this.progress = const {},
  });

  final String id;
  final String name;
  final String status;
  final String objective;
  final String? workspacePath;
  final String speakPolicy;
  final int maxRounds;
  final bool autoRelay;
  final String? collaborationId;
  final String? taskId;
  final String? endedReason;
  final List<GroupMemberModel> members;
  final Map<String, dynamic> progress;

  static GroupModel fromJson(Map<String, dynamic> json) => GroupModel(
        id: json['id'] as String? ?? '',
        name: json['name'] as String? ?? '',
        status: json['status'] as String? ?? 'active',
        objective: json['objective'] as String? ?? '',
        workspacePath: json['workspace_path'] as String?,
        speakPolicy: json['speak_policy'] as String? ?? 'round_robin',
        maxRounds: json['max_rounds'] as int? ?? 0,
        autoRelay: json['auto_relay'] as bool? ?? true,
        collaborationId: json['collaboration_id'] as String?,
        taskId: json['task_id'] as String?,
        endedReason: json['ended_reason'] as String?,
        members: ((json['members'] as List?) ?? const [])
            .map((e) => GroupMemberModel.fromJson(e as Map<String, dynamic>))
            .toList(),
        progress: ((json['progress'] as Map?) ?? const {}).cast<String, dynamic>(),
      );
}