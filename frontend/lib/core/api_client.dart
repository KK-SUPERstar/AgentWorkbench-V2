import 'dart:async';
import 'dart:convert';
import 'dart:math';

import 'package:http/http.dart' as http;

import 'frontend_log.dart';
import 'models.dart';

/// Raised for any non-2xx REST response; `traceId` matches the backend log line.
class ApiException implements Exception {
  ApiException(this.status, this.code, this.message, this.traceId);

  final int status;
  final String code;
  final String message;
  final String? traceId;

  @override
  String toString() => 'ApiException($status $code): $message (trace=$traceId)';
}

/// REST client for the local backend. Every call carries the bearer token and a
/// fresh trace id so frontend and backend log lines join on one identifier.
class ApiClient {
  ApiClient({
    required this.baseUrl,
    required this.token,
    this.clientFactory,
  });

  final String baseUrl;
  final String token;

  /// 测试可以注入 `MockClient`：请求仍走完整的 URL 拼接、头、解码与错误分支，
  /// 只是不真的开 socket。生产路径保持 `http.Client()`。
  final http.Client Function()? clientFactory;

  final _random = Random.secure();

  String? lastTraceId;

  String newTraceId() {
    final bytes = List<int>.generate(8, (_) => _random.nextInt(256));
    return 'tr_${bytes.map((b) => b.toRadixString(16).padLeft(2, '0')).join()}';
  }

  Uri _uri(String path, [Map<String, dynamic>? query]) {
    final uri = Uri.parse('$baseUrl$path');
    if (query == null || query.isEmpty) return uri;
    final cleaned = <String, String>{};
    query.forEach((key, value) {
      if (value != null) cleaned[key] = value.toString();
    });
    return uri.replace(queryParameters: {...uri.queryParameters, ...cleaned});
  }

  Future<dynamic> request(
    String method,
    String path, {
    Map<String, dynamic>? query,
    Object? body,
    Duration timeout = const Duration(seconds: 30),
  }) async {
    final traceId = newTraceId();
    lastTraceId = traceId;
    final headers = <String, String>{
      'Authorization': 'Bearer $token',
      'X-Trace-Id': traceId,
      'Accept': 'application/json',
    };
    String? payload;
    if (body != null) {
      headers['Content-Type'] = 'application/json';
      payload = jsonEncode(body);
    }
final stopwatch = Stopwatch()..start();
    FrontendLog.write('comm', 'http_request', traceId: traceId, data: {
      'method': method,
      'path': path,
    });
    final client = clientFactory?.call() ?? http.Client();
    try {
      final request = http.Request(method, _uri(path, query))..headers.addAll(headers);
      if (payload != null) request.body = payload;
      final streamed = await client.send(request).timeout(timeout);
      final response = await http.Response.fromStream(streamed);
      lastTraceId = response.headers['x-trace-id'] ?? traceId;
      final decoded = response.body.isEmpty ? null : jsonDecode(utf8.decode(response.bodyBytes));
      FrontendLog.write('comm', 'http_response', traceId: lastTraceId, data: {
        'method': method,
        'path': path,
        'status': response.statusCode,
        'duration_ms': stopwatch.elapsedMilliseconds,
      });
      if (response.statusCode >= 400) {
        final error = decoded is Map && decoded['error'] is Map
            ? (decoded['error'] as Map).cast<String, dynamic>()
            : const <String, dynamic>{};
        FrontendLog.write('comm', 'http_error', level: 'warn', traceId: lastTraceId, data: {
          'method': method,
          'path': path,
          'status': response.statusCode,
          'code': error['code'],
          'message': error['message'],
        });
        throw ApiException(
          response.statusCode,
          error['code'] as String? ?? 'http_${response.statusCode}',
          error['message'] as String? ?? response.body,
          error['trace_id'] as String? ?? lastTraceId,
        );
      }
      return decoded;
    } on TimeoutException catch (error) {
      FrontendLog.write('comm', 'http_timeout', level: 'warn', traceId: traceId, data: {
        'method': method,
        'path': path,
        'timeout_ms': timeout.inMilliseconds,
        'error': '$error',
      });
      rethrow;
    } catch (error) {
      if (error is! ApiException) {
        FrontendLog.write('comm', 'http_error', level: 'warn', traceId: traceId, data: {
          'method': method,
          'path': path,
          'error': '$error',
        });
      }
      rethrow;
    } finally {
      client.close();
    }
  }

