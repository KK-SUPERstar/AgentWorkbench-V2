import 'package:flutter_test/flutter_test.dart';
import 'package:agent_workbench_ui/core/unified_message.dart';

void main() {
  group('UnifiedMessage DTO', () {
    test('fromRestRow 解析新后端字段', () {
      final msg = UnifiedMessage.fromRestRow({
        'id': 'msg_1',
        'conversation_type': 'group',
        'conversation_id': 'grp_1',
        'sender_id': 'agent_a',
        'sender_type': 'agent',
        'content': '任务完成',
        'source_session_id': 'sess_a',
        'source_turn_id': 'turn_1',
        'delivery_id': 'dlv_1',
        'causation_id': 'msg_0',
        'status': 'delivered',
        'sequence': 5,
        'created_at': '2026-12-02T10:00:00Z',
      });
      expect(msg.id, 'msg_1');
      expect(msg.conversationType, 'group');
      expect(msg.conversationId, 'grp_1');
      expect(msg.senderId, 'agent_a');
      expect(msg.senderType, 'agent');
      expect(msg.status, MessageStatus.delivered);
      expect(msg.sequence, 5);
      expect(msg.isGroup, isTrue);
      expect(msg.isUser, isFalse);
    });

    test('fromRestRow 兼容旧后端（字段缺失时 null-safe）', () {
      final msg = UnifiedMessage.fromRestRow({
        'id': 'msg_2',
        'role': 'user',
        'kind': 'text',
        'content': '你好',
        'created_at': '2026-12-02T10:00:00Z',
      });
      expect(msg.id, 'msg_2');
      expect(msg.conversationType, 'direct'); // 默认值
      expect(msg.conversationId, isNull);
      expect(msg.senderId, isNull);
      expect(msg.status, MessageStatus.unknown); // 旧后端无 status
      expect(msg.isUser, isTrue); // role='user' 兼容
      expect(msg.isGroup, isFalse);
    });

    test('fromEventFrame 解析 message.delivered 事件帧', () {
      final msg = UnifiedMessage.fromEventFrame({
        'type': 'event',
        'kind': 'message.delivered',
        'data': {
          'message_id': 'msg_3',
          'conversation_id': 'grp_1',
          'conversation_type': 'group',
          'content': '已投递',
          'status': 'delivered',
          'sequence': 10,
          'occurred_at': '2026-12-02T10:00:01Z',
        },
      });
      expect(msg, isNotNull);
      expect(msg!.id, 'msg_3');
      expect(msg.conversationType, 'group');
      expect(msg.status, MessageStatus.delivered);
      expect(msg.sequence, 10);
      expect(msg.occurredAt, '2026-12-02T10:00:01Z');
    });

    test('fromEventFrame 无 message_id 时返回 null', () {
      final msg = UnifiedMessage.fromEventFrame({
        'type': 'event',
        'kind': 'message.delivered',
        'data': {'content': '无 ID'},
      });
      expect(msg, isNull);
    });
  });

  group('MessageStatus', () {
    test('fromString 映射', () {
      expect(MessageStatus.fromString('delivered'), MessageStatus.delivered);
      expect(MessageStatus.fromString('delivery_failed'), MessageStatus.deliveryFailed);
      expect(MessageStatus.fromString('processing'), MessageStatus.processing);
      expect(MessageStatus.fromString('completed'), MessageStatus.completed);
      expect(MessageStatus.fromString('cancelled'), MessageStatus.cancelled);
      expect(MessageStatus.fromString('retrying'), MessageStatus.retrying);
      expect(MessageStatus.fromString('unknown_code'), MessageStatus.unknown);
      expect(MessageStatus.fromString(null), MessageStatus.unknown);
    });

    test('eventName 与文档事件名一致', () {
      expect(MessageStatus.delivered.eventName, 'message.delivered');
      expect(MessageStatus.deliveryFailed.eventName, 'message.delivery_failed');
      expect(MessageStatus.processing.eventName, 'message.processing');
      expect(MessageStatus.completed.eventName, 'message.completed');
      expect(MessageStatus.cancelled.eventName, 'message.cancelled');
    });

    test('label 中文标签', () {
      expect(MessageStatus.delivered.label, '已投递');
      expect(MessageStatus.deliveryFailed.label, '投递失败');
      expect(MessageStatus.processing.label, '处理中');
      expect(MessageStatus.completed.label, '已完成');
      expect(MessageStatus.cancelled.label, '已取消');
      expect(MessageStatus.retrying.label, '重试中');
    });

    test('tone 语义色映射', () {
      expect(MessageStatus.processing.tone, 'live');
      expect(MessageStatus.completed.tone, 'success');
      expect(MessageStatus.deliveryFailed.tone, 'error');
      expect(MessageStatus.retrying.tone, 'warning');
    });
  });
}
