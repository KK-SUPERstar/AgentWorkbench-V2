import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:agent_workbench_ui/ui/theme.dart';
import 'package:agent_workbench_ui/ui/widgets.dart';

void main() {
  testWidgets('shell building blocks render with the dark palette', (tester) async {
    await tester.pumpWidget(
      Palette(
        colors: AppColors.dark,
        isDark: true,
        child: MaterialApp(
          theme: AppTheme.build(AppColors.dark),
          home: Scaffold(
            body: Column(
              children: [
                const Pill(label: '运行中', tone: Tone.live),
                const StatCard(label: '任务', value: '3', hint: '运行中 1'),
                const EmptyState(icon: Icons.forum_outlined, title: '暂无会话'),
                SurfaceCard(child: const Text('卡片')),
              ],
            ),
          ),
        ),
      ),
    );

    expect(find.text('运行中'), findsOneWidget);
    expect(find.text('3'), findsOneWidget);
    expect(find.text('暂无会话'), findsOneWidget);
    expect(find.text('卡片'), findsOneWidget);
  });

  test('route labels map to the four backend routes', () {
    expect(routeLabel('pydantic_ai'), 'API');
    expect(routeLabel('codex'), 'Native');
    expect(routeLabel('web_playwright'), 'Web');
    expect(routeLabel('a2a'), 'A2A');
  });
}