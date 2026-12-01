import 'dart:convert';

import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'package:agent_workbench_ui/core/api_client.dart';
import 'package:agent_workbench_ui/core/app_store.dart';
import 'package:agent_workbench_ui/core/backend_supervisor.dart';
import 'package:agent_workbench_ui/ui/dialogs/session_diagnostics_dialog.dart';

/// 证明「用户打开诊断面板」这一步真的向后端要了三份数据，而不是画了个空壳。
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
    Object payload;
    if (path == '/sessions/s1/events') {
      payload = {
        'items': [
          {
            'kind': 'tool_call_started',
            'tool_name': 'write_file',
            'status': 'running',
            'payload': {'path': 'notes.md'},
            'created_at': '2026-12-01T02:00:00Z',
          },
          {
            'kind': 'turn_finished',
            'status': 'completed',
            'payload': <String, dynamic>{},
            'created_at': '2026-12-01T02:01:00Z',
          },
        ],
      };
    } else if (path == '/sessions/s1/errors') {
      payload = {
        'items': [
          {
            'category': 'RateLimit',
            'code': 'rate_limited',
            'http_status': 429,
            'retryable': true,
            'turn_id': 't1',
            'created_at': '2026-12-01T01:00:00Z',
          },
        ],
        'latest': {
          'category': 'RateLimit',
          'code': 'rate_limited',
          'http_status': 429,
          'retryable': true,
          'turn_id': 't1',
          'created_at': '2026-12-01T01:00:00Z',
        },
      };
    } else if (path == '/sessions/s1/pending') {
      payload = {'session_id': 's1', 'pending': 3};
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

  Future<void> open(WidgetTester tester) async {
    tester.view.physicalSize = const Size(1400, 1000);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    final store = AppStore(supervisor: BackendSupervisor());
    store.attachApi(backend.client());

    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: Builder(
            builder: (context) => TextButton(
              onPressed: () => showSessionDiagnostics(
                context,
                store: store,
                sessionId: 's1',
                sessionName: '演示会话',
              ),
              child: const Text('打开诊断'),
            ),
          ),
        ),
      ),
    );
    await tester.tap(find.text('打开诊断'));
    await tester.pumpAndSettle();
  }

  testWidgets('打开面板就真的拉事件、错误与待处理计数', (tester) async {
    await open(tester);

    expect(backend.count('GET', '/sessions/s1/events'), 1);
    expect(backend.count('GET', '/sessions/s1/errors'), 1);
    expect(backend.count('GET', '/sessions/s1/pending'), 1);
    expect(find.text('会话诊断'), findsOneWidget);
    expect(find.text('tool_call_started'), findsOneWidget);
    expect(find.text('write_file'), findsOneWidget);
    expect(find.textContaining('path=notes.md'), findsOneWidget);
  });

  testWidgets('错误页展示最近失败与分类，并标明可重试', (tester) async {
    await open(tester);
    await tester.tap(find.textContaining('错误 ('));
    await tester.pumpAndSettle();

    expect(find.textContaining('最近一次失败 · RateLimit'), findsOneWidget);
    expect(find.textContaining('HTTP 429'), findsOneWidget);
    expect(find.text('可重试'), findsWidgets);
  });

  testWidgets('待处理页用后端真实计数，而不是本地推断', (tester) async {
    await open(tester);
    await tester.tap(find.text('待处理'));
    await tester.pumpAndSettle();

    expect(find.text('待消费投递'), findsOneWidget);
    expect(find.text('3'), findsOneWidget);
    expect(find.textContaining('不代表会话空闲'), findsOneWidget);
  });

  testWidgets('点重新读取会再发一轮请求', (tester) async {
    await open(tester);
    expect(backend.count('GET', '/sessions/s1/events'), 1);

    await tester.tap(find.byTooltip('重新读取'));
    await tester.pumpAndSettle();

    expect(backend.count('GET', '/sessions/s1/events'), 2);
  });

  testWidgets('后端报错时显示错误并可重试，不静默空列表', (tester) async {
    final failing = ApiClient(
      baseUrl: 'http://127.0.0.1:9',
      token: 'test-token',
      clientFactory: () => MockClient((request) async {
        backend.requests.add(request);
        return http.Response(
          jsonEncode({
            'error': {'code': 'boom', 'message': '诊断数据读取失败'},
          }),
          500,
          headers: {'content-type': 'application/json; charset=utf-8'},
        );
      }),
    );

    tester.view.physicalSize = const Size(1400, 1000);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    final store = AppStore(supervisor: BackendSupervisor());
    store.attachApi(failing);

    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: SessionDiagnosticsDialog(store: store, sessionId: 's1', sessionName: '演示会话'),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.textContaining('boom'), findsOneWidget);
    expect(find.text('重试'), findsOneWidget);
  });
}
