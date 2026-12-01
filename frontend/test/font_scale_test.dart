import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';

import 'package:agent_workbench_ui/core/api_client.dart';
import 'package:agent_workbench_ui/core/app_store.dart';
import 'package:agent_workbench_ui/core/backend_supervisor.dart';
import 'package:agent_workbench_ui/ui/app_store_provider.dart';
import 'package:agent_workbench_ui/ui/font_scaler.dart';
import 'package:agent_workbench_ui/ui/pages/settings_page.dart';

/// 客户端全局字号调节：真操作 → 真请求 → 真缩放。
class _Backend {
  _Backend({this.fontScale = '1.00', this.monoFontScale = '1.00'});

  final String fontScale;
  final String monoFontScale;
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
    if (path == '/settings/font_scale') {
      payload = {'key': 'font_scale', 'value': fontScale};
    } else if (path == '/settings/mono_font_scale') {
      payload = {'key': 'mono_font_scale', 'value': monoFontScale};
    } else if (path == '/harness/guard/settings') {
      payload = {'write': true};
    } else if (request.method == 'GET') {
      payload = {'items': <dynamic>[], 'value': ''};
    } else {
      payload = {'ok': true};
    }
    return http.Response(
      jsonEncode(payload),
      200,
      headers: {'content-type': 'application/json; charset=utf-8'},
    );
  }

  http.Request? lastPut(String key) {
    final hits = requests.where((r) => r.method == 'PUT' && r.url.path == '/settings/$key');
    return hits.isEmpty ? null : hits.last;
  }

  int puts(String key) =>
      requests.where((r) => r.method == 'PUT' && r.url.path == '/settings/$key').length;
}

Future<AppStore> _store(_Backend backend) async {
  final store = AppStore(supervisor: BackendSupervisor());
  store.attachApi(backend.client());
  return store;
}

Future<void> _pumpSettings(WidgetTester tester, _Backend backend) async {
  tester.view.physicalSize = const Size(1500, 1700);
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

/// 用生产代码里的 [applyGlobalTextScale] 建树，取缩放后的实际像素。
Future<double> _scaledPixels(WidgetTester tester, AppStore store, double base) async {
  late double scaled;
  await tester.pumpWidget(
    AppStoreProvider(
      store: store,
      child: MaterialApp(
        builder: applyGlobalTextScale,
        home: Builder(
          builder: (context) {
            scaled = MediaQuery.textScalerOf(context).scale(base);
            return const SizedBox.shrink();
          },
        ),
      ),
    ),
  );
  await tester.pump();
  return scaled;
}

void main() {
  testWidgets('拖动全局字号滑块，真的 PUT /settings/font_scale 并改 store', (tester) async {
    final backend = _Backend();
    await _pumpSettings(tester, backend);

    expect(backend.puts('font_scale'), 0);
    expect(find.text('全局字号'), findsOneWidget);

    // 拖动到接近最大档位；松手才落一次 PUT。
    await tester.drag(find.byType(Slider).first, const Offset(1200, 0));
    await tester.pumpAndSettle();

    final put = backend.lastPut('font_scale');
    expect(put, isNotNull, reason: '拖完滑块必须真的落一次 PUT');
    final body = jsonDecode(put!.body) as Map<String, dynamic>;
    expect(double.parse(body['value'] as String), greaterThan(1.25),
        reason: '拖到最右应接近 150%，实际 ${body['value']}');
    expect(backend.puts('font_scale'), 1, reason: '拖动过程不能每帧发 PUT');
  });

  testWidgets('点「特大」预设改变 store.fontScale 并持久化 1.50', (tester) async {
    final backend = _Backend();
    await _pumpSettings(tester, backend);

    await tester.tap(find.text('特大'));
    await tester.pumpAndSettle();

    final put = backend.lastPut('font_scale');
    expect(put, isNotNull);
    expect((jsonDecode(put!.body) as Map)['value'], '1.50');
    expect(find.text('150%'), findsWidgets);
  });

  testWidgets('等宽区域字号独立持久化到 mono_font_scale', (tester) async {
    final backend = _Backend();
    await _pumpSettings(tester, backend);

    await tester.tap(find.text('较大'));
    await tester.pumpAndSettle();

    // 两个滑块互不串：第一次点「较大」改的是全局字号。
    expect(backend.puts('font_scale'), 1);
    expect(backend.puts('mono_font_scale'), 0);

    // 拖动第二个滑块（等宽区域）。
    await tester.drag(find.byType(Slider).at(1), const Offset(400, 0));
    await tester.pumpAndSettle();
    expect(backend.puts('mono_font_scale'), 1);
    expect(backend.puts('font_scale'), 1, reason: '改等宽字号不能连带改全局字号');
  });

  testWidgets('启动时从后端读回已保存的字号', (tester) async {
    final backend = _Backend(fontScale: '1.25', monoFontScale: '0.85');
    final store = await _store(backend);
    await store.loadPreferences();

    expect(store.fontScale, closeTo(1.25, 0.001));
    expect(store.monoFontScale, closeTo(0.85, 0.001));
  });

  testWidgets('全局字号真的进入 MediaQuery.textScaler（参与布局而非拉伸）', (tester) async {
    final backend = _Backend();
    final store = await _store(backend);

    expect(await _scaledPixels(tester, store, 13), closeTo(13, 0.001));

    await store.setFontScale(1.5);
    await tester.pump();
    expect(await _scaledPixels(tester, store, 13), closeTo(19.5, 0.001));

    await store.setFontScale(0.85);
    await tester.pump();
    expect(await _scaledPixels(tester, store, 20), closeTo(17, 0.001));
  });

  testWidgets('MonoScope 把等宽区域覆盖成 monoFontScale，不与全局字号相乘', (tester) async {
    final backend = _Backend();
    final store = await _store(backend);
    await store.setFontScale(1.25);
    await store.setMonoFontScale(1.0);

    late double inside;
    late double outside;
    await tester.pumpWidget(
      AppStoreProvider(
        store: store,
        child: MaterialApp(
          builder: applyGlobalTextScale,
          home: Builder(
            builder: (context) {
              outside = MediaQuery.textScalerOf(context).scale(12);
              return MonoScope(
                child: Builder(
                  builder: (inner) {
                    inside = MediaQuery.textScalerOf(inner).scale(12);
                    return const SizedBox.shrink();
                  },
                ),
              );
            },
          ),
        ),
      ),
    );
    await tester.pump();

    expect(outside, closeTo(15, 0.001), reason: '全局 125% × 12 = 15');
    expect(inside, closeTo(12, 0.001), reason: '等宽 100%，不能被全局 125% 再乘一次');
  });

  testWidgets('字号档位吸附到 5% 网格并夹在 85%–150%', (tester) async {
    expect(FontScalePresets.clamp(1.234), 1.25);
    expect(FontScalePresets.clamp(0.1), 0.85);
    expect(FontScalePresets.clamp(9.9), 1.50);
    expect(FontScalePresets.label(1.25), '125%');
  });
}
