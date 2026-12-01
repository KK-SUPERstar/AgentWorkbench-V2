import 'dart:convert';

import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'package:agent_workbench_ui/core/api_client.dart';
import 'package:agent_workbench_ui/core/app_store.dart';
import 'package:agent_workbench_ui/core/backend_supervisor.dart';
import 'package:agent_workbench_ui/ui/dialogs/session_diagnostics_dialog.dart';
import 'package:agent_workbench_ui/ui/dialogs/trace_logs_dialog.dart';

/// R2-G8：工具调用历史、协作信号、trace 日志反查。三个接口此前都没有入口，
/// 这里证明打开面板/点按钮真的发出对应请求并渲染后端返回。
class _Backend {
  _Backend({
    this.toolCalls = const [
      {
        'id': 'tc1',
        'call_id': 'c1',
        'tool_name': 'write_file',
        'status': 'failed',
        'error': 'permission denied',
        'duration_ms': 12,
        'created_at': '2026-12-01T02:00:00+00:00',
      },
    ],
    this.signals = const [
      {
        'collaboration_id': 'collab-1',
        'session_id': 'peer-1',
        'name': '对端B',
        'status': 'running',
        'pending_deliveries': 2,
        'last_event_kind': 'tool_started',
        'last_event_age_s': 8.4,
        'last_delivery_status': 'delivered',
        'stale': false,
      },
    ],
    this.traceItems = const [
      {
        'ts': '2026-12-01T02:00:01',
        'category': 'agent',
        'level': 'error',
        'event': 'turn_failed',
        'message': 'boom',
      },
      {
        'ts': '2026-12-01T02:00:02',
        'category': 'comm',
        'level': 'info',
        'event': 'http_response',
        'message': 'POST /sessions',
      },
    ],
  });

  final List<Map<String, dynamic>> toolCalls;
  final List<Map<String, dynamic>> signals;
  final List<Map<String, dynamic>> traceItems;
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
    if (path == '/sessions/s1/events') {
      payload = {'items': <dynamic>[]};
    } else if (path == '/sessions/s1/errors') {
      payload = {
        'latest': null,
        'items': [
          {
            'category': 'RateLimit',
            'code': 'HTTP 429',
            'retryable': true,
            'trace_id': 't1',
            'created_at': '2026-12-01T02:00:00+00:00',
          },
        ],
      };
    } else if (path == '/sessions/s1/pending') {
      payload = {'pending': 0};
    } else if (path == '/sessions/s1/tool-calls') {
      payload = {'items': toolCalls};
    } else if (path == '/sessions/s1/signals') {
      payload = {'items': signals};
    } else if (path == '/system/logs/trace/t1') {
      payload = {
        'trace_id': 't1',
        'items': traceItems,
        'total': traceItems.length,
        'by_category': {'agent': 1, 'comm': 1},
      };
    } else if (path.startsWith('/system/logs/trace/')) {
      payload = {'trace_id': 'unknown', 'items': <dynamic>[], 'total': 0, 'by_category': {}};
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
  tester.view.physicalSize = const Size(1600, 1200);
  tester.view.devicePixelRatio = 1.0;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);

  final store = AppStore(supervisor: BackendSupervisor());
  store.attachApi(backend.client());

  await tester.pumpWidget(
    MaterialApp(
      home: SessionDiagnosticsDialog(
        store: store,
        sessionId: 's1',
        sessionName: '会话一',
      ),
    ),
  );
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('打开诊断面板会同时拉取工具调用与协作信号', (tester) async {
    final backend = _Backend();
    await _pump(tester, backend);

    expect(backend.count('/sessions/s1/tool-calls'), 1);
    expect(backend.count('/sessions/s1/signals'), 1);
    expect(find.text('工具调用 (1)'), findsOneWidget);
    expect(find.text('协作信号 (1)'), findsOneWidget);
  });

  testWidgets('工具调用页签显示工具名、状态与失败原因', (tester) async {
    final backend = _Backend();
    await _pump(tester, backend);

    await tester.tap(find.text('工具调用 (1)'));
    await tester.pumpAndSettle();

    expect(find.text('write_file'), findsOneWidget);
    expect(find.text('failed'), findsOneWidget);
    expect(find.textContaining('permission denied'), findsOneWidget);
  });

  testWidgets('工具调用为空时说明只读对话不产生记录', (tester) async {
    final backend = _Backend(toolCalls: const []);
    await _pump(tester, backend);

    await tester.tap(find.text('工具调用 (0)'));
    await tester.pumpAndSettle();

    expect(find.text('该会话没有工具调用记录'), findsOneWidget);
  });

  testWidgets('协作信号页签显示对端、待投递数与 stale 标记', (tester) async {
    final backend = _Backend(signals: const [
      {
        'collaboration_id': 'collab-1',
        'session_id': 'peer-1',
        'name': '对端B',
        'status': 'paused',
        'pending_deliveries': 3,
        'last_event_kind': 'turn_started',
        'last_event_age_s': 120.5,
        'stale': true,
      },
    ]);
    await _pump(tester, backend);

    await tester.tap(find.text('协作信号 (1)'));
    await tester.pumpAndSettle();

    expect(find.text('对端B'), findsOneWidget);
    expect(find.text('待投递 3'), findsOneWidget);
    expect(find.text('stale'), findsOneWidget);
    expect(find.textContaining('turn_started'), findsOneWidget);
  });

  testWidgets('没有协作信号时说明单独会话永远是空的', (tester) async {
    final backend = _Backend(signals: const []);
    await _pump(tester, backend);

    await tester.tap(find.text('协作信号 (0)'));
    await tester.pumpAndSettle();

    expect(find.text('该会话没有协作信号'), findsOneWidget);
  });

  testWidgets('从失败轮次点 trace 日志会按 trace id 反查并显示全部分类', (tester) async {
    final backend = _Backend();
    await _pump(tester, backend);

    await tester.tap(find.text('错误 (1)'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('trace 日志'));
    await tester.pumpAndSettle();

    expect(backend.count('/system/logs/trace/t1'), 1);
    expect(find.byType(TraceLogsDialog), findsOneWidget);
    expect(find.textContaining('2 条记录'), findsOneWidget);
    expect(find.textContaining('agent 1'), findsOneWidget);
    expect(find.textContaining('boom'), findsOneWidget);
    expect(find.textContaining('POST /sessions'), findsOneWidget);
  });

  testWidgets('trace 没有记录时给出空态而不是空白', (tester) async {
    final backend = _Backend(traceItems: const []);
    await _pump(tester, backend);

    await tester.tap(find.text('错误 (1)'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('trace 日志'));
    await tester.pumpAndSettle();

    expect(find.text('该 trace 没有日志记录'), findsOneWidget);
  });
}
