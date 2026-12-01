import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:agent_workbench_ui/ui/theme.dart';
import 'package:agent_workbench_ui/ui/workbench/markdown_text.dart';

/// B2-02 parity checks for the lightweight Markdown renderer used by message
/// bubbles: block structure (heading/code/list/quote) and inline styles.
void main() {
  Widget wrap(String text) => MaterialApp(
        home: Palette(
          colors: AppColors.dark,
          isDark: true,
          child: Scaffold(body: MarkdownText(text)),
        ),
      );

  testWidgets('renders paragraph, heading, list, quote and code blocks', (tester) async {
    await tester.pumpWidget(wrap(
      '# 标题\n'
      '正文 **加粗** 与 *斜体* 与 `code`。\n'
      '- 列表项一\n'
      '> 引用内容\n'
      '```\nfinal x = 1;\n```',
    ));
    await tester.pump();

    expect(find.text('标题'), findsOneWidget);
    expect(find.textContaining('正文'), findsWidgets);
    expect(find.textContaining('列表项一'), findsWidgets);
    expect(find.textContaining('引用内容'), findsWidgets);
    expect(find.textContaining('final x = 1;'), findsWidgets);
  });

  testWidgets('plain text still renders as a single paragraph', (tester) async {
    await tester.pumpWidget(wrap('hello world'));
    await tester.pump();
    expect(find.textContaining('hello world'), findsWidgets);
  });
}