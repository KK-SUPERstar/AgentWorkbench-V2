import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';

import 'package:agent_workbench_ui/core/api_client.dart';
import 'package:agent_workbench_ui/core/app_store.dart';
import 'package:agent_workbench_ui/core/backend_supervisor.dart';
import 'package:agent_workbench_ui/ui/dialogs/new_session_dialog.dart';

/// 回归：Web/Native 路线的占位模型（web-browser / codex-app-server）不在
/// `/models/api` 列表里。切回 API Agent 时若仍把它当 DropdownButton 的 value，
/// Flutter 会断言崩溃（红线报错：There should be exactly one item with
/// [DropdownButton]'s value: web-browser）。
class _Backend {
  final List<http.Request> requests = [];

  ApiClient client() => ApiClient(
        baseUrl: 'http://127.0.0.1:9',
        token: 'test-token',
        clientFactory: () => MockClient(_handle),
      );

  Future<http.Response> _handle(http.Request request) async {
    requests.add(request);
    Object? body;
    switch ('${request.method} ${request.url.path}') {
      case 'GET /models/api':
        body = {
          'items': [
            {'id': 'm1', 'display_name': 'GPT-4o', 'model_id': 'gpt-4o', 'provider': 'openai'},
          ],
        };
      case 'GET /agents':
        body = {'items': <Object>[]};
      case 'GET /web-accounts':
        body = {'items': <Object>[]};
      case 'POST /models/ensure/web':
        body = {'id': 'web-browser', 'display_name': 'Web（浏览器账号）', 'model_id': 'web-session'};
      default:
        body = {'items': <Object>[]};
    }
    return http.Response(jsonEncode(body), 200,
        headers: {'content-type': 'application/json; charset=utf-8'});
  }
}

void main() {
  testWidgets('Web Agent 切回 API Agent 后模型下拉仍可用，不再断言崩溃', (tester) async {
    tester.view.physicalSize = const Size(1500, 1100);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    final backend = _Backend();
    final store = AppStore(supervisor: BackendSupervisor());
    store.attachApi(backend.client());

    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: MediaQuery(
            data: MediaQueryData.fromView(tester.view)
                .copyWith(textScaler: const TextScaler.linear(0.85)),
            child: NewSessionDialog(store: store),
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();

    // 选 Web Agent：内部会把 _modelId 设成占位 id 'web-browser'。
    await tester.tap(find.text('Web Agent'));
    await tester.pumpAndSettle();
    expect(backend.requests.any((r) => r.url.path == '/models/ensure/web'), isTrue,
        reason: '选 Web Agent 必须真实调用 ensure/web');

    // 切回 API Agent：模型下拉重新出现，value 必须落到可选模型上。
    await tester.tap(find.text('API Agent'));
    await tester.pumpAndSettle();

    // 已知噪声：Dropdown 菜单的 ListTile/ColoredBox 提示会成批抛出，
    // 这里只关心「value 找不到 item」这一类致命断言。
    final failures = <String>[];
    Object? pending;
    while ((pending = tester.takeException()) != null) {
      failures.add(pending.toString());
    }
    expect(
      failures.where((f) => f.contains('exactly one item with') || f.contains('DropdownButton')),
      isEmpty,
      reason: '切换路线不得触发 DropdownButton 值失配断言',
    );
    expect(find.textContaining('GPT-4o'), findsWidgets, reason: '模型下拉应回落到真实可选模型');
  });
}
