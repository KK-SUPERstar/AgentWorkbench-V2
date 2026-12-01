/// 统一消息契约（Unified Message Contract）。
library;

/// 文档来源：ChatGPT 共享内容（主控冻结契约），定义 Direct / Group 共享的
/// 统一消息模型。前端只消费事件更新视图，不自行推断后端执行状态。
///
/// 设计原则：
/// - 后端字段逐步补齐时前端自动受益（null-safe 解析）。
/// - 旧字段（role/kind）继续兼容，新字段优先。
/// - Direct 会话 conversation_type='direct'，Group 会话 conversation_type='group'。

/// 消息状态（对应文档定义的 message.* 事件终态）。
enum MessageStatus {
  delivered,     // message.delivered
  deliveryFailed, // message.delivery_failed
  acknowledged,  // message.acknowledged
  processing,   // message.processing
  completed,    // message.completed
  cancelled,    // message.cancelled
  retrying,     // message.retrying
  created,      // message.created（初始态）
  unknown;

  static MessageStatus fromString(String? raw) {
    if (raw == null || raw.isEmpty) return MessageStatus.unknown;
    return switch (raw) {
      'delivered' => MessageStatus.delivered,
      'delivery_failed' => MessageStatus.deliveryFailed,
      // 后端投递失败用的是裸 'failed'（deliveries.status），漏掉会落 unknown，
      // 前端就永远显示不出"投递失败"。
      'failed' => MessageStatus.deliveryFailed,
      'acknowledged' => MessageStatus.acknowledged,
      'processing' => MessageStatus.processing,
      'completed' => MessageStatus.completed,
      'cancelled' => MessageStatus.cancelled,
      'retrying' => MessageStatus.retrying,
      'created' => MessageStatus.created,
      _ => MessageStatus.unknown,
    };
  }

  /// 文档事件名（message.{status}）。
  String get eventName => switch (this) {
    MessageStatus.delivered => 'message.delivered',
    MessageStatus.deliveryFailed => 'message.delivery_failed',
    MessageStatus.acknowledged => 'message.acknowledged',
    MessageStatus.processing => 'message.processing',
    MessageStatus.completed => 'message.completed',
    MessageStatus.cancelled => 'message.cancelled',
    MessageStatus.retrying => 'message.retrying',
    MessageStatus.created => 'message.created',
    MessageStatus.unknown => 'message.unknown',
  };

  /// 界面中文标签。
  String get label => switch (this) {
    MessageStatus.delivered => '已投递',
    MessageStatus.deliveryFailed => '投递失败',
    MessageStatus.acknowledged => '已确认',
    MessageStatus.processing => '处理中',
    MessageStatus.completed => '已完成',
    MessageStatus.cancelled => '已取消',
    MessageStatus.retrying => '重试中',
    MessageStatus.created => '新建',
    MessageStatus.unknown => '未知',
  };

  /// 状态圆点色（语义色：processing=活跃、completed=成功、failed=危险）。
  String get tone => switch (this) {
    MessageStatus.processing => 'live',
    MessageStatus.completed => 'success',
    MessageStatus.delivered => 'info',
    MessageStatus.acknowledged => 'info',
    MessageStatus.deliveryFailed => 'error',
    MessageStatus.cancelled => 'idle',
    MessageStatus.retrying => 'warning',
    MessageStatus.created => 'idle',
    MessageStatus.unknown => 'idle',
  };
}

/// 统一消息 DTO（Direct / Group 共享）。
///
/// 文档 §2 定义的完整字段集。后端逐步补齐时 null-safe 解析：
/// - 旧后端：只有 id/role/kind/content/created_at → 新字段全 null
/// - 新后端：补齐后 conversation_type/sender_id/status 等可用
class UnifiedMessage {
  UnifiedMessage({
    required this.id,
    required this.content,
    this.conversationType = 'direct',
    this.conversationId,
    this.senderId,
    this.senderType = 'agent',
    this.sourceSessionId,
    this.sourceTurnId,
    this.deliveryId,
    this.causationId,
    this.status = MessageStatus.created,
    this.sequence = 0,
    this.createdAt,
    this.occurredAt,
    this.metadata = const {},
    // 旧字段兼容（后端过渡期）
    this.role = 'assistant',
    this.kind = 'text',
  });

  /// 消息唯一 ID（文档：message_id）。
  final String id;