  Future<dynamic> get(String path, {Map<String, dynamic>? query, Duration? timeout}) =>
      request('GET', path, query: query, timeout: timeout ?? const Duration(seconds: 30));

  Future<dynamic> post(String path, {Object? body, Map<String, dynamic>? query, Duration? timeout}) =>
      request('POST', path, body: body, query: query, timeout: timeout ?? const Duration(seconds: 60));

  Future<dynamic> patch(String path, {Object? body}) => request('PATCH', path, body: body);

  Future<dynamic> put(String path, {Object? body}) => request('PUT', path, body: body);

  Future<dynamic> delete(String path, {Map<String, dynamic>? query}) =>
      request('DELETE', path, query: query);

  // ---- typed helpers --------------------------------------------------
  Future<bool> health() async {
    try {
      final data = await get('/system/health', timeout: const Duration(seconds: 5));
      return data is Map && data['status'] == 'ready';
    } catch (_) {
      return false;
    }
  }

  Future<List<SessionModel>> sessions({bool includeArchived = false, String search = ''}) async {
    final data = await get('/sessions', query: {
      'include_archived': includeArchived,
      'search': search,
    });
    return _items(data).map(SessionModel.fromJson).toList();
  }

  Future<SessionModel> session(String id) async =>
      SessionModel.fromJson(_map(await get('/sessions/$id')));

  /// 会话可变字段的统一入口（名称、记忆开关、系统提示词、权限覆盖）。
  /// 后端 `SessionPatch` 用 `exclude_unset`，所以只传真正要改的键。
  Future<Map<String, dynamic>> updateSession(String id, Map<String, dynamic> changes) async =>
      _map(await patch('/sessions/$id', body: changes));

  Future<Map<String, dynamic>> sessionPermissions(String id) async =>
      _map(await get('/sessions/$id/permissions'));

  Future<void> unarchiveSession(String id, {bool restoreSubscriptions = false}) async {
    await post('/sessions/$id/unarchive', query: {'restore_subscriptions': restoreSubscriptions});
  }

  /// 会话到监督器的绑定关系；未绑定时 `supervisor` 为 null。
  Future<Map<String, dynamic>> supervisorForSession(String sessionId) async =>
      _map(await get('/supervisors/sessions/$sessionId/supervisor'));

  /// 单个监督器自己的告警，与全局 `/supervisors/alerts/all` 不是一回事。
  Future<List<Map<String, dynamic>>> supervisorAlerts(String id, {int limit = 100}) async =>
      _items(await get('/supervisors/$id/alerts', query: {'limit': limit}));

  /// 该会话作为成员在各协作里的最新信号（含投递积压与 stale 标记）。
  Future<List<Map<String, dynamic>>> sessionSignals(String id) async =>
      _items(await get('/sessions/$id/signals'));

  /// 按 trace id 反查跨分类日志，用于从错误卡片回跳。
  Future<Map<String, dynamic>> traceLogs(String traceId, {int limit = 200}) async =>
      _map(await get('/system/logs/trace/$traceId', query: {'limit': limit}));

  Future<Map<String, dynamic>> sessionContext(String id) async =>
      _map(await get('/sessions/$id/context'));

  /// 真实运行指标（轮次/步数/Token/缓存；tok/s 与上下文占用率后端未暴露 → null）。
  Future<Map<String, dynamic>> sessionMetrics(String id) async =>
      _map(await get('/sessions/$id/metrics'));

  Future<List<MessageModel>> messages(
    String id, {
    int limit = 500,
    String? before,
    bool tail = false,
  }) async {
    final query = <String, Object?>{'limit': limit};
    if (before != null && before.isNotEmpty) query['before'] = before;
    if (tail) query['tail'] = true;
    final data = await get('/sessions/$id/messages', query: query);
    return _items(data).map(MessageModel.fromJson).toList();
  }

