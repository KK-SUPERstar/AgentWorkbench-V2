import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';

import 'package:agent_workbench_ui/core/api_client.dart';
import 'package:agent_workbench_ui/core/app_store.dart';
import 'package:agent_workbench_ui/core/backend_supervisor.dart';
import 'package:agent_workbench_ui/core/models.dart';
import 'package:agent_workbench_ui/ui/pages/groups_page.dart';
import 'package:agent_workbench_ui/ui/theme.dart';

Widget _host(Widget child) => Palette(
      colors: AppColors.dark,
      isDark: true,
      child: MaterialApp(
        theme: AppTheme.build(AppColors.dark),
        home: Scaffold(body: child),
      ),
    );

/// 群组页 widget 测试：真实 HTTP 层（MockClient 注入），验证创建/消息/@/控制
/// 真的发出请求，而不是只验证控件存在。
void main() {
  late http.Client client;
  late ApiClient api;
  late AppStore store;

  setUp(() {
    client = MockClient((request) async {
      if (request.url.path == '/groups' && request.method == 'GET') {
        return http.Response(
          '[{"id":"grp_1","name":"接力群","status":"active","objective":"把关键词传下去",'
          '"speak_policy":"round_robin","max_rounds":0,"auto_relay":true,'
          '"members":[{"session_id":"s_user","role":"user","speak_order":0,"name":"用户会话"},'
          '{"session_id":"s_a","role":"speaker","speak_order":1,"name":"Agent A"},'
          '{"session_id":"s_b","role":"speaker","speak_order":2,"name":"Agent B"}]}]',
          200,
          headers: {'content-type': 'application/json'},
        );
      }
      if (request.url.path == '/groups/grp_1/messages' && request.method == 'GET') {
        return http.Response(
          '{"items":[{"id":"m1","session_id":"s_user","sender":"用户","role":"user",'
          '"kind":"text","content":"接力写诗","turn_id":null,"created_at":"2026-12-01T07:00:00Z"},'
          '{"id":"m2","session_id":"s_a","sender":"Agent A","role":"agent",'
          '"kind":"collaboration","content":"第一句：青山隐隐","turn_id":null,"created_at":"2026-12-01T07:01:00Z"}],'
          '"total":2}',
          200,
          headers: {'content-type': 'application/json'},
        );
      }
      if (request.url.path == '/groups/grp_1/progress' && request.method == 'GET') {
        return http.Response(
          '{"group_id":"grp_1","status":"active","collaboration_status":"running",'
          '"delivery_count":2,"turn_count":3,"max_rounds":0,"auto_relay":true,'
          '"current_speaker":"s_b","ended_reason":null,"budget":null}',
          200,
          headers: {'content-type': 'application/json'},
        );
      }
      if (request.url.path == '/groups' && request.method == 'POST') {
        return http.Response(
          '{"id":"grp_1","name":"接力群","status":"active","objective":"把关键词传下去",'
          '"speak_policy":"round_robin","max_rounds":0,"auto_relay":true,'
          '"members":[],"progress":{}}',
          200,
          headers: {'content-type': 'application/json'},
        );
      }
      if (request.url.path == '/groups/grp_1/messages' && request.method == 'POST') {
        return http.Response(
          '{"status":"queued","delivered":1,"targets":["s_b"]}',
          200,
          headers: {'content-type': 'application/json'},
        );
      }
      if (request.url.path.endsWith('/start') && request.method == 'POST') {
        return http.Response('{"status":"ok","collaboration_status":"running"}', 200,
            headers: {'content-type': 'application/json'});
      }
      if (request.url.path.endsWith('/pause') && request.method == 'POST') {
        return http.Response('{"ok":true}', 200,
            headers: {'content-type': 'application/json'});
      }
      return http.Response('{"error":{"code":"not_found","message":"route"}}', 404,
          headers: {'content-type': 'application/json'});
    });
    api = ApiClient(baseUrl: 'http://127.0.0.1:9', token: 't', clientFactory: () => client);
    store = AppStore(supervisor: BackendSupervisor());
    store.attachApi(api);
  });

  tearDown(() => client.close());

  testWidgets('groups page loads list and shared messages from the real HTTP layer',
      (tester) async {
    await tester.pumpWidget(MaterialApp(home: GroupsPage(store: store)));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 50));

    // 列表来自 GET /groups
    expect(find.text('接力群'), findsOneWidget);
    expect(find.text('2 发言成员 · 2/∞ 轮 · 自动接力'), findsOneWidget);

    // 选中群组后 GET /groups/{id}/messages + progress
    await tester.tap(find.text('接力群'));
    await tester.pumpAndSettle();

    expect(find.text('用户'), findsWidgets);
    expect(find.text('第一句：青山隐隐'), findsOneWidget);
    expect(find.text('Agent A'), findsOneWidget);
    expect(find.textContaining('当前发言'), findsOneWidget);
  });

  testWidgets('sending a group message with @ mention posts to the real API',
      (tester) async {
    await tester.pumpWidget(MaterialApp(home: GroupsPage(store: store)));
    await tester.pump();
    await tester.tap(find.text('接力群'));
    await tester.pumpAndSettle();

    // @ Agent B（s_b）后发送
    await tester.tap(find.text('🤖 Agent B（speaker）'));
    await tester.pump();

    // 输入并提交消息
    await tester.enterText(find.byType(TextField).last, '@s_b 继续写');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await tester.pumpAndSettle();

    // POST /groups/{id}/messages 真的发出（mock 返回 queued）
    final sent = client.requestHistory
        .where((r) => r.url.path == '/groups/grp_1/messages' && r.method == 'POST')
        .toList();
    expect(sent, hasLength(1));
    expect(sent.first.body, contains('@s_b 继续写'));
    expect(sent.first.body, contains('s_b'));
  });

  testWidgets('start and pause relay call the real control endpoints',
      (tester) async {
    await tester.pumpWidget(MaterialApp(home: GroupsPage(store: store)));
    await tester.pump();
    await tester.tap(find.text('接力群'));
    await tester.pumpAndSettle();

    await tester.tap(find.text('开始'));
    await tester.pumpAndSettle();
    expect(
      client.requestHistory.where((r) => r.url.path.endsWith('/start')).length,
      1,
    );

    await tester.tap(find.text('暂停接力'));
    await tester.pumpAndSettle();
    expect(
      client.requestHistory.where((r) => r.url.path.endsWith('/pause')).length,
      1,
    );
  });
}
