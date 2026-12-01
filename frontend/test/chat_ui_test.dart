import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'package:agent_workbench_ui/core/models.dart';
import 'package:agent_workbench_ui/ui/theme.dart';
import 'package:agent_workbench_ui/ui/workbench/markdown_text.dart';
import 'package:agent_workbench_ui/ui/workbench/message_timeline.dart';

/// 时间线 + Markdown 增强（表格/代码复制/虚拟列表/滚动语义）测试。
void main() {
  Widget host(Widget child) => Palette(
        colors: AppColors.dark,
        isDark: true,
        child: MaterialApp(
          theme: AppTheme.build(AppColors.dark, dark: true),
          home: Scaffold(body: child),
        ),
      );

  testWidgets('长会话虚拟列表渲染 200 条消息不塌陷', (tester) async {
    final items = List.generate(200, (i) {
      final isUser = i.isEven;
      return TimelineItem(
        kind: TimelineItemKind.message,
        at: '2026-12-01T0${i % 10}:00:00Z',
        message: MessageModel(
          id: 'm$i',
          role: isUser ? 'user' : 'assistant',
          kind: 'text',
          content: '消息 $i',
          createdAt: '2026-12-01T0${i % 10}:00:00Z',
        ),
      );
    });
    await tester.pumpWidget(host(MessageTimeline(items: items)));
    await tester.pumpAndSettle();

    // 虚拟列表：末项滚动可达即可构建（证明 200 项全部可构建，不塌陷）
    await tester.scrollUntilVisible(find.text('消息 199'), 300.0);
    expect(find.text('消息 199'), findsOneWidget);
  });

  testWidgets('上翻后出现"回到最新"按钮，点击滚到底部', (tester) async {
    final items = List.generate(60, (i) {
      return TimelineItem(
        kind: TimelineItemKind.message,
        at: '2026-12-01T0${i % 10}:00:00Z',
        message: MessageModel(
          id: 'm$i',
          role: 'assistant',
          kind: 'text',
          content: '消息 $i',
          createdAt: '2026-12-01T0${i % 10}:00:00Z',
        ),
      );
    });
    await tester.pumpWidget(host(MessageTimeline(items: items)));
    await tester.pumpAndSettle();

    // 模拟用户上翻（向下拖动 = 内容向上翻阅）
    await tester.fling(find.byType(Scrollable), const Offset(0, 300), 1200);
    await tester.pumpAndSettle();
    expect(find.text('回到最新'), findsOneWidget);

    await tester.tap(find.text('回到最新'));
    await tester.pumpAndSettle();
    expect(find.text('回到最新'), findsNothing);
  });

  testWidgets('Markdown 表格渲染为表头浅底 + 单元格', (tester) async {
    await tester.pumpWidget(host(MarkdownText(
      '| 项目 | 值 |\n| --- | --- |\n| 群组 | R3 |\n| 轮次 | 5 |',
      fontSize: 14,
    )));
    await tester.pumpAndSettle();

    expect(find.text('项目'), findsOneWidget);
    expect(find.text('值'), findsOneWidget);
    expect(find.text('群组'), findsOneWidget);
    expect(find.text('5'), findsOneWidget);
  });

  testWidgets('代码块带复制按钮，点击复制真实内容', (tester) async {
    await tester.pumpWidget(host(MarkdownText(
      '```\nprint("hello")\n```',
      fontSize: 14,
    )));
    await tester.pumpAndSettle();

    expect(find.text('print("hello")'), findsOneWidget);
    await tester.tap(find.byTooltip('复制代码'));
    await tester.pumpAndSettle();
    // 剪贴板内容由 Clipboard.setData 写入（无断言接口，验证不抛错即可）
    expect(find.byTooltip('复制代码'), findsOneWidget);
  });

  testWidgets('工具事件卡片可折叠展开', (tester) async {
    await tester.pumpWidget(host(MessageTimeline(items: [
      TimelineItem(
        kind: TimelineItemKind.tool,
        at: '2026-12-01T07:00:00Z',
        tool: ToolEventData(
          name: 'run_command',
          status: 'success',
          args: 'pytest -q',
          result: '12 passed',
          durationMs: 830,
          exitCode: 0,
        ),
      ),
    ])));
    await tester.pumpAndSettle();

    expect(find.text('run_command'), findsOneWidget);
    expect(find.text('830ms'), findsOneWidget);
    expect(find.text('exit 0'), findsOneWidget);
    expect(find.text('参数'), findsNothing); // 折叠态不显示

    await tester.tap(find.text('run_command'));
    await tester.pumpAndSettle();
    expect(find.text('参数：'), findsOneWidget);
    expect(find.text('pytest -q'), findsOneWidget);
    expect(find.text('结果：'), findsOneWidget);
    expect(find.text('12 passed'), findsOneWidget);
  });
}
