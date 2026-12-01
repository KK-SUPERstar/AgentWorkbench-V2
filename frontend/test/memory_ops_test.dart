import 'dart:convert';

import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'package:agent_workbench_ui/core/api_client.dart';
import 'package:agent_workbench_ui/core/app_store.dart';
import 'package:agent_workbench_ui/core/backend_supervisor.dart';
import 'package:agent_workbench_ui/ui/pages/memory_page.dart';

/// 证明「用户在记忆页做的操作真的发出了对应请求」：空间详情、跨空间检索、
/// 记忆文件总览三条 R2-G6 缺口各自的入口都走生产代码。
///
/// `MockClient` 只替换 socket，URL 拼接、query 编码、状态码分支和 JSON 解码
/// 仍由 `ApiClient` 完成。
class _Backend {
  _Backend({
    this.files = const [
      {
        'path': '/memories/project-main/AgentWorkbench/MEMORY.md',
        'scope': 'project-main',
        'name': 'MEMORY.md',
        'content': '# 项目记忆\n第一条约束',
        'version': '3',
      },
    ],
  });

  final List<Map<String, dynamic>> spaces = const [
    {'id': 's1', 'name': '项目空间', 'kind': 'project'},
    {'id': 's2', 'name': '会话空间', 'kind': 'session'},
  ];
  final List<Map<String, dynamic>> hits = const [
    {'space_id': 's2', 'title': '历史决策：只用真实后端'},
  ];
  final List<Map<String, dynamic>> files;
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
    dynamic payload;
    if (method == 'GET' && path == '/memory/spaces') {
      payload = {'items': spaces};
    } else if (method == 'GET' && path == '/memory/spaces/s1') {
      payload = {
        'id': 's1',
        'name': '项目空间',
        'kind': 'project',
        'status': 'active',
        'owner_id': 'owner-1',
        'created_at': '2026-11-30T02:00:00+00:00',
      };
    } else if (method == 'GET' && path == '/memory/spaces/s2') {
      payload = {
        'id': 's2',
        'name': '会话空间',
        'kind': 'session',
        'status': 'archived',
        'owner_id': 'owner-2',
        'created_at': '2026-11-29T02:00:00+00:00',
      };
    } else if (method == 'GET' && path == '/memory/search') {
      payload = {'items': hits};
    } else if (method == 'GET' && path == '/memory/files') {
      payload = {'items': files};
    } else if (method == 'GET' && path.startsWith('/memory/files/')) {
      payload = {'scope': path.split('/').last, 'name': 'MEMORY.md', 'content': '# 正文'};
    } else if (method == 'GET' && path == '/memory/scopes') {
      payload = {
        'items': [
          {'scope': 'project-main', 'label': '项目主空间'},
        ],
      };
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

  int count(String method, String path) =>
      requests.where((r) => r.method == method && r.url.path == path).length;

  Iterable<http.Request> get searchRequests =>
      requests.where((r) => r.method == 'GET' && r.url.path == '/memory/search');
}

Future<void> _pumpMemory(WidgetTester tester, _Backend backend) async {
  tester.view.physicalSize = const Size(1800, 1200);
  tester.view.devicePixelRatio = 1.0;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);

  final store = AppStore(supervisor: BackendSupervisor());
  store.attachApi(backend.client());

  await tester.pumpWidget(
    MaterialApp(home: Scaffold(body: MemoryPage(store: store))),
  );
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('进入记忆页会拉取选中空间的详情并显示归属与状态', (tester) async {
    final backend = _Backend();
    await _pumpMemory(tester, backend);

    expect(backend.count('GET', '/memory/spaces/s1'), 1,
        reason: '默认选中第一个空间，必须请求 GET /memory/spaces/{id}');
    expect(find.textContaining('状态 active'), findsOneWidget);
    expect(find.textContaining('归属 owner-1'), findsOneWidget);
  });

  testWidgets('点击另一个空间会把详情请求切到该空间', (tester) async {
    final backend = _Backend();
    await _pumpMemory(tester, backend);

    await tester.tap(find.text('会话空间'));
    await tester.pumpAndSettle();

    expect(backend.count('GET', '/memory/spaces/s2'), 1);
    expect(find.textContaining('状态 archived'), findsOneWidget);
    expect(find.textContaining('归属 owner-2'), findsOneWidget);
    expect(find.textContaining('状态 active'), findsNothing,
        reason: '切换空间后不能残留上一个空间的详情');
  });

  testWidgets('搜索框提交后发出跨空间检索请求并渲染命中', (tester) async {
    final backend = _Backend();
    await _pumpMemory(tester, backend);

    await tester.enterText(find.widgetWithText(TextField, '搜索条目'), '幂等');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await tester.pumpAndSettle();

    expect(backend.searchRequests.length, 1, reason: '提交搜索必须请求 GET /memory/search');
    expect(backend.searchRequests.first.url.queryParameters['q'], '幂等');
    expect(find.textContaining('跨空间命中 1 条'), findsOneWidget);
    expect(find.textContaining('历史决策：只用真实后端'), findsOneWidget);
  });

  testWidgets('点命中项会跳到其所属空间并清空命中列表', (tester) async {
    final backend = _Backend();
    await _pumpMemory(tester, backend);

    await tester.enterText(find.widgetWithText(TextField, '搜索条目'), '幂等');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await tester.pumpAndSettle();
    await tester.tap(find.textContaining('历史决策：只用真实后端'));
    await tester.pumpAndSettle();

    expect(backend.count('GET', '/memory/spaces/s2'), 1);
    expect(find.textContaining('跨空间命中'), findsNothing);
    expect(find.textContaining('状态 archived'), findsOneWidget);
  });

  testWidgets('文件页签列出 MEMORY.md 并说明字数', (tester) async {
    final backend = _Backend();
    await _pumpMemory(tester, backend);

    await tester.tap(find.text('文件'));
    await tester.pumpAndSettle();

    expect(backend.count('GET', '/memory/files'), 1);
    expect(find.text('MEMORY.md'), findsOneWidget);
    expect(find.textContaining('project-main · 12 字'), findsOneWidget);
  });

  testWidgets('从文件页签打开某个 scope 会进入编辑对话框并读回内容', (tester) async {
    final backend = _Backend();
    await _pumpMemory(tester, backend);

    await tester.tap(find.text('文件'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('打开'));
    await tester.pumpAndSettle();

    expect(find.text('记忆文件（MEMORY.md）'), findsOneWidget);
    expect(backend.count('GET', '/memory/files/project-main'), 1);
    expect(find.text('# 正文'), findsOneWidget);
    expect(find.text('已加载 4 字符'), findsOneWidget);
  });

  testWidgets('没有记忆文件时给出空态而不是空白列表', (tester) async {
    final backend = _Backend(files: const []);
    await _pumpMemory(tester, backend);

    await tester.tap(find.text('文件'));
    await tester.pumpAndSettle();

    expect(find.text('还没有写入任何记忆文件'), findsOneWidget);
    expect(find.textContaining('0 个 MEMORY.md 文件'), findsOneWidget);
  });
}
