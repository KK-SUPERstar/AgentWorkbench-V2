import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';

import 'package:agent_workbench_ui/core/api_client.dart';
import 'package:agent_workbench_ui/core/app_store.dart';
import 'package:agent_workbench_ui/core/backend_supervisor.dart';
import 'package:agent_workbench_ui/ui/pages/groups_page.dart';
import 'package:agent_workbench_ui/ui/theme.dart';
import 'package:agent_workbench_ui/ui/workbench/chat_cards.dart';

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
  /// 各用例可替换的群组消息体（轮次/验收分隔条、排队插话等）。
  late String messagesBody;

  Widget host(Widget child) => _host(child);

  setUp(() async {
    history = <http.Request>[];
    messagesBody = _messagesJson;
    var paused = false;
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
      // 暂停后列表真实返回 status=paused（后端 pause 写 status 的 mock 化）
      final groupJson = paused
          ? _groupJson.replaceAll('"status":"active"', '"status":"paused"')
          : _groupJson;
      if (path == '/groups' && method == 'GET') {
        return http.Response('[$groupJson]', 200, headers: json());
      }
      if (path == '/groups' && method == 'POST') {
        return http.Response(_groupJson, 200, headers: json());
      }
      if (path == '/groups/grp_1' && method == 'GET') {
        return http.Response(_groupJson, 200, headers: json());
      }
      if (path == '/groups/grp_1/messages' && method == 'GET') {
        return http.Response(messagesBody, 200, headers: json());
      }
      if (path == '/groups/grp_1/messages' && method == 'POST') {
        return http.Response('{"status":"queued","delivered":1,"targets":["s_b"]}', 200,
            headers: json());
      }
      if (path == '/groups/grp_1/progress' && method == 'GET') {
        // 暂停后 auto_relay=false（服务端状态驱动 _GroupControlBar）
        final progressJson = paused
            ? _progressJson.replaceAll('"auto_relay":true', '"auto_relay":false')
            : _progressJson;
        return http.Response(progressJson, 200, headers: json());
      }
      if (path == '/groups/grp_1/start' && method == 'POST') {
        return http.Response('{"status":"ok","collaboration_status":"running"}', 200,
            headers: json());
      }
      if (path == '/groups/grp_1/pause' && method == 'POST') {
        paused = true;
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

    // 输入并点发送按钮（统一 ChatComposer：Enter 换行，发送走圆形按钮）
    await tester.enterText(find.byType(TextField).last, '继续写');
    await tester.pumpAndSettle();
    await tester.tap(find.byTooltip('发送'));
    // _submit 的 600ms 状态重置定时器需要时间推进
    await tester.pump(const Duration(milliseconds: 700));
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

    // active 群组只有「暂停接力」；暂停后状态=paused，才出现「开始」（start_group 回 active）
    await tester.tap(find.text('暂停接力'));
    await tester.pumpAndSettle();
    expect(history.where((r) => r.url.path == '/groups/grp_1/pause'), hasLength(1));

    await tester.tap(find.text('开始'));
    await tester.pumpAndSettle();
    expect(history.where((r) => r.url.path == '/groups/grp_1/start'), hasLength(1));
  });

  testWidgets('新建群组走真实 POST /groups 并带上成员与会话角色', (tester) async {    tester.view.physicalSize = const Size(1400, 1200);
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

  testWidgets('stop 后列表按 status 渲染：已结束、轮次与 delivery_count 一致、无「已暂停」',
      (tester) async {
    // D2：stop 后 status=stopped，卡片必须渲染「已结束」，不得再出现「已暂停接力」。
    // D1：轮次数字来自 store 批量补拉的真实 progress（delivery_count=5）。
    final stoppedJson = _groupJson
        .replaceAll('"status":"active"', '"status":"stopped"')
        .replaceAll('"auto_relay":true', '"auto_relay":false');
    final client = MockClient((request) async {
      if (request.url.path == '/sessions' && request.method == 'GET') {
        return http.Response(_sessionsJson, 200, headers: {'content-type': 'application/json'});
      }
      if (request.url.path == '/groups' && request.method == 'GET') {
        return http.Response('[$stoppedJson]', 200, headers: {'content-type': 'application/json'});
      }
      if (request.url.path == '/groups/grp_1/progress' && request.method == 'GET') {
        return http.Response(_progressJson, 200, headers: {'content-type': 'application/json'});
      }
      return http.Response('{"error":{"code":"not_found","message":"route"}}', 404,
          headers: {'content-type': 'application/json'});
    });
    final stoppedStore = AppStore(supervisor: BackendSupervisor());
    stoppedStore.attachApi(ApiClient(baseUrl: 'http://127.0.0.1:9', token: 't', clientFactory: () => client));
    await stoppedStore.setLanguage('zh');
    await stoppedStore.refreshSessions();
    await stoppedStore.refreshGroups();
    await tester.pumpWidget(host(GroupsPage(store: stoppedStore)));
    await tester.pumpAndSettle();

    expect(find.textContaining('2/∞ 轮'), findsOneWidget,
        reason: '轮次必须等于 progress 的 delivery_count=2，不得兜底成 0');
    expect(find.text('已结束'), findsOneWidget, reason: 'stop 后徽标必须是「已结束」');
    expect(find.textContaining('已暂停'), findsNothing,
        reason: 'stop 之后文案里不得再出现「已暂停」');
    expect(find.textContaining('手动接力'), findsOneWidget,
        reason: 'auto_relay 只描述是否自动推进');
  });

  testWidgets('列表无进度数据时轮次显示「—」，不伪造 0', (tester) async {
    final client = MockClient((request) async {
      if (request.url.path == '/sessions' && request.method == 'GET') {
        return http.Response(_sessionsJson, 200, headers: {'content-type': 'application/json'});
      }
      if (request.url.path == '/groups' && request.method == 'GET') {
        return http.Response('[$_groupJson]', 200, headers: {'content-type': 'application/json'});
      }
      // 进度接口失败 → 卡片显示「—」
      return http.Response('{"error":{"code":"internal","message":"boom"}}', 500,
          headers: {'content-type': 'application/json'});
    });
    final noProgressStore = AppStore(supervisor: BackendSupervisor());
    noProgressStore.attachApi(ApiClient(baseUrl: 'http://127.0.0.1:9', token: 't', clientFactory: () => client));
    await noProgressStore.setLanguage('zh');
    await noProgressStore.refreshSessions();
    await noProgressStore.refreshGroups();
    await tester.pumpWidget(host(GroupsPage(store: noProgressStore)));
    await tester.pumpAndSettle();

    expect(find.textContaining('—/∞ 轮'), findsOneWidget,
        reason: '无进度数据必须显示「—」，不得渲染成 0/∞');
  });

  testWidgets('列表加载失败显示错误与重试，重试后恢复渲染（不伪装成空列表）',
      (tester) async {
    // 首次 GET /groups 返回 500 → 失败三态；点重试后返回 200 → 列表渲染
    final failing = MockClient((request) async {
      if (request.url.path == '/groups' && request.method == 'GET') {
        return http.Response(
          '{"error":{"code":"internal","message":"boom"}}',
          500,
          headers: {'content-type': 'application/json'},
        );
      }
      return http.Response('[]', 200, headers: {'content-type': 'application/json'});
    });
    final failApi = ApiClient(
        baseUrl: 'http://127.0.0.1:9', token: 't', clientFactory: () => failing);
    final failStore = AppStore(supervisor: BackendSupervisor());
    failStore.attachApi(failApi);
    await failStore.setLanguage('zh');
    await failStore.refreshGroups();

    expect(failStore.groupsLoadFailed, isTrue,
        reason: '失败必须标记为 failed，不得渲染成空列表');
    expect(failStore.groups, isEmpty);

    await tester.pumpWidget(host(GroupsPage(store: failStore)));
    await tester.pumpAndSettle();
    expect(find.text('群组加载失败'), findsOneWidget);
    expect(find.text('重试'), findsOneWidget);

    // 重试：这次返回空列表 200 → 失败态解除
    failing.close();
    final okClient = MockClient((request) async =>
        http.Response('[]', 200, headers: {'content-type': 'application/json'}));
    failStore.attachApi(ApiClient(
        baseUrl: 'http://127.0.0.1:9', token: 't', clientFactory: () => okClient));
    await failStore.refreshGroups();
    expect(failStore.groupsLoadFailed, isFalse);
    await tester.pumpAndSettle();
    expect(find.text('群组加载失败'), findsNothing);
  });

  testWidgets('group WS 事件驱动 store 刷新（真实事件帧 → 重新 GET）',
      (tester) async {
    await tester.pumpWidget(host(GroupsPage(store: store)));
    await tester.pumpAndSettle();
    await tester.tap(find.text('接力群'));
    await tester.pumpAndSettle();

    final before = history
        .where((r) => r.url.path == '/groups' && r.method == 'GET')
        .length;
    expect(before, greaterThan(0));

    // 注入一条真实形态的 group 事件帧（relay：A → B）
    store.debugDeliverSocketEvent({
      'type': 'event',
      'kind': 'group',
      'session_id': null,
      'data': {
        'status': 'relay',
        'group_id': 'grp_1',
        'from_session_id': 's_a',
        'to_session_id': 's_b',
        'turn_id': 'turn_x',
      },
    });
    await tester.pumpAndSettle();

    // store 被事件驱动：重新 GET /groups + 当前群组消息流
    final after = history
        .where((r) => r.url.path == '/groups' && r.method == 'GET')
        .length;
    expect(after, greaterThan(before),
        reason: 'group 事件必须驱动 store 增量刷新，不靠轮询');
    expect(history.where((r) => r.url.path == '/groups/grp_1/messages').length,
        greaterThan(1));
  });


  testWidgets('group.task_completed 事件也要驱动刷新（验收徽标不能停在待验收）',
      (tester) async {
    await tester.pumpWidget(host(GroupsPage(store: store)));
    await tester.pumpAndSettle();
    await tester.tap(find.text('接力群'));
    await tester.pumpAndSettle();

    final before = history
        .where((r) => r.url.path == '/groups' && r.method == 'GET')
        .length;

    store.debugDeliverSocketEvent({
      'type': 'event',
      'kind': 'group.task_completed',
      'session_id': null,
      'data': {
        'group_id': 'grp_1',
        'verdict': 'accepted',
        'round_no': 2,
      },
    });
    await tester.pumpAndSettle();

    final after = history
        .where((r) => r.url.path == '/groups' && r.method == 'GET')
        .length;
    expect(after, greaterThan(before),
        reason: 'group.task_completed 是独立事件名，必须同样触发刷新');
  });


  testWidgets('轮次/验收/重试系统消息渲染为分隔条，不混进 Agent 气泡', (tester) async {
    tester.view.physicalSize = const Size(1400, 1200);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    messagesBody = '{"items":['
        '{"id":"m1","session_id":"s_user","sender":"用户","role":"user","kind":"group",'
        '"content":"接力写诗","created_at":"2026-12-01T07:00:00Z"},'
        '{"id":"m2","session_id":"s_a","sender":"Agent A","role":"agent","kind":"group",'
        '"content":"第一句：青山隐隐","created_at":"2026-12-01T07:01:00Z"},'
        '{"id":"m3","session_id":null,"sender":"系统","role":"agent","kind":"round",'
        '"content":"第 1 轮开始","created_at":"2026-12-01T07:02:00Z"},'
        '{"id":"m4","session_id":"s_b","sender":"Agent B","role":"agent","kind":"retry",'
        '"content":"Agent B 本轮执行失败，第 1/2 次重试","created_at":"2026-12-01T07:03:00Z"},'
        '{"id":"m5","session_id":null,"sender":"系统","role":"agent","kind":"verdict",'
        '"content":"验收通过：末位成员判定任务完成","created_at":"2026-12-01T07:04:00Z"}],'
        '"total":5}';

    await tester.pumpWidget(host(GroupsPage(store: store)));
    await tester.pumpAndSettle();
    await tester.tap(find.text('接力群'));
    await tester.pumpAndSettle();

    // 分隔条组件真的渲染出来，且文案来自系统消息
    expect(find.byType(TimelineDivider), findsNWidgets(3));
    expect(find.text('第 1 轮开始'), findsOneWidget);
    expect(find.textContaining('次重试'), findsOneWidget);
    expect(find.textContaining('验收通过'), findsWidgets);

    // 系统态文本不得作为 Agent 气泡正文（MessageRenderer）重复出现
    final bubbles = find.text('第 1 轮开始', findRichText: true);
    expect(bubbles, findsOneWidget);
  });

  testWidgets('切到「立即打断」后发送，POST body 的 mode 变成 interrupt', (tester) async {
    tester.view.physicalSize = const Size(1400, 1200);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    await tester.pumpWidget(host(GroupsPage(store: store)));
    await tester.pumpAndSettle();
    await tester.tap(find.text('接力群'));
    await tester.pumpAndSettle();

    // 默认 safe：先确认一次默认值真的进了请求
    await tester.enterText(find.byType(TextField).last, '第一条插话');
    await tester.pumpAndSettle();
    await tester.tap(find.byTooltip('发送'));
    await tester.pump(const Duration(milliseconds: 700));
    await tester.pumpAndSettle();

    await tester.tap(find.textContaining('插话：排队等下一棒'));
    await tester.pumpAndSettle();
    expect(store.groupInterjectMode, 'interrupt');

    await tester.enterText(find.byType(TextField).last, '打断这条');
    await tester.pumpAndSettle();
    await tester.tap(find.byTooltip('发送'));
    await tester.pump(const Duration(milliseconds: 700));
    await tester.pumpAndSettle();

    final sent = history
        .where((r) => r.url.path == '/groups/grp_1/messages' && r.method == 'POST')
        .toList();
    expect(sent, hasLength(2));
    expect(sent.first.body, contains('"mode":"safe"'));
    expect(sent.last.body, contains('"mode":"interrupt"'));
  });
}


