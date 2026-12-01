import 'dart:convert';

import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'package:agent_workbench_ui/core/api_client.dart';
import 'package:agent_workbench_ui/core/app_store.dart';
import 'package:agent_workbench_ui/core/backend_supervisor.dart';
import 'package:agent_workbench_ui/core/models.dart';
import 'package:agent_workbench_ui/ui/dialogs/session_info_dialog.dart';

/// R2-G7：会话信息与生命周期动作。四个接口此前无入口，这里证明每个
/// 用户动作真的打到了对应路由（MockClient 只替换 socket，其余走生产代码）。
class _Backend {
  _Backend({this.archived = false, this.failDetail = false, this.supervisor});

  final bool archived;
  final bool failDetail;
  final Map<String, dynamic>? supervisor;
  final List<http.Request> requests = [];
  Map<String, dynamic> _session = {};

  ApiClient client() => ApiClient(
        baseUrl: 'http://127.0.0.1:9',
        token: 'test-token',
        clientFactory: () => MockClient(_handle),
      );

  Map<String, dynamic> get _base => {
        'id': 's1',
        'name': '旧名字',
        'status': 'idle',
        'adapter_type': 'pydantic_ai',
        'workspace_path': 'G:/work',
        'agent_id': 'agent-1',
        'memory_enabled': false,
        'archived': archived,
        'updated_at': DateTime.now().toUtc().subtract(const Duration(hours: 2)).toIso8601String(),
        'model_snapshot': {'display_name': '豆包 Seed'},
      };