  /// 统一消息：按 conversation_id 发送（Direct 为 `direct:<session_id>`）。
  Future<Map<String, dynamic>> sendUnifiedMessage(
    String conversationId,
    String content, {
    String? senderSessionId,
    String? clientMessageId,
  }) async {
    final data = await post('/conversations/$conversationId/messages', body: {
      'content': content,
      'sender_session_id': ?senderSessionId,
      'client_message_id': ?clientMessageId,
    });
    return _map(data);
  }

  /// 统一消息：按 conversation_id 拉一页（cursor 为上一页返回的 next_before）。
  Future<Map<String, dynamic>> unifiedMessages(
    String conversationId, {
    int limit = 50,
    int? before,
  }) async {
    final data = await get(
      '/conversations/$conversationId/messages',
      query: {'limit': limit, 'before': ?before},
    );
    return _map(data);
  }

  /// 统一消息详情（含关联投递）。
  Future<Map<String, dynamic>> messageDetail(String messageId) async =>
      _map(await get('/messages/$messageId'));

  /// 某条消息的投递列表。
  Future<List<Map<String, dynamic>>> messageDeliveries(String messageId) async =>
      _items(await get('/messages/$messageId/deliveries'));

  /// 重试某条消息下失败/不确定的投递。
  Future<Map<String, dynamic>> retryMessage(String messageId) async =>
      _map(await post('/messages/$messageId/retry'));

  Future<List<ToolCallModel>> toolCalls(String id) async {
    final data = await get('/sessions/$id/tool-calls');
    return _items(data).map(ToolCallModel.fromJson).toList();
  }

  /// 执行事件的历史回放。页面重开时 WebSocket 累积的流已经丢了，只能靠这个接口补。
  Future<List<Map<String, dynamic>>> sessionEvents(String id, {String? kind, int limit = 200}) async =>
      _items(await get('/sessions/$id/events', query: {'kind': kind, 'limit': limit}));

  /// Runtime 里还没被消费的投递数。和「正在执行」不是一回事。
  Future<int> sessionPending(String id) async {
    final data = _map(await get('/sessions/$id/pending'));
    final value = data['pending'];
    return value is num ? value.toInt() : 0;
  }

  /// 该会话按时间倒序的失败轮次，`latest` 是最近一条。
  Future<Map<String, dynamic>> sessionErrors(String id, {int limit = 50}) async =>
      _map(await get('/sessions/$id/errors', query: {'limit': limit}));

  Future<void> sendMessage(String id, String text) =>
      post('/sessions/$id/messages', body: {'text': text});

  Future<bool> stopSession(String id) async {
    final data = _map(await post('/sessions/$id/stop'));
    return data['accepted'] == true;
  }

  Future<List<TaskModel>> tasks({String? status}) async {
    final data = await get('/tasks', query: {'status': status});
    return _items(data).map(TaskModel.fromJson).toList();
  }

  // ---- S4: topology, tasks, supervision, memory, settings --------------
  Future<List<Map<String, dynamic>>> collaborations({String? sessionId}) async =>
      _items(await get('/collaborations', query: {'session_id': sessionId}));

  Future<List<Map<String, dynamic>>> collaborationEdges(String collaborationId) async =>
      _items(await get('/collaborations/$collaborationId/edges'));

  /// 正常完结：协作 ended、关联任务 completed、未投递投递被取消。
  /// 与 `stop` 的区别是它会把结果收尾，而不只是切断消息流。
  Future<Map<String, dynamic>> finishCollaboration(String id, {String reason = ''}) async =>
      _map(await post('/collaborations/$id/finish', query: {'reason': reason}));

  /// 该会话参与的协作（含已结束），用于「这个会话卷进了哪些协作」的核对。
  Future<List<Map<String, dynamic>>> sessionCollaborations(String sessionId) async =>
      _items(await get('/sessions/$sessionId/collaborations'));

  Future<Map<String, dynamic>> setting(String key) async => _map(await get('/settings/$key'));

  Future<void> setSetting(String key, String value) =>
      put('/settings/$key', body: {'value': value});

