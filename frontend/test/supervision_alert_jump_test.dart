import 'dart:convert';

import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'package:agent_workbench_ui/core/api_client.dart';
import 'package:agent_workbench_ui/core/app_store.dart';
import 'package:agent_workbench_ui/core/backend_supervisor.dart';
import 'package:agent_workbench_ui/ui/pages/supervision_page.dart';

/// H3：告警卡片必须真的能跳到目标会话，且级别取后端 `severity`。
class _Backend {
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
    } else if (path == '/supervisors') {
      payload = {
        'items': [
          {
            'id': 'sup1',
            'name': '质量监督',
            'mode': 'remind',
            'auto_pause': false,
            'session_id': 'sup_sess',
            'target_session_ids': ['s1'],
          },
        ],
        'total': 1,
      };
    } else if (path == '/supervisors/alerts/all') {
      payload = {
        'items': [
          {
            'id': 'a1',
            'kind': 'repeated_failure',
            'severity': 'warn',
            'title': '连续失败',
            'target_session_id': 's1',
            'created_at': '2026-12-02T06:00:00Z',
          },
        ],
        'total': 1,
      };
    } else if (path.endsWith('/digest')) {
      payload = {'digest': ''};
    } else if (path.endsWith('/alerts')) {
      payload = {'items': <dynamic>[], 'total': 0};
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
  testWidgets('点击告警卡片会切到工作台并选中目标会话', (tester) async {
    tester.view.physicalSize = const Size(1400, 1000);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    final backend = _Backend();
    final store = AppStore(supervisor: BackendSupervisor());
    store.attachApi(backend.client());
    await store.refreshSessions();
    store.setPage(3);

    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: SupervisionPage(store: store)),
    ));
    await tester.pumpAndSettle();

    // severity=warn 必须被计入「警告」，而不是全部落 info。
    expect(find.textContaining('警告 1'), findsOneWidget);

    await tester.tap(find.text('连续失败'));
    await tester.pump();

    expect(store.page, 0);
    expect(store.selectedId, 's1');
  });
}
