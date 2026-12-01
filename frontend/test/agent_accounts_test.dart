import 'dart:convert';

import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'package:agent_workbench_ui/core/api_client.dart';
import 'package:agent_workbench_ui/core/app_store.dart';
import 'package:agent_workbench_ui/core/backend_supervisor.dart';
import 'package:agent_workbench_ui/ui/dialogs/accounts_dialog.dart';
import 'package:agent_workbench_ui/ui/dialogs/agent_dialog.dart';

class _Backend {
  _Backend();

  final List<http.Request> requests = [];
  bool archived = false;
  bool busyW1 = true;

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
    Object payload;
    if (path == '/agents') {
      payload = {
        'items': [
          {
            'id': 'a1',
            'name': '迁移助手',
            'role': 'worker',
            'adapter_type': 'api',
            'archived': archived,
          },
        ],
      };
    } else if (path == '/agents/a1') {
      payload = {
        'id': 'a1',
        'name': '迁移助手',
        'role': 'worker',
        'adapter_type': 'api',
        'archived': archived,
        'created_at': '2026-11-01T00:00:00Z',
        'updated_at': '2026-12-01T03:00:00Z',
      };
    } else if (path == '/agents/a1/archive') {
      archived = true;
      payload = {'ok': true};
    } else if (path == '/agents/a1/unarchive') {
      archived = false;
      payload = {'ok': true};
    } else if (path == '/models/api') {
      payload = {'items': <dynamic>[]};
    } else if (path == '/web-accounts') {
      payload = {
        'items': [
          {'id': 'w1', 'label': '工作号', 'url': 'http://a', 'platform': 'chatgpt'},
          {'id': 'w2', 'label': '备用号', 'url': 'http://b', 'platform': 'open-webui'},
        ],
      };
    } else if (path == '/web-accounts/w1/busy') {
      payload = {'account_id': 'w1', 'busy': busyW1};
    } else if (path == '/web-accounts/w2/busy') {
      payload = {'account_id': 'w2', 'busy': false};
    } else if (path == '/codex/accounts') {
      payload = {'ok': false, 'error': '测试未配置'};
    } else {
      payload = {'items': <dynamic>[], 'ok': true};
    }
    return http.Response(
      jsonEncode(payload),
      200,
      headers: {'content-type': 'application/json; charset=utf-8'},
    );
  }
}

Future<void> _open(WidgetTester tester, AppStore store, Widget Function() builder) async {
  tester.view.physicalSize = const Size(1600, 1200);
  tester.view.devicePixelRatio = 1.0;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);

  await tester.pumpWidget(
    MaterialApp(
      home: Scaffold(
        body: Builder(
          builder: (context) => TextButton(
            onPressed: () => showDialog<void>(context: context, builder: (_) => builder()),
            child: const Text('打开'),
          ),
        ),
      ),
    ),
  );
  await tester.tap(find.text('打开'));
  await tester.pumpAndSettle();
}

void main() {
  late _Backend backend;
  late AppStore store;

  setUp(() {
    backend = _Backend();
    store = AppStore(supervisor: BackendSupervisor());
    store.attachApi(backend.client());
  });

  testWidgets('选中 Agent 时真实读取详情并显示创建/更新时间', (tester) async {
    await _open(tester, store, () => AgentManagerDialog(store: store));

    expect(backend.count('GET', '/agents/a1'), 1);
    expect(find.text('创建'), findsOneWidget);
    expect(find.text('更新'), findsOneWidget);
  });

  testWidgets('归档走确定的路由，不再拼三元路径', (tester) async {
    await _open(tester, store, () => AgentManagerDialog(store: store));

    await tester.tap(find.text('归档'));
    await tester.pumpAndSettle();
    expect(backend.count('POST', '/agents/a1/archive'), 1);

    await tester.tap(find.text('取消归档'));
    await tester.pumpAndSettle();
    expect(backend.count('POST', '/agents/a1/unarchive'), 1);
  });

  testWidgets('账号列表显示后端返回的占用状态', (tester) async {
    await _open(tester, store, () => AccountsDialog(store: store));

    expect(backend.count('GET', '/web-accounts/w1/busy'), 1);
    expect(backend.count('GET', '/web-accounts/w2/busy'), 1);
    expect(find.text('占用中'), findsOneWidget);
  });

  testWidgets('删除占用中的账号先确认，取消则不删', (tester) async {
    await _open(tester, store, () => AccountsDialog(store: store));

    await tester.tap(find.text('删除').first);
    await tester.pumpAndSettle();

    expect(find.text('账号正在使用中'), findsOneWidget);
    expect(backend.count('DELETE', '/web-accounts/w1'), 0);

    await tester.tap(find.text('取消'));
    await tester.pumpAndSettle();
    expect(backend.count('DELETE', '/web-accounts/w1'), 0);
  });

  testWidgets('确认删除才真的发出 DELETE', (tester) async {
    await _open(tester, store, () => AccountsDialog(store: store));

    await tester.tap(find.text('删除').first);
    await tester.pumpAndSettle();
    await tester.tap(find.text('仍然删除'));
    await tester.pumpAndSettle();

    expect(backend.count('DELETE', '/web-accounts/w1'), 1);
  });
}
