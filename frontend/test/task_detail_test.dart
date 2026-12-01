import 'dart:convert';

import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'package:agent_workbench_ui/core/api_client.dart';
import 'package:agent_workbench_ui/core/app_store.dart';
import 'package:agent_workbench_ui/core/backend_supervisor.dart';
import 'package:agent_workbench_ui/ui/pages/tasks_page.dart';

/// 任务详情面板必须把「详情 / 用量 / 参与会话」三份数据真的取回来。
/// 这三样在列表接口里都没有：列表不返回 constraints、acceptance，也没有聚合用量。
class _Backend {
  final List<http.Request> requests = [];

  ApiClient client() => ApiClient(
        baseUrl: 'http://127.0.0.1:9',
        token: 'test-token',
        clientFactory: () => MockClient(_handle),
      );

  int count(String path) =>
      requests.where((r) => r.method == 'GET' && r.url.path == path).length;

  Future<http.Response> _handle(http.Request request) async {
    requests.add(request);
    final path = request.url.path;
    Object payload;
    if (path == '/tasks') {
      payload = {
        'items': [
          {
            'id': 't1',
            'title': '迁移 Harness',
            'goal': '把会话编排拆开',
            'status': 'running',
            'owner_session_id': 's1',
            'budget': {'max_tokens': 10000},
            'progress': {'percent': 40},
          },
        ],
      };
    } else if (path == '/tasks/t1') {
      payload = {
        'id': 't1',
        'title': '迁移 Harness',
        'goal': '把会话编排拆开',
        'status': 'running',
        'owner_session_id': 's1',
        'constraints': {'scope': '只改前端，不动后端契约'},
        'acceptance': {'gate': 'flutter test 全绿'},
        'created_at': '2026-12-01T01:00:00Z',
        'updated_at': '2026-12-01T02:00:00Z',
      };
    } else if (path == '/tasks/t1/usage') {
      payload = {
        'turn_count': 4,
        'total_tokens': 1234,
        'model_calls': 6,
        'tool_calls': 9,
        'delivery_count': 2,
      };
    } else if (path == '/tasks/t1/sessions') {
      payload = {
        'items': ['s1', 's2'],
      };
    } else if (path == '/tasks/t1/budget') {
      payload = {'limits': {'max_tokens': 10000}, 'observed': {'tokens': 1234}};
    } else if (path == '/tasks/t1/turns' ||
        path == '/tasks/t1/deliveries' ||
        path == '/tasks/t1/budget-events' ||
        path == '/tasks-recovery' ||
        path == '/recovery/uncertain' ||
        path == '/verifications/pending') {
      payload = {'items': <dynamic>[]};
    } else {
      payload = {'items': <dynamic>[]};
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

  Future<void> pumpTasks(WidgetTester tester) async {
    tester.view.physicalSize = const Size(1600, 2000);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    final store = AppStore(supervisor: BackendSupervisor());
    store.attachApi(backend.client());

    await tester.pumpWidget(
      MaterialApp(home: Scaffold(body: TasksPage(store: store))),
    );
    await tester.pumpAndSettle();
  }

  testWidgets('选中任务即真实请求详情、用量与参与会话', (tester) async {
    await pumpTasks(tester);

    expect(backend.count('/tasks/t1'), 1);
    expect(backend.count('/tasks/t1/usage'), 1);
    expect(backend.count('/tasks/t1/sessions'), 1);
  });

  testWidgets('详情面板展示列表接口拿不到的约束与验收', (tester) async {
    await pumpTasks(tester);

    expect(find.text('约束 (1)'), findsOneWidget);
    expect(find.textContaining('只改前端，不动后端契约'), findsOneWidget);
    expect(find.text('验收 (1)'), findsOneWidget);
    expect(find.textContaining('flutter test 全绿'), findsOneWidget);
  });

  testWidgets('用量来自后端聚合，不在前端估算', (tester) async {
    await pumpTasks(tester);

    expect(find.textContaining('Token 1234'), findsOneWidget);
    expect(find.textContaining('工具调用 9'), findsOneWidget);
    expect(find.textContaining('投递 2'), findsOneWidget);
    expect(find.textContaining('轮次 4'), findsOneWidget);
  });

  testWidgets('参与会话逐条列出，未关联时明确说明', (tester) async {
    await pumpTasks(tester);

    expect(find.text('参与会话 (2)'), findsOneWidget);
    expect(find.text('s1'), findsWidgets);
    expect(find.text('s2'), findsOneWidget);
  });
}
