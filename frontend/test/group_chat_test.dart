import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';

import 'package:agent_workbench_ui/core/api_client.dart';
import 'package:agent_workbench_ui/core/app_store.dart';
import 'package:agent_workbench_ui/core/backend_supervisor.dart';
import 'package:agent_workbench_ui/ui/pages/groups_page.dart';
import 'package:agent_workbench_ui/ui/theme.dart';

/// 群组页 widget 测试。
///
/// 传输层用 `MockClient` 顶住（`TestWidgetsFlutterBinding` 会把真实 HttpClient
/// 拦成 404），URL 拼接、query、body、JSON 解码、错误分支仍走生产代码。
/// 断言对象是"用户点了之后到底发了什么请求"，不是"控件/方法存在"。
Widget _host(Widget child) => Palette(
      colors: AppColors.dark,
      isDark: true,
      child: MaterialApp(
        theme: AppTheme.build(AppColors.dark, dark: true),
        home: Scaffold(body: child),
      ),
    );

const _groupJson = '{"id":"grp_1","name":"接力群","status":"active","objective":"把关键词传下去",'
    '"speak_policy":"round_robin","max_rounds":0,"auto_relay":true,'
    '"members":[{"session_id":"s_user","role":"user","speak_order":0,"name":"用户会话"},'
    '{"session_id":"s_a","role":"speaker","speak_order":1,"name":"Agent A"},'
    '{"session_id":"s_b","role":"speaker","speak_order":2,"name":"Agent B"}]}';

const _messagesJson = '{"items":['
    '{"id":"m1","session_id":"s_user","sender":"用户","role":"user","kind":"text",'
    '"content":"接力写诗","turn_id":null,"created_at":"2026-12-01T07:00:00Z"},'
    '{"id":"m2","session_id":"s_a","sender":"Agent A","role":"agent","kind":"collaboration",'
    '"content":"第一句：青山隐隐","turn_id":null,"created_at":"2026-12-01T07:01:00Z"}],'
    '"total":2}';

const _progressJson = '{"group_id":"grp_1","status":"active","collaboration_status":"running",'
    '"delivery_count":2,"turn_count":3,"max_rounds":0,"auto_relay":true,'
    '"current_speaker":"s_b","ended_reason":null,"budget":null}';

const _sessionsJson = '[{"id":"s_user","name":"用户会话","adapter_type":"api","status":"idle",'
    '"model":"m","created_at":"2026-12-01T06:00:00Z","updated_at":"2026-12-01T06:00:00Z"},'
    '{"id":"s_a","name":"Agent A","adapter_type":"api","status":"idle",'
    '"model":"m","created_at":"2026-12-01T06:00:00Z","updated_at":"2026-12-01T06:00:00Z"},'
    '{"id":"s_b","name":"Agent B","adapter_type":"api","status":"idle",'
    '"model":"m","created_at":"2026-12-01T06:00:00Z","updated_at":"2026-12-01T06:00:00Z"}]';

