import 'dart:convert';

import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'package:agent_workbench_ui/core/api_client.dart';
import 'package:agent_workbench_ui/core/app_store.dart';
import 'package:agent_workbench_ui/core/backend_supervisor.dart';
import 'package:agent_workbench_ui/ui/pages/topology_page.dart';

/// 完结协作与「这个会话参与了哪些协作」都必须真的打后端。
/// 完结比停止多做了收尾（任务 completed、取消未投递），不能在界面上混成一个按钮。
class _Backend {
  final List<http.Request> requests = [];

  ApiClient client() => ApiClient(
        baseUrl: 'http://127.0.0.1:9',
        token: 'test-token',
        clientFactory: () => MockClient(_handle),
      );

  int count(String method, String path) =>
      requests.where((r) => r.method == method && r.url.path == path).length;

  http.Request? last(String method, String path) {
    for (final request in requests.reversed) {
      if (request.method == method && request.url.path == path) return request;
    }
    return null;
  }

  Future<http.Response> _handle(http.Request request) async {
    requests.add(request);
    final path = request.url.path;
    Object payload;
    if (path == '/sessions') {
      payload = {
        'items': [
          {'id': 's1', 'name': '发起会话', 'status': 'idle', 'adapter_type': 'api'},
          {'id': 's2', 'name': '伙伴会话', 'status': 'idle', 'adapter_type': 'api'},
        ],
      };
    } else if (path == '/collaborations') {
      payload = {
        'items': [
          {
            'id': 'c1',
            'status': 'running',
            'mode': 'relay',
            'direction': 'one_way',
            'initiator_session_id': 's1',
            'partner_session_id': 's2',
            'delivery_count': 2,
            'max_deliveries': 10,
          },
        ],
      };
    } else if (path == '/sessions/s1/collaborations') {
      payload = {
        'items': [
          {
            'id': 'c1',
            'status': 'running',
            'initiator_session_id': 's1',
            'partner_session_id': 's2',
          },
        ],
      };
    } else if (path == '/settings/topology.layout') {
      payload = {'key': 'topology.layout', 'value': ''};
    } else if (path == '/collaborations/c1/finish') {
      payload = {'status': 'ok', 'collaboration_id': 'c1', 'state': 'ended'};
    } else if (path.startsWith('/memory/spaces')) {
      payload = {'id': 'sp1', 'items': <dynamic>[], 'entries': <dynamic>[]};
    } else {
      payload = {'items': <dynamic>[], 'value': ''};
    }
    return http.Response(
      jsonEncode(payload),
      200,
      headers: {'content-type': 'application/json; charset=utf-8'},
    );
  }
}

void main() {
  late _Backend backend;

  setUp(() {
    backend = _Backend();
  });

  Future<AppStore> pumpTopology(WidgetTester tester) async {
    tester.view.physicalSize = const Size(1600, 1200);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    final store = AppStore(supervisor: BackendSupervisor());
    store.attachApi(backend.client());
    await store.refreshSessions();

    await tester.pumpWidget(
      MaterialApp(
        home: MediaQuery(
          // 测试默认字体比实际字体宽，拓扑节点是固定尺寸的卡片，会假溢出。
          data: MediaQueryData.fromView(tester.view)
              .copyWith(textScaler: const TextScaler.linear(0.8)),
          child: Scaffold(body: TopologyPage(store: store)),
        ),
      ),
    );
    await tester.pumpAndSettle();
    return store;
  }

  testWidgets('选中会话时真的请求该会话参与的协作', (tester) async {
    await pumpTopology(tester);

    await tester.tap(find.text('发起会话').first);
    await tester.pumpAndSettle();

    expect(backend.count('GET', '/sessions/s1/collaborations'), 1);
    expect(find.text('相关协作'), findsOneWidget);
    expect(find.text('1'), findsWidgets);
  });

  testWidgets('完结协作需要确认，确认后真的发出 finish 请求', (tester) async {
    await pumpTopology(tester);

    await tester.tap(find.byIcon(Icons.arrow_forward).first);
    await tester.pumpAndSettle();
    await tester.tap(find.text('完结协作'));
    await tester.pumpAndSettle();

    expect(find.textContaining('关联任务标记 completed'), findsOneWidget);
    expect(backend.count('POST', '/collaborations/c1/finish'), 0, reason: '确认前不能发请求');

    await tester.tap(find.text('确认'));
    await tester.pumpAndSettle();

    final request = backend.last('POST', '/collaborations/c1/finish');
    expect(request, isNotNull);
    expect(request!.url.queryParameters['reason'], isNotEmpty);
    expect(find.textContaining('协作已完结'), findsOneWidget);
  });

  testWidgets('取消确认不会发出 finish 请求', (tester) async {
    await pumpTopology(tester);

    await tester.tap(find.byIcon(Icons.arrow_forward).first);
    await tester.pumpAndSettle();
    await tester.tap(find.text('完结协作'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('取消'));
    await tester.pumpAndSettle();

    expect(backend.count('POST', '/collaborations/c1/finish'), 0);
  });
}