  /// 消息内容（文档：content）。
  final String content;

  /// 会话类型：'direct'（单会话）或 'group'（群组）。
  final String conversationType;

  /// 会话 ID（文档：conversation_id）。direct = session_id，group = group_id。
  final String? conversationId;

  /// 发送者 ID（文档：sender_id）。
  final String? senderId;

  /// 发送者类型：'user' 或 'agent'（文档：sender_type）。
  final String? senderType;

  /// 来源会话 ID（文档：source_session_id）。
  final String? sourceSessionId;

  /// 来源轮次 ID（文档：source_turn_id）。
  final String? sourceTurnId;

  /// 投递 ID（文档：delivery_id，可为空——不是每条消息都需投递）。
  final String? deliveryId;

  /// 因果关联 ID（文档：causation_id）。
  final String? causationId;

  /// 消息状态（文档：status）。
  final MessageStatus status;

  /// 事件序号（文档：sequence，前端去重键）。
  final int sequence;

  /// 创建时间（文档：created_at）。
  final String? createdAt;

  /// 事件发生时间（文档：occurred_at，事件帧携带）。
  final String? occurredAt;

  /// 元数据（工具调用/文件变更等附加信息）。
  final Map<String, dynamic> metadata;

  // ---- 旧字段兼容（后端过渡期保留） ----
  final String role;
  final String kind;

  bool get isUser => role == 'user' || senderType == 'user';
  bool get isGroup => conversationType == 'group';

  /// 文档事件帧最小载荷：conversation_id + message_id + sequence + occurred_at。
  static UnifiedMessage? fromEventFrame(Map<String, dynamic> frame) {
    final data = frame['data'] as Map<String, dynamic>?;
    if (data == null) return null;
    final msgId = data['message_id'] as String? ?? data['id'] as String?;
    if (msgId == null || msgId.isEmpty) return null;
    return UnifiedMessage(
      id: msgId,
      content: data['content'] as String? ?? '',
      conversationType: data['conversation_type'] as String? ?? 'direct',
      conversationId: data['conversation_id'] as String?,
      senderId: data['sender_id'] as String?,
      senderType: data['sender_type'] as String?,
      sourceSessionId: data['source_session_id'] as String?,
      sourceTurnId: data['source_turn_id'] as String?,
      deliveryId: data['delivery_id'] as String?,
      causationId: data['causation_id'] as String?,
      status: MessageStatus.fromString(data['status'] as String?),
      sequence: data['sequence'] as int? ?? 0,
      createdAt: data['created_at'] as String?,
      occurredAt: data['occurred_at'] as String? ?? data['created_at'] as String?,
      metadata: ((data['metadata'] as Map?) ?? const {}).cast<String, dynamic>(),
      role: data['role'] as String? ?? 'assistant',
      kind: data['kind'] as String? ?? 'text',
    );
  }

  /// 从 REST 消息行解析（兼容旧后端 + 新后端）。
  static UnifiedMessage fromRestRow(Map<String, dynamic> json) => UnifiedMessage(
        id: json['id'] as String? ?? json['message_id'] as String? ?? '',
        content: json['content'] as String? ?? '',
        conversationType: json['conversation_type'] as String? ?? 'direct',
        conversationId: json['conversation_id'] as String?,
        senderId: json['sender_id'] as String?,
        senderType: json['sender_type'] as String?,
        sourceSessionId: json['source_session_id'] as String?,
        sourceTurnId: json['source_turn_id'] as String?,
        deliveryId: json['delivery_id'] as String?,
        causationId: json['causation_id'] as String?,
        status: MessageStatus.fromString(json['status'] as String?),
        sequence: json['sequence'] as int? ?? 0,
        createdAt: json['created_at'] as String?,
        metadata: ((json['metadata'] as Map?) ?? const {}).cast<String, dynamic>(),
        role: json['role'] as String? ?? 'assistant',
        kind: json['kind'] as String? ?? 'text',
      );
}

/// 消息状态时间线条目（用于 UI 状态展示）。
class MessageStatusEvent {
  MessageStatusEvent({
    required this.messageId,
    required this.status,
    this.conversationId,
    this.sequence = 0,
    this.occurredAt,
  });

  final String messageId;
  final MessageStatus status;
  final String? conversationId;
  final int sequence;
  final String? occurredAt;
}