  Future<http.Response> _handle(http.Request request) async {
    requests.add(request);
    final path = request.url.path;
    final method = request.method;
    _session = _session.isEmpty ? _base : _session;
    dynamic payload;
    if (method == 'GET' && path == '/sessions/s1') {
      if (failDetail) {
        return http.Response(
          jsonEncode({
            'error': {'code': 'internal', 'message': 'boom'},
          }),
          500,
          headers: {'content-type': 'application/json; charset=utf-8'},
        );
      }
      payload = _session;
    } else if (method == 'GET' && path == '/sessions/s1/permissions') {
      payload = {
        'permissions': {'write': true, 'terminal': true},
        'grants': [
          {
            'permission': 'terminal',
            'granted_by': 'user',
            'granted_at': DateTime.now().toUtc().subtract(const Duration(hours: 2)).toIso8601String(),
            'reason': '需要跑测试',
          },
        ],
      };
    } else if (method == 'PATCH' && path == '/sessions/s1') {
      final body = jsonDecode(request.body) as Map<String, dynamic>;
      _session = {..._session, ...body};
      payload = _session;
    } else if (method == 'POST' && path == '/sessions/s1/unarchive') {
      payload = {'ok': true};
    } else if (method == 'GET' && path == '/supervisors/sessions/s1/supervisor') {
      payload = {'session_id': 's1', 'supervisor': supervisor, 'is_supervisor': false};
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

  http.Request? last(String method, String path) {
    final hits = requests.where((r) => r.method == method && r.url.path == path);
    return hits.isEmpty ? null : hits.last;
  }
}

Future<void> _pump(WidgetTester tester, _Backend backend, {VoidCallback? onChanged}) async {
  tester.view.physicalSize = const Size(1400, 1100);
  tester.view.devicePixelRatio = 1.0;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);

  final store = AppStore(supervisor: BackendSupervisor());
  store.attachApi(backend.client());

  await tester.pumpWidget(
    MaterialApp(
      home: Scaffold(
        body: Builder(
          builder: (context) => Center(
            child: FilledButton(
              onPressed: () => showSessionInfo(
                context,
                store: store,
                session: SessionModel(
                  id: 's1',
                  name: '旧名字',
                  status: 'idle',
                  adapterType: 'pydantic_ai',
                  archived: backend.archived,
                ),
                onChanged: onChanged,
              ),
              child: const Text('打开信息'),
            ),
          ),
        ),
      ),
    ),
  );
  await tester.tap(find.text('打开信息'));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('打开面板即请求会话详情与权限明细', (tester) async {
    final backend = _Backend();
    await _pump(tester, backend);

    expect(backend.count('GET', '/sessions/s1'), 1);
    expect(backend.count('GET', '/sessions/s1/permissions'), 1);
    expect(find.text('write 已授予'), findsOneWidget);
    expect(find.text('terminal 已授予'), findsOneWidget);
    expect(find.textContaining('terminal · user'), findsOneWidget);
    expect(find.textContaining('需要跑测试'), findsOneWidget);
  });

  testWidgets('改名保存发出 PATCH 并回显已保存', (tester) async {
    final backend = _Backend();
    var changed = 0;
    await _pump(tester, backend, onChanged: () => changed++);

    await tester.enterText(find.widgetWithText(TextField, '会话名称'), '新名字');
    await tester.tap(find.text('保存名称'));
    await tester.pumpAndSettle();

    final request = backend.last('PATCH', '/sessions/s1');
    expect(request, isNotNull);
    expect(jsonDecode(request!.body)['name'], '新名字');
    expect(find.text('已保存：名称'), findsOneWidget);
    expect(changed, 1, reason: '保存后要让外部刷新会话列表');
  });

  testWidgets('名称没改时不发请求，避免无意义的审计记录', (tester) async {
    final backend = _Backend();
    await _pump(tester, backend);

    await tester.tap(find.text('保存名称'));
    await tester.pumpAndSettle();

    expect(backend.count('PATCH', '/sessions/s1'), 0);
    expect(find.text('名称未变化，未发出请求'), findsOneWidget);
  });

  testWidgets('空名称被拒绝且不发请求', (tester) async {
    final backend = _Backend();
    await _pump(tester, backend);

    await tester.enterText(find.widgetWithText(TextField, '会话名称'), '   ');
    await tester.tap(find.text('保存名称'));
    await tester.pumpAndSettle();

    expect(backend.count('PATCH', '/sessions/s1'), 0);
    expect(find.text('会话名称不能为空'), findsOneWidget);
  });

  testWidgets('切换记忆开关发出 memory_enabled 更新', (tester) async {
    final backend = _Backend();
    await _pump(tester, backend);

    await tester.tap(find.byType(Switch));
    await tester.pumpAndSettle();

    final request = backend.last('PATCH', '/sessions/s1');
    expect(request, isNotNull);
    expect(jsonDecode(request!.body)['memory_enabled'], true);
    expect(find.text('已保存：记忆注入已开启'), findsOneWidget);
  });

  testWidgets('归档会话可恢复，并按勾选带上 restore_subscriptions', (tester) async {
    final backend = _Backend(archived: true);
    await _pump(tester, backend);

    expect(find.text('该会话已归档'), findsOneWidget);
    await tester.drag(find.byType(ListView), const Offset(0, -400));
    await tester.pumpAndSettle();
    await tester.tap(find.byType(Checkbox));
    await tester.pumpAndSettle();
    await tester.tap(find.text('恢复归档'));
    await tester.pumpAndSettle();

    final request = backend.last('POST', '/sessions/s1/unarchive');
    expect(request, isNotNull);
    expect(request!.url.queryParameters['restore_subscriptions'], 'true');
    expect(find.text('已恢复归档，同时恢复了订阅'), findsOneWidget);
  });

  testWidgets('未归档会话不显示恢复按钮', (tester) async {
    final backend = _Backend();
    await _pump(tester, backend);

    expect(find.text('该会话未归档'), findsOneWidget);
    expect(find.text('恢复归档'), findsNothing);
  });

  testWidgets('读取失败时显示错误并可重试，不静默空面板', (tester) async {
    final backend = _Backend(failDetail: true);
    await _pump(tester, backend);

    expect(find.textContaining('500'), findsOneWidget);
    expect(find.byTooltip('重新读取'), findsOneWidget);
    await tester.tap(find.byTooltip('重新读取'));
    await tester.pumpAndSettle();
    expect(backend.count('GET', '/sessions/s1'), 2);
  });

  testWidgets('未绑定监督者时明确说明不会被自动审查', (tester) async {
    final backend = _Backend();
    await _pump(tester, backend);

    expect(backend.count('GET', '/supervisors/sessions/s1/supervisor'), 1);
    expect(find.textContaining('未绑定监督者'), findsOneWidget);
  });

  testWidgets('绑定了监督者时显示名称、模式与审查目标数', (tester) async {
    final backend = _Backend(supervisor: {
      'id': 'sup-1',
      'name': '审查员A',
      'mode': 'remind',
      'enabled': true,
      'auto_pause': true,
      'target_session_ids': ['s1', 's2'],
    });
    await _pump(tester, backend);

    expect(find.textContaining('审查员A'), findsOneWidget);
    expect(find.textContaining('模式 remind'), findsOneWidget);
    expect(find.textContaining('审查 2 个目标会话'), findsOneWidget);
    expect(find.textContaining('自动暂停'), findsOneWidget);
  });
}
