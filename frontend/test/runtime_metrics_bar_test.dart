import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'package:agent_workbench_ui/ui/theme.dart';
import 'package:agent_workbench_ui/ui/workbench/runtime_metrics_bar.dart';

/// RuntimeMetricsBar：真实指标渲染、不可用字段显示 —（禁止伪造数值）。
void main() {
  Widget host(Widget child) => Palette(
        colors: AppColors.dark,
        isDark: true,
        child: MaterialApp(
          theme: AppTheme.build(AppColors.dark, dark: true),
          home: Scaffold(body: child),
        ),
      );

  testWidgets('真实指标渲染：轮次/步数/Token/缓存命中率', (tester) async {
    await tester.pumpWidget(host(RuntimeMetricsBar(
      metrics: {
        'turn_count': 3,
        'step_count': 17,
        'tok_per_second': null,
        'context_usage': null,
        'usage': {
          'input_tokens': 1200,
          'output_tokens': 800,
          'cache_read_tokens': 9000,
          'cache_write_tokens': 1000,
        },
      },
    )));
    await tester.pumpAndSettle();

    expect(find.text('3'), findsOneWidget); // 轮次
    expect(find.text('17'), findsOneWidget); // 步数
    expect(find.text('2.0k'), findsOneWidget); // 累计 Token = 2000
    expect(find.text('90%'), findsOneWidget); // 缓存 9000/(9000+1000)
    // 不可用字段显示 —（tok/s、上下文）
    expect(find.text('—'), findsNWidgets(2));
  });

  testWidgets('指标为 null 时全部显示 —（不伪造数值）', (tester) async {
    await tester.pumpWidget(
        host(const RuntimeMetricsBar(metrics: null)));
    await tester.pumpAndSettle();

    for (final label in const ['轮次', '步数', 'tok/s', '累计 Token', '缓存', '上下文']) {
      expect(find.text(label), findsOneWidget);
    }
    expect(find.text('—'), findsNWidgets(6));
  });

  testWidgets('群组模式：轮次来自真实群组进度，Token 聚合不可用显示 —',
      (tester) async {
    await tester.pumpWidget(host(RuntimeMetricsBar(
      metrics: null,
      groupProgress: {'delivery_count': 5, 'max_rounds': 12},
    )));
    await tester.pumpAndSettle();

    expect(find.text('5/12'), findsOneWidget); // 真实群组轮次
    expect(find.text('—'), findsOneWidget); // Token 聚合不可用
  });
}
