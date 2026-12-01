import 'dart:convert';

import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'package:agent_workbench_ui/core/api_client.dart';
import 'package:agent_workbench_ui/core/app_store.dart';
import 'package:agent_workbench_ui/core/backend_supervisor.dart';
import 'package:agent_workbench_ui/ui/dialogs/system_diagnostics_dialog.dart';
import 'package:agent_workbench_ui/ui/pages/settings_page.dart';

/// R2-G11：系统诊断（进程身份 / 运行统计 / 崩溃日志）。
class _Backend {
  _Backend({this.websocketDropped = 0, this.crashes = const [], this.fail = false});

  final int websocketDropped;
  final List<Map<String, dynamic>> crashes;
  final bool fail;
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
    if (path == '/system/info') {
      payload = {
        'pid': 4321,
        'host': '127.0.0.1',
        'port': 8765,
        'version': '2.6.0',
        'started_at': '2026-12-01T02:03:04Z',
        'uptime_ms': 3725000,
        'data_dir': 'C:/aw/data',
        'log_dir': 'C:/aw/logs',
        'parent_pid': 987,
        'ready': true,
        'ws_clients': 2,
        'db_version': 6,
      };
    } else if (path == '/system/stats') {
      payload = {
        'sessions': 12,
        'tasks': 34,
        'ws_clients': 2,
        'ws_backlog': 5,
        'ws_dropped': websocketDropped,
      };
    } else if (path == '/system/crash') {
      payload = {'items': crashes, 'total': crashes.length};
    } else if (path == '/harness/guard/settings') {
      payload = {'write': true};
    } else if (request.method == 'GET') {
      payload = {'items': <dynamic>[]};
    } else {
      payload = {'ok': true};
    }
    if (fail && path.startsWith('/system/')) {
      return http.Response('{"detail":"boom"}', 500, headers: {'content-type': 'application/json'});
    }
    return http.Response(
      jsonEncode(payload),
      200,
      headers: {'content-type': 'application/json; charset=utf-8'},
    );
  }

  int count(String method, String path) =>
      requests.where((r) => r.method == method && r.url.path == path).length;
}

Future<AppStore> _store(_Backend backend) async {
  final store = AppStore(supervisor: BackendSupervisor());
  store.attachApi(backend.client());
  return store;
}

Future<void> _pump(WidgetTester tester, _Backend backend) async {
  tester.view.physicalSize = const Size(1400, 1300);
  tester.view.devicePixelRatio = 1.0;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);

  await tester.pumpWidget(
    MaterialApp(home: SystemDiagnosticsDialog(store: await _store(backend))),
  );
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('打开诊断即真实请求 info/stats/crash 三个接口', (tester) async {
    final backend = _Backend();
    await _pump(tester, backend);

    expect(backend.count('GET', '/system/info'), 1);
    expect(backend.count('GET', '/system/stats'), 1);
    expect(backend.count('GET', '/system/crash'), 1);
  });

  testWidgets('进程页展示真实 PID、版本、数据库迁移版本与运行时长', (tester) async {
    final backend = _Backend();
    await _pump(tester, backend);

    expect(find.text('4321'), findsOneWidget);
    expect(find.text('987'), findsOneWidget);
    expect(find.text('127.0.0.1:8765'), findsWidgets);
    expect(find.text('2.6.0'), findsOneWidget);
    expect(find.text('已就绪'), findsOneWidget);
    expect(find.text('Migration 6'), findsOneWidget);
    // 3725s = 1h 2m 5s
    expect(find.text('1h 2m 5s'), findsOneWidget);
    expect(find.text('C:/aw/data'), findsOneWidget);
  });

  testWidgets('统计页展示会话/任务数与 WebSocket 队列', (tester) async {
    final backend = _Backend();
    await _pump(tester, backend);
    await tester.tap(find.text('运行统计'));
    await tester.pumpAndSettle();

    expect(find.text('12'), findsOneWidget);
    expect(find.text('34'), findsOneWidget);
    expect(find.text('5'), findsOneWidget);
    // 丢弃为 0 时不出现警示
    expect(find.textContaining('被丢弃'), findsNothing);
  });

  testWidgets('WebSocket 有丢弃事件时给出警示而不是静默显示 0', (tester) async {
    final backend = _Backend(websocketDropped: 7);
    await _pump(tester, backend);
    await tester.tap(find.text('运行统计'));
    await tester.pumpAndSettle();

    expect(find.text('7'), findsOneWidget);
    expect(find.textContaining('已有 7 条事件因客户端消费不过来被丢弃'), findsOneWidget);
  });

  testWidgets('崩溃日志逐条显示事件名与错误内容', (tester) async {
    final backend = _Backend(crashes: [
      {
        'ts': '2026-12-01T02:10:00.123Z',
        'side': 'backend',
        'cat': 'crash',
        'event': 'backend_crash',
        'error': 'RuntimeError: turn loop died',
        'session_id': 's9',
      },
      {
        'ts': '2026-12-01T02:20:00.456Z',
        'side': 'backend',
        'cat': 'crash',
        'event': 'ws_crash',
        'error': 'ConnectionResetError: 10054',
      },
    ]);
    await _pump(tester, backend);
    await tester.tap(find.textContaining('崩溃日志'));
    await tester.pumpAndSettle();

    expect(find.text('崩溃日志 (2)'), findsOneWidget);
    expect(find.text('backend_crash'), findsOneWidget);
    expect(find.text('ws_crash'), findsOneWidget);
    expect(find.text('RuntimeError: turn loop died'), findsOneWidget);
    expect(find.text('ConnectionResetError: 10054'), findsOneWidget);
    expect(find.text('session=s9'), findsOneWidget);
  });

  testWidgets('没有崩溃记录时明确说没有，不伪造条目', (tester) async {
    final backend = _Backend();
    await _pump(tester, backend);
    await tester.tap(find.text('崩溃日志 (0)'));
    await tester.pumpAndSettle();

    expect(find.textContaining('最近没有崩溃记录'), findsOneWidget);
  });

  testWidgets('接口失败时显示错误并可重试，不渲染成空统计', (tester) async {
    final backend = _Backend(fail: true);
    await _pump(tester, backend);

    expect(find.textContaining('读取系统信息失败'), findsOneWidget);
    expect(find.text('进程信息不可用'), findsOneWidget);
    // 失败时不出现"已就绪"这种由默认值伪装的健康状态
    expect(find.text('已就绪'), findsNothing);

    await tester.tap(find.text('重试'));
    await tester.pumpAndSettle();
    expect(backend.count('GET', '/system/info'), 2);
  });

  testWidgets('设置页后端进程卡片可打开系统诊断', (tester) async {
    final backend = _Backend();
    tester.view.physicalSize = const Size(1500, 1600);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: SettingsPage(store: await _store(backend), isDark: true, onToggleTheme: () {}),
        ),
      ),
    );
    await tester.pumpAndSettle();

    // 后端进程卡片在设置页最底部，需要滚动到可视区再点。
    await tester.dragUntilVisible(
      find.text('系统诊断'),
      find.byType(ListView).first,
      const Offset(0, -260),
    );
    await tester.pumpAndSettle();

    await tester.tap(find.text('系统诊断'));
    await tester.pumpAndSettle();

    expect(backend.count('GET', '/system/info'), 1);
    expect(find.text('系统诊断'), findsWidgets);
    expect(find.text('Migration 6'), findsOneWidget);
  });
}
