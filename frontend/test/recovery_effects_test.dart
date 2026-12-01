import 'dart:convert';

import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'package:agent_workbench_ui/core/api_client.dart';
import 'package:agent_workbench_ui/core/app_store.dart';
import 'package:agent_workbench_ui/core/backend_supervisor.dart';
import 'package:agent_workbench_ui/ui/pages/tasks_page.dart';

/// 这张测试要证明「用户点按钮时真的发出了那条请求」，不是「方法存在」。
///
/// 用 `MockClient` 顶在传输层：URL 拼接、query、请求体、状态码分支、JSON 解码
/// 全部走生产代码，只有 socket 不真的打开（Flutter 的测试 binding 本来也会拦掉
/// 真实 HttpClient，返回 400）。真实后端联调放在 R2.6 的 Windows Release 验收里。
class _Backend {
  _Backend(this.effects);

  List<Map<String, dynamic>> effects;
  final List<http.Request> requests = [];

  ApiClient client() => ApiClient(
        baseUrl: 'http://127.0.0.1:9',
        token: 'test-token',
        clientFactory: () => MockClient(_handle),
      );

  Future<http.Response> _handle(http.Request request) async {
    requests.add(request);
    final path = request.url.path;
    final method = request.method;
    Map<String, dynamic> payload;
    if (method == 'GET' && path == '/recovery/uncertain') {
      payload = {
        'items': [
          {'id': 'd1', 'recipient_session_id': 's1', 'error': 'interrupted'},
        ],
      };
    } else if (method == 'GET' && path == '/recovery/d1/effects') {
      payload = {'items': effects};
    } else if (method == 'POST' && path == '/recovery/d1/resolve') {
      payload = {'status': 'ok'};
    } else if (method == 'GET') {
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

  Iterable<http.Request> get effectRequests =>
      requests.where((r) => r.method == 'GET' && r.url.path == '/recovery/d1/effects');

  Iterable<http.Request> get resolveRequests =>
      requests.where((r) => r.method == 'POST' && r.url.path == '/recovery/d1/resolve');
}

Future<AppStore> _pumpTasks(WidgetTester tester, _Backend backend) async {
  tester.view.physicalSize = const Size(1800, 1200);
  tester.view.devicePixelRatio = 1.0;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);

  final store = AppStore(supervisor: BackendSupervisor());
  store.attachApi(backend.client());

  await tester.pumpWidget(
    MaterialApp(home: Scaffold(body: TasksPage(store: store))),
  );
  await tester.pumpAndSettle();
  await tester.tap(find.textContaining('恢复与核验'));
  await tester.pumpAndSettle();
  return store;
}

void main() {
  testWidgets('打开未确认投递时真的请求副作用明细并渲染出来', (tester) async {
    final backend = _Backend([
      {
        'tool_name': 'write_file',
        'status': 'uncertain',
        'policy': 'uncertain_only',
        'error': 'process killed mid-write',
      },
    ]);

    await _pumpTasks(tester, backend);

    expect(backend.effectRequests.length, 1, reason: '选中投递后必须请求 GET /recovery/{id}/effects');
    expect(find.text('外部副作用（1）'), findsOneWidget);
    expect(find.textContaining('write_file · uncertain'), findsOneWidget);
    expect(find.textContaining('1 条未完成/未知'), findsOneWidget);
  });

  testWidgets('重新排队前把副作用风险写进确认框，确认后发出 resolve 请求', (tester) async {
    final backend = _Backend([
      {'tool_name': 'write_file', 'status': 'uncertain', 'policy': 'uncertain_only'},
    ]);

    await _pumpTasks(tester, backend);
    await tester.tap(find.text('重新排队'));
    await tester.pumpAndSettle();

    expect(find.textContaining('write_file(uncertain)'), findsOneWidget);
    expect(find.textContaining('请先到外部系统核实'), findsOneWidget);

    await tester.tap(find.text('确认'));
    await tester.pumpAndSettle();

    expect(backend.resolveRequests.length, 1);
    final body = jsonDecode(backend.resolveRequests.first.body) as Map<String, dynamic>;
    expect(body['action'], 'requeue');
    expect(body['force'], false);
  });

  testWidgets('没有副作用记录时明确说明可安全重投', (tester) async {
    final backend = _Backend([]);

    await _pumpTasks(tester, backend);

    expect(find.text('外部副作用（0）'), findsOneWidget);
    expect(find.textContaining('无记录'), findsOneWidget);

    await tester.tap(find.text('重新排队'));
    await tester.pumpAndSettle();
    expect(find.textContaining('没有记录到外部副作用'), findsOneWidget);
  });

  testWidgets('取消确认框不会发出任何 resolve 请求', (tester) async {
    final backend = _Backend([]);

    await _pumpTasks(tester, backend);
    await tester.tap(find.text('重新排队'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('取消'));
    await tester.pumpAndSettle();

    expect(backend.resolveRequests, isEmpty);
  });
}
