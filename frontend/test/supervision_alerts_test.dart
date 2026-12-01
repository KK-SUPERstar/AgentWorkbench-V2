import 'dart:convert';

import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'package:agent_workbench_ui/core/api_client.dart';
import 'package:agent_workbench_ui/core/app_store.dart';
import 'package:agent_workbench_ui/core/backend_supervisor.dart';
import 'package:agent_workbench_ui/ui/pages/supervision_page.dart';

/// R2-G9 的第二半：单个监督器自己的告警（`/supervisors/{id}/alerts`）。
/// 全局告警流走 `alerts/all`，两者数据口径不同，不能互相替代。
class _Backend {
  _Backend({this.ownAlerts = const [], this.failOwn = false});

  final List<Map<String, dynamic>> ownAlerts;
  final bool failOwn;
  final List<http.Request> requests = [];

  ApiClient client() => ApiClient(
        baseUrl: 'http://127.0.0.1:9',
        token: 'test-token',
        clientFactory: () => MockClient(_handle),
      );

  Future<http.Response> _handle(http.Request request) async {
    requests.add(request);
    final path = request.url.path;
    dynamic payload;
    if (path == '/supervisors') {
      payload = {
        'items': [
          {
            'id': 'sup-1',
            'name': '审查员A',
            'mode': 'remind',
            'enabled': true,
            'session_id': 'sup-session',
            'target_session_ids': ['s1'],
          },
          {
            'id': 'sup-2',
            'name': '审查员B',
            'mode': 'remind',
            'enabled': true,
            'session_id': 'sup-session-2',
            'target_session_ids': ['s2'],
          },
        ],
      };
    } else if (path == '/supervisors/alerts/all') {
      payload = {
        'items': [
          {
            'id': 'a-global',
            'severity': 'warn',
            'title': '全局流里的告警',
            'supervisor_id': 'sup-2',
          },
        ],
      };
    } else if (path == '/supervisors/sup-1/alerts') {
      if (failOwn) {
        return http.Response(
          jsonEncode({
            'error': {'code': 'internal', 'message': 'boom'},
          }),
          500,
          headers: {'content-type': 'application/json; charset=utf-8'},
        );
      }
      payload = {'items': ownAlerts};
    } else if (path.endsWith('/digest')) {
      payload = {'digest': '摘要正文'};
    } else if (path == '/models') {
      payload = {'items': <dynamic>[]};
    } else if (request.method == 'GET') {
      payload = {'items': <dynamic>[]};
    } else {
      payload = {'ok': true};
    }
    return http.Response(
      jsonEncode(payload),
      200,
      headers: {'content-type': 'application/json; charset=utf-8'},
    );
  }

  int count(String path) => requests.where((r) => r.url.path == path).length;
}

Future<void> _pump(WidgetTester tester, _Backend backend) async {
  tester.view.physicalSize = const Size(1800, 1200);
  tester.view.devicePixelRatio = 1.0;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);

  final store = AppStore(supervisor: BackendSupervisor());
  store.attachApi(backend.client());

  await tester.pumpWidget(
    MaterialApp(home: Scaffold(body: SupervisionPage(store: store))),
  );
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('选中监督器会拉取它自己的告警，而不是只依赖全局告警流', (tester) async {
    final backend = _Backend(ownAlerts: [
      {'id': 'a1', 'level': 'error', 'message': '连续三次工具失败'},
      {'id': 'a2', 'level': 'warn', 'message': '预算接近上限'},
    ]);
    await _pump(tester, backend);

    expect(backend.count('/supervisors/sup-1/alerts'), 1);
    expect(find.text('该监督器告警'), findsOneWidget);
    expect(find.text('2 条'), findsOneWidget);
    expect(find.textContaining('连续三次工具失败'), findsOneWidget);
    expect(find.textContaining('预算接近上限'), findsOneWidget);
  });

  testWidgets('全局流里的告警不会冒充该监督器的告警', (tester) async {
    final backend = _Backend(ownAlerts: const []);
    await _pump(tester, backend);

    // 全局流有一条属于 sup-2 的告警，但当前选中 sup-1 自己的列表是空的。
    expect(find.textContaining('全局流里的告警'), findsOneWidget);
    expect(find.textContaining('该监督器还没有产生告警'), findsOneWidget);
  });

  testWidgets('切换监督器会把告警请求切到新选中的对象', (tester) async {
    final backend = _Backend(ownAlerts: [
      {'id': 'a1', 'level': 'error', 'message': '连续三次工具失败'},
    ]);
    await _pump(tester, backend);

    await tester.tap(find.text('审查员B'));
    await tester.pumpAndSettle();

    expect(backend.count('/supervisors/sup-2/alerts'), 1);
    expect(find.textContaining('连续三次工具失败'), findsNothing,
        reason: '切换后不能残留上一个监督器的告警');
    expect(find.textContaining('该监督器还没有产生告警'), findsOneWidget);
  });

  testWidgets('该监督器告警读取失败时显示错误并可重试，不冒充空列表', (tester) async {
    final backend = _Backend(failOwn: true);
    await _pump(tester, backend);

    expect(find.textContaining('该监督器告警读取失败'), findsOneWidget);
    expect(find.textContaining('该监督器还没有产生告警'), findsNothing);
    expect(backend.count('/supervisors/sup-1/alerts'), 1);

    await tester.tap(find.widgetWithText(TextButton, '重试'));
    await tester.pumpAndSettle();
    expect(backend.count('/supervisors/sup-1/alerts'), 2);
  });
}