  Future<Map<String, dynamic>> taskBudget(String id) async => _map(await get('/tasks/$id/budget'));

  /// 单任务完整实体：列表接口不返回 `constraints` / `acceptance` / 起止时间。
  Future<Map<String, dynamic>> task(String id) async => _map(await get('/tasks/$id'));

  /// 参与该任务的会话 id（按加入顺序）。
  Future<List<String>> taskSessions(String id) async {
    final data = await get('/tasks/$id/sessions');
    final raw = data is Map ? data['items'] : null;
    if (raw is! List) return const [];
    return raw.map((item) => '$item').toList();
  }

  /// 真实 turn / token / 模型调用聚合，不是前端估算。
  Future<Map<String, dynamic>> taskUsage(String id) async => _map(await get('/tasks/$id/usage'));

  Future<List<Map<String, dynamic>>> taskTurns(String id) async => _items(await get('/tasks/$id/turns'));

  Future<List<Map<String, dynamic>>> taskDeliveries(String id) async =>
      _items(await get('/tasks/$id/deliveries'));

  Future<List<Map<String, dynamic>>> taskBudgetEvents(String id) async =>
      _items(await get('/tasks/$id/budget-events'));

  Future<List<Map<String, dynamic>>> tasksNeedingRecovery() async => _items(await get('/tasks-recovery'));

  Future<List<Map<String, dynamic>>> uncertainDeliveries() async => _items(await get('/recovery/uncertain'));

  Future<List<Map<String, dynamic>>> recoveryActions(String deliveryId) async =>
      _items(await get('/recovery/$deliveryId/actions'));

  /// 已记录的外部副作用。裁决重投前必须先看这张表：它决定了重投会不会重复写文件/发请求。
  Future<List<Map<String, dynamic>>> recoveryEffects(String deliveryId) async =>
      _items(await get('/recovery/$deliveryId/effects'));

  Future<List<Map<String, dynamic>>> pendingVerifications() async =>
      _items(await get('/verifications/pending'));

  Future<Map<String, dynamic>> guardSettings() async => _map(await get('/harness/guard/settings'));

  Future<Map<String, dynamic>> updateGuardSettings(Map<String, dynamic> changes) async =>
      _map(await patch('/harness/guard/settings', body: changes));

  Future<List<Map<String, dynamic>>> guardEvents({int limit = 50}) async =>
      _items(await get('/harness/guard/events', query: {'limit': limit}));

  /// Registered tools and external sources. `executable` is per-row: a source
  /// can be registered and still not runnable.
  Future<Map<String, dynamic>> harnessTools() async => _map(await get('/harness/tools'));

  Future<Map<String, dynamic>> harnessIndex(String sessionId) async =>
      _map(await get('/harness/index/$sessionId'));

  // ---- agents / web accounts -------------------------------------------
  /// 单条 Agent 最新实体。列表接口按需带上归档项，但时间戳只有在详情里才稳定。
  Future<Map<String, dynamic>> agent(String id) async => _map(await get('/agents/$id'));

  /// 归档与取消归档是两个不同路由，拆开写而不是拼一个三元字符串：
  /// 拼出来的路径静态解析不出，前后端对齐门禁就看不见它。
  Future<void> archiveAgent(String id) => post('/agents/$id/archive');

  Future<void> unarchiveAgent(String id) => post('/agents/$id/unarchive');

  /// 该 Web 账号是否正被某个会话占用。创建会话前用它提前提示，而不是等后端拒绝。
  Future<bool> webAccountBusy(String id) async {
    final data = _map(await get('/web-accounts/$id/busy'));
    return data['busy'] == true;
  }

  Future<List<Map<String, dynamic>>> memorySpaces({String? kind}) async =>
      _items(await get('/memory/spaces', query: {'kind': kind}));

  Future<List<Map<String, dynamic>>> memoryEntries(
    String spaceId, {
    bool includeDeleted = true,
    String? query,
    int limit = 200,
  }) async =>
      _items(await get('/memory/entries', query: {
        'space_id': spaceId,
        'include_deleted': includeDeleted,
        'query': query,
        'limit': limit,
      }));

