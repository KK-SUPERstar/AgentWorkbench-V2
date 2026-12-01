import 'dart:convert';

import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'package:agent_workbench_ui/core/api_client.dart';
import 'package:agent_workbench_ui/core/app_store.dart';
import 'package:agent_workbench_ui/core/backend_supervisor.dart';
import 'package:agent_workbench_ui/ui/pages/workbench_page.dart';

/// 消息详情：点击时间线消息必须真实打 `GET /messages/{}` 与 `/deliveries`。
class _Backend {
  final List<http.Request> requests = [];

  ApiClient client() => ApiClient(
        baseUrl: 'http://127.0.0.1:9',
        token: 'test-token',
        clientFactory: () => MockClient(_handle),
      );

  int count(String method, String path) =>
      requests.where((r) => r.method == method && r.url.path == path).length;

  Future<http.Response> _handle(http.Request request) async {
    requests.add(request);
    final path = request.url.path;
    dynamic payload;
    if (path == '/sessions') {
      payload = {
        'items': [
          {
            'id': 's1',
            'name': '目标会话',
            'status': 'idle',
            'adapter_type': 'pydantic_ai',
            'model_snapshot': {'display_name': 'xing4.1'},
          },
        ],
        'total': 1,
      };
    } else if (path == '/conversations/direct:s1/messages') {
      payload = {
        'items': [
          {
            'message_id': 'msg1',
            'conversation_id': 'direct:s1',
            'sender_type': 'assistant',
            'content': '这是可点开的消息正文',
            'created_at': '2026-12-02T06:00:00Z',
            'status': 'created',
            'metadata': {},
          },
        ],
        'has_more': false,
        'next_before': null,
      };
    } else if (path == '/messages/msg1') {
      payload = {
        'message': {'message_id': 'msg1', 'status': 'created'},
        'deliveries': <dynamic>[],
      };
    } else if (path == '/messages/msg1/deliveries') {
      payload = {'items': <dynamic>[]};
    } else if (request.method == 'GET') {
      payload = {'items': <dynamic>[], 'total': 0};
    } else {
      payload = {'ok': true};
    }
    return http.Response(
      jsonEncode(payload),
      200,
      headers: {'content-type': 'application/json; charset=utf-8'},
    );
  }
}

void main() {
  testWidgets('点击消息会请求 message 详情与 deliveries 并弹出详情', (tester) async {
    tester.view.physicalSize = const Size(1400, 1000);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    final backend = _Backend();
    final store = AppStore(supervisor: BackendSupervisor());
    store.attachApi(backend.client());
    await store.refreshSessions();
    await store.selectSession('s1');

    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: WorkbenchPage(store: store)),
    ));
    await tester.pumpAndSettle();

    expect(find.textContaining('这是可点开的消息正文'), findsOneWidget);

    final detailButton = find.byTooltip('查看消息详情');
    expect(detailButton, findsOneWidget);

    await tester.tap(detailButton);
    await tester.pumpAndSettle();

    expect(backend.count('GET', '/messages/msg1'), 1);
    expect(backend.count('GET', '/messages/msg1/deliveries'), 1);
    expect(find.text('消息详情'), findsOneWidget);
  });
}