void main() {
  late http.Client client;
  late List<http.Request> history;
  late ApiClient api;
  late AppStore store;

  Widget host(Widget child) => _host(child);

  setUp(() async {
    history = <http.Request>[];
    client = MockClient((request) async {
      history.add(request);
      final path = request.url.path;
      final method = request.method;
      Map<String, String> json() => {'content-type': 'application/json'};

      if (path == '/sessions' && method == 'GET') {
        return http.Response(_sessionsJson, 200, headers: json());
      }
      if (path.startsWith('/settings/') && method == 'PUT') {
        return http.Response('{"ok":true}', 200, headers: json());
      }
      if (path == '/groups' && method == 'GET') {
        return http.Response('[$_groupJson]', 200, headers: json());
      }
      if (path == '/groups' && method == 'POST') {
        return http.Response(_groupJson, 200, headers: json());
      }
      if (path == '/groups/grp_1' && method == 'GET') {
        return http.Response(_groupJson, 200, headers: json());
      }
      if (path == '/groups/grp_1/messages' && method == 'GET') {
        return http.Response(_messagesJson, 200, headers: json());
      }
      if (path == '/groups/grp_1/messages' && method == 'POST') {
        return http.Response('{"status":"queued","delivered":1,"targets":["s_b"]}', 200,
            headers: json());
      }
      if (path == '/groups/grp_1/progress' && method == 'GET') {
        return http.Response(_progressJson, 200, headers: json());
      }
      if (path == '/groups/grp_1/start' && method == 'POST') {
        return http.Response('{"status":"ok","collaboration_status":"running"}', 200,
            headers: json());
      }
      if (path == '/groups/grp_1/pause' && method == 'POST') {
        return http.Response('{"ok":true}', 200, headers: json());
      }
      if (path == '/groups/grp_1/workspace' && method == 'POST') {
        return http.Response(_groupJson, 200, headers: json());
      }
      return http.Response('{"error":{"code":"not_found","message":"route $path"}}', 404,
          headers: json());
    });
    api = ApiClient(baseUrl: 'http://127.0.0.1:9', token: 't', clientFactory: () => client);
    store = AppStore(supervisor: BackendSupervisor());
    store.attachApi(api);
    // 用户发言以"当前选中会话"身份发出，先把选中会话确定下来。
    await store.refreshSessions();
    // 测试环境 locale 是 en_US，界面语言固定为中文，避免文案断言随宿主语言漂移。
    await store.setLanguage('zh');
  });

  tearDown(() => client.close());

  testWidgets('群组列表、共享消息与轮次进度都来自真实 GET 请求', (tester) async {
    tester.view.physicalSize = const Size(1400, 1000);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    await tester.pumpWidget(host(GroupsPage(store: store)));
    await tester.pumpAndSettle();

    // 先确认 store 层拿到了数据（失败时能定位是解析还是渲染）
    expect(store.lastError, isNull, reason: 'store.lastError=${store.lastError}');
    expect(store.groups, hasLength(1), reason: 'groups=${store.groups.length}');

    // 列表来自 GET /groups（副标题随进度变化，只断言成员数与接力态）
    expect(find.text('接力群'), findsOneWidget);
    expect(find.textContaining('2 发言成员'), findsOneWidget);
    expect(find.textContaining('自动接力'), findsOneWidget);

    // 选中群组后 GET /groups/{id}/messages + /progress
    await tester.tap(find.text('接力群'));
    await tester.pumpAndSettle();

    expect(history.where((r) => r.url.path == '/groups/grp_1/messages').first.method, 'GET');
    expect(history.where((r) => r.url.path == '/groups/grp_1/progress'), isNotEmpty);
    expect(find.text('第一句：青山隐隐'), findsOneWidget);
    expect(find.textContaining('当前发言'), findsOneWidget);
  });

  testWidgets('@ 指定成员后发送，POST 真的带上 text 与 mention_session_ids', (tester) async {
    tester.view.physicalSize = const Size(1400, 1000);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    await tester.pumpWidget(host(GroupsPage(store: store)));
    await tester.pumpAndSettle();
    await tester.tap(find.text('接力群'));
    await tester.pumpAndSettle();

    // 点成员 chip → store.groupMentions 记录 @
    await tester.tap(find.text('🤖 Agent B（发言）'));
    await tester.pumpAndSettle();
    expect(store.groupMentions, contains('s_b'));

    // 输入并提交
    await tester.enterText(find.byType(TextField).last, '继续写');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await tester.pumpAndSettle();

    final sent = history
        .where((r) => r.url.path == '/groups/grp_1/messages' && r.method == 'POST')
        .toList();
    expect(sent, hasLength(1));
    expect(sent.first.body, contains('继续写'));
    expect(sent.first.body, contains('"sender_session_id":"s_user"'));
    expect(sent.first.body, contains('s_b'));
  });

  testWidgets('开始与暂停接力按钮分别命中 start / pause 端点', (tester) async {
    tester.view.physicalSize = const Size(1400, 1000);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    await tester.pumpWidget(host(GroupsPage(store: store)));
    await tester.pumpAndSettle();
    await tester.tap(find.text('接力群'));
    await tester.pumpAndSettle();

    await tester.tap(find.text('开始'));
    await tester.pumpAndSettle();
    expect(history.where((r) => r.url.path == '/groups/grp_1/start'), hasLength(1));

    await tester.tap(find.text('暂停接力'));
    await tester.pumpAndSettle();
    expect(history.where((r) => r.url.path == '/groups/grp_1/pause'), hasLength(1));
  });

  testWidgets('新建群组走真实 POST /groups 并带上成员与会话角色', (tester) async {
    tester.view.physicalSize = const Size(1400, 1200);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    await tester.pumpWidget(host(GroupsPage(store: store)));
    await tester.pumpAndSettle();

    await tester.tap(find.text('新建群组'));
    await tester.pumpAndSettle();

    await tester.enterText(find.widgetWithText(TextField, '群组名称'), '新接力群');
    await tester.pump();

    // 勾选两个成员（第一个成为 user）
    final tiles = find.byType(CheckboxListTile);
    expect(tiles.evaluate().length, greaterThanOrEqualTo(2));
    await tester.tap(tiles.at(0));
    await tester.pump();
    await tester.tap(tiles.at(1));
    await tester.pump();

    await tester.tap(find.text('创建'));
    await tester.pumpAndSettle();

    final created = history
        .where((r) => r.url.path == '/groups' && r.method == 'POST')
        .toList();
    expect(created, hasLength(1));
    expect(created.first.body, contains('新接力群'));
    expect(created.first.body, contains('"user"'));
    expect(created.first.body, contains('"speaker"'));
  });
}
