import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'package:agent_workbench_ui/core/api_client.dart';
import 'package:agent_workbench_ui/core/app_store.dart';
import 'package:agent_workbench_ui/core/backend_supervisor.dart';
import 'package:agent_workbench_ui/ui/dialogs/session_diagnostics_dialog.dart';
import 'package:agent_workbench_ui/ui/pages/settings_page.dart';

/// R2-G10：引擎级设置与预算/用量视图。
class _Backend {
  _Backend({
    this.costStatus = 'known',
    this.costUsd = 0.42,
    this.engineSettings = const {'policy': 'strict', 'max_rounds': 3},
  });

  final String costStatus;
  final double? costUsd;
  final Map<String, dynamic> engineSettings;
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
    if (path == '/harness/budget/session/s1') {
      payload = {
        'scope_kind': 'session',
        'scope_id': 's1',
        'input_tokens': 1200,
        'output_tokens': 300,
        'cache_read_tokens': 100,
        'cache_write_tokens': 0,
        'cost_usd': costUsd,
        'cost_status': costStatus,
        'requests': 4,
        'by_provider': {
          'doubao': {
            'input_tokens': 1200,
            'output_tokens': 300,
            'requests': 4,
            'cost_usd': costUsd,
            'cost_status': costStatus,
          },
        },
        'by_model': {
          'seed-1.6': {
            'input_tokens': 1200,
            'output_tokens': 300,
            'requests': 4,
            'cost_usd': costUsd,
            'cost_status': costStatus,
          },
        },
      };
    } else if (path == '/harness/usage/session/s1') {
      payload = {
        'doubao': {
          'input_tokens': 1200,
          'output_tokens': 300,
          'requests': 4,
          'cost_usd': costUsd,
          'cost_status': costStatus,
        },
      };
    } else if (path == '/harness/settings/guard' && method == 'GET') {
      payload = engineSettings;
    } else if (path.startsWith('/harness/settings/') && method == 'PUT') {
      payload = {'ok': true};
    } else if (path == '/sessions/s1/events' ||
        path == '/sessions/s1/tool-calls' ||
        path == '/sessions/s1/signals') {
      payload = {'items': <dynamic>[]};
    } else if (path == '/sessions/s1/errors') {
      payload = {'latest': null, 'items': <dynamic>[]};
    } else if (path == '/sessions/s1/pending') {
      payload = {'pending': 0};
    } else if (path == '/models' || path == '/web-accounts') {
      payload = {'items': <dynamic>[]};
    } else if (path == '/codex/accounts') {
      payload = {'ok': true, 'items': <dynamic>[]};
    } else if (path == '/settings') {
      payload = {'theme': 'dark'};
    } else if (path == '/harness/tools') {
      payload = {'items': <dynamic>[]};
    } else if (path == '/harness/guard/events') {
      payload = {'items': <dynamic>[]};
    } else if (path == '/harness/guard/settings') {
      payload = {'write': true};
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

  http.Request? lastPut() {
    final hits = requests.where((r) => r.method == 'PUT' && r.url.path.startsWith('/harness/settings/'));
    return hits.isEmpty ? null : hits.last;
  }
}

Future<AppStore> _store(_Backend backend) async {
  final store = AppStore(supervisor: BackendSupervisor());
  store.attachApi(backend.client());
  return store;
}

Future<void> _pumpDiagnostics(WidgetTester tester, _Backend backend) async {
  tester.view.physicalSize = const Size(1600, 1200);
  tester.view.devicePixelRatio = 1.0;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);

  await tester.pumpWidget(
    MaterialApp(
      home: SessionDiagnosticsDialog(store: await _store(backend), sessionId: 's1', sessionName: '会话一'),
    ),
  );
  await tester.pumpAndSettle();
  await tester.tap(find.text('用量与预算'));
  await tester.pumpAndSettle();
}

Future<void> _pumpSettings(WidgetTester tester, _Backend backend) async {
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
}

void main() {
  testWidgets('诊断面板会按会话作用域拉预算与用量', (tester) async {
    final backend = _Backend();
    await _pumpDiagnostics(tester, backend);

    expect(backend.count('GET', '/harness/budget/session/s1'), 1);
    expect(backend.count('GET', '/harness/usage/session/s1'), 1);
    expect(find.textContaining('session / s1'), findsOneWidget);
    expect(find.text('1200'), findsOneWidget);
    expect(find.text('300'), findsOneWidget);
    expect(find.textContaining('\$0.42'), findsWidgets);
  });

  testWidgets('成本状态未知时不显示成 0 美元', (tester) async {
    final backend = _Backend(costStatus: 'unknown', costUsd: null);
    await _pumpDiagnostics(tester, backend);

    expect(find.textContaining('未知（无价格记录，不按 0 计算）'), findsOneWidget);
    expect(find.textContaining('\$0'), findsNothing);
  });

  testWidgets('成本部分已知时注明部分记录缺价格', (tester) async {
    final backend = _Backend(costStatus: 'partial', costUsd: 0.1);
    await _pumpDiagnostics(tester, backend);

    expect(find.textContaining('部分记录缺价格'), findsOneWidget);
  });

  testWidgets('设置页默认读取 guard 引擎并按真实键渲染', (tester) async {
    final backend = _Backend();
    await _pumpSettings(tester, backend);

    expect(backend.count('GET', '/harness/settings/guard'), 1);
    expect(find.text('引擎设置'), findsOneWidget);
    expect(find.text('policy'), findsOneWidget);
    expect(find.text('max_rounds'), findsOneWidget);
    expect(find.textContaining('2 个键'), findsOneWidget);
  });

  testWidgets('编辑引擎设置按 JSON 解析后发 PUT', (tester) async {
    final backend = _Backend();
    await _pumpSettings(tester, backend);

    await tester.tap(find.widgetWithText(TextButton, '编辑').first);
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField).last, '7');
    await tester.tap(find.text('保存'));
    await tester.pumpAndSettle();

    final request = backend.lastPut();
    expect(request, isNotNull);
    final body = jsonDecode(request!.body) as Map<String, dynamic>;
    expect(body['key'], 'max_rounds');
    expect(body['value'], 7, reason: '数字必须按 JSON 解析成数字，不能写成字符串');
  });

  testWidgets('非法 JSON 不发 PUT，并说明是哪一步失败', (tester) async {
    final backend = _Backend();
    await _pumpSettings(tester, backend);

    await tester.tap(find.widgetWithText(TextButton, '编辑').first);
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField).last, 'not-json');
    await tester.tap(find.text('保存'));
    await tester.pumpAndSettle();

    expect(backend.lastPut(), isNull);
    expect(find.textContaining('值不是合法 JSON'), findsOneWidget);
  });
}
