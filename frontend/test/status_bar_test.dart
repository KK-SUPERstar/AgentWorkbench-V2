import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:agent_workbench_ui/ui/theme.dart';
import 'package:agent_workbench_ui/ui/workbench/status_bar.dart';

Widget _host(Widget child) => Palette(
      colors: AppColors.dark,
      isDark: true,
      child: MaterialApp(
        theme: AppTheme.build(AppColors.dark),
        home: Scaffold(body: child),
      ),
    );

void main() {
  testWidgets('building index shows scanned/total', (tester) async {
    await tester.pumpWidget(_host(const ExecutionStatusBar(
      live: null,
      sessionStatus: 'idle',
      index: {'phase': 'building', 'scanned': 3, 'total': 10, 'building': true},
    )));
    expect(find.text('索引 3/10'), findsOneWidget);
    expect(find.text('idle'), findsOneWidget);
  });

  testWidgets('ready index shows file coverage', (tester) async {
    await tester.pumpWidget(_host(const ExecutionStatusBar(
      live: null,
      sessionStatus: 'idle',
      index: {'phase': 'ready', 'files': 12, 'symbols': 30, 'parser': 'regex'},
    )));
    expect(find.text('索引 12 文件'), findsOneWidget);
  });

  testWidgets('failed index is visible, not silent', (tester) async {
    await tester.pumpWidget(_host(const ExecutionStatusBar(
      live: null,
      sessionStatus: 'idle',
      index: {'phase': 'failed', 'last_error': 'OSError: nope'},
    )));
    expect(find.text('索引失败'), findsOneWidget);
  });

  testWidgets('no workspace hides index chip instead of faking one', (tester) async {
    await tester.pumpWidget(_host(const ExecutionStatusBar(
      live: null,
      sessionStatus: 'idle',
      index: {'phase': 'idle', 'available': false, 'reason': 'workspace_not_set'},
    )));
    expect(find.text('索引 0 文件'), findsNothing);
    expect(find.text('索引导航不可用'), findsOneWidget);
  });

  testWidgets('duplicate read advice renders as a non-blocking pill', (tester) async {
    await tester.pumpWidget(_host(const ExecutionStatusBar(
      live: null,
      sessionStatus: 'running',
      readAdvice: [
        {'path': 'a.py', 'first_line': 1, 'last_line': 2, 'repeat': true,
         'repeat_count': 1, 'hint': '这是本会话第 2 次读取'},
      ],
    )));
    expect(find.text('重复读取 ×1'), findsOneWidget);
  });

  testWidgets('changed file advice takes precedence over repeat wording', (tester) async {
    await tester.pumpWidget(_host(const ExecutionStatusBar(
      live: null,
      sessionStatus: 'idle',
      readAdvice: [
        {'path': 'a.py', 'first_line': 1, 'last_line': 2, 'changed': true,
         'hint': '文件已变更，请重新读取'},
      ],
    )));
    expect(find.text('文件已变更 ×1'), findsOneWidget);
  });
}