  Future<List<Map<String, dynamic>>> memoryGrants({bool includeRevoked = true}) async =>
      _items(await get('/memory/grants', query: {'include_revoked': includeRevoked}));

  Future<List<Map<String, dynamic>>> models({bool enabledOnly = false}) async {
    final data = await get('/models', query: {'enabled_only': enabledOnly});
    return _items(data);
  }

  Future<List<Map<String, dynamic>>> agents({bool includeArchived = false}) async {
    final data = await get('/agents', query: {'include_archived': includeArchived});
    return _items(data);
  }

  Future<Map<String, dynamic>> logs(String category, {int limit = 200}) async =>
      _map(await get('/system/logs/$category', query: {'limit': limit}));

  Future<Map<String, dynamic>> trace(String traceId) async =>
      _map(await get('/system/logs/trace/$traceId'));

  // ---- 多 Agent 群组 ----------------------------------------------------
  Future<List<GroupModel>> groups({String? status}) async {
    final data = await get('/groups', query: {'status': status});
    final items = _items(data);
    return items.map((e) => GroupModel.fromJson(e.cast<String, dynamic>())).toList();
  }

  Future<Map<String, dynamic>> group(String id) async => _map(await get('/groups/$id'));

  Future<Map<String, dynamic>> createGroup(Map<String, dynamic> body) async =>
      _map(await post('/groups', body: body));

  Future<Map<String, dynamic>> updateGroup(String id, Map<String, dynamic> body) async =>
      _map(await patch('/groups/$id', body: body));

  Future<void> archiveGroup(String id) => post('/groups/$id/archive');

  Future<void> deleteGroup(String id) => delete('/groups/$id');

  Future<Map<String, dynamic>> addGroupMember(String id, String sessionId, String role) async =>
      _map(await post('/groups/$id/members', body: {'session_id': sessionId, 'role': role}));

  Future<void> removeGroupMember(String id, String sessionId) =>
      delete('/groups/$id/members/$sessionId');

  Future<Map<String, dynamic>> reorderGroup(String id, List<String> ordered) async =>
      _map(await post('/groups/$id/speak-order', body: {'ordered_session_ids': ordered}));

  Future<Map<String, dynamic>> setGroupWorkspace(String id, String? path) async =>
      _map(await post('/groups/$id/workspace', body: {'workspace_path': path}));

  Future<List<Map<String, dynamic>>> groupMessages(String id, {int limit = 500}) async =>
      _items(await get('/groups/$id/messages', query: {'limit': limit}));

  Future<Map<String, dynamic>> sendGroupMessage(
    String id,
    String senderSessionId,
    String text, {
    List<String> mentionSessionIds = const [],
    String mode = 'safe',
  }) async =>
      _map(await post('/groups/$id/messages', body: {
        'sender_session_id': senderSessionId,
        'text': text,
        'mention_session_ids': mentionSessionIds,
        'mode': mode,
      }));

  Future<Map<String, dynamic>> startGroup(String id) async =>
      _map(await post('/groups/$id/start'));

  Future<void> pauseGroup(String id) => post('/groups/$id/pause');

  Future<void> resumeGroup(String id) => post('/groups/$id/resume');

  Future<void> stopGroup(String id) => post('/groups/$id/stop');

  Future<Map<String, dynamic>> groupProgress(String id) async =>
      _map(await get('/groups/$id/progress'));

  Future<void> shutdown() async {
    try {
      await post('/system/shutdown', timeout: const Duration(seconds: 3));
    } catch (_) {
      // The socket may close before the response arrives; that is expected.
    }
  }

  static Map<String, dynamic> _map(dynamic value) {
    if (value is Map<String, dynamic>) return value;
    if (value is Map) return value.cast<String, dynamic>();
    return <String, dynamic>{};
  }

  static List<Map<String, dynamic>> _items(dynamic value) {
    final map = _map(value);
    final list = map['items'];
    if (list is List) {
      return list.whereType<Map>().map((e) => e.cast<String, dynamic>()).toList();
    }
    if (value is List) {
      return value.whereType<Map>().map((e) => e.cast<String, dynamic>()).toList();
    }
    return const [];
  }
}