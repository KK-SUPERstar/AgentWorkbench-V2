import 'package:material_ui/material_ui.dart';

import '../theme.dart';

/// Lightweight Markdown renderer for message bubbles (B2-02 parity with the Qt
/// `ChatView`): headings, fenced code blocks, quotes, bullet/numbered lists and
/// inline bold / italic / code / links. Selection stays enabled via
/// [SelectionArea], which `SelectableText` used to provide.
class MarkdownText extends StatelessWidget {
  const MarkdownText(this.text, {super.key, this.fontSize = 12.5});

  final String text;
  final double fontSize;

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    final blocks = _parseBlocks(text);
    if (blocks.isEmpty) {
      return Text('', style: TextStyle(fontSize: fontSize, color: colors.text));
    }
    return SelectionArea(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          for (var i = 0; i < blocks.length; i++)
            Padding(
              padding: EdgeInsets.only(top: i == 0 ? 0 : 6),
              child: _renderBlock(context, colors, blocks[i]),
            ),
        ],
      ),
    );
  }

  Widget _renderBlock(BuildContext context, AppColors colors, _Block block) {
    final base = TextStyle(fontSize: fontSize, height: 1.5, color: colors.text);
    final codeStyle = TextStyle(
      fontSize: fontSize - 0.5,
      fontFamily: 'Consolas',
      color: colors.text,
    );
    final linkStyle = TextStyle(
      fontSize: fontSize,
      color: colors.primary,
      decoration: TextDecoration.underline,
      decorationColor: colors.primary,
    );
    switch (block.kind) {
      case 'code':
        return Container(
          width: double.infinity,
          padding: const EdgeInsets.all(8),
          decoration: BoxDecoration(
            color: colors.surface2,
            borderRadius: BorderRadius.circular(6),
            border: Border.all(color: colors.lineSoft),
          ),
          child: Text(block.text, style: codeStyle.copyWith(height: 1.4)),
        );
      case 'quote':
        return Container(
          padding: const EdgeInsets.only(left: 9),
          decoration: BoxDecoration(
            border: Border(left: BorderSide(color: colors.line, width: 2)),
          ),
          child: Text.rich(
            TextSpan(
              children: _inline(block.text, base, codeStyle, linkStyle),
              style: base.copyWith(color: colors.text2),
            ),
          ),
        );
      case 'li':
        return Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Padding(
              padding: EdgeInsets.only(top: 1, right: 6),
              child: Text(_bullet(block.text), style: base.copyWith(color: colors.text3)),
            ),
            Expanded(
              child: Text.rich(
                TextSpan(
                  children: _inline(_stripBullet(block.text), base, codeStyle, linkStyle),
                  style: base,
                ),
              ),
            ),
          ],
        );
      default:
        final level = block.headingLevel;
        if (level > 0) {
          final size = level == 1
              ? fontSize + 3
              : level == 2
                  ? fontSize + 2
                  : fontSize + 1;
          return Text.rich(
            TextSpan(
              children: _inline(block.text, base, codeStyle, linkStyle),
              style: base.copyWith(fontSize: size, fontWeight: FontWeight.w700),
            ),
          );
        }
        return Text.rich(
          TextSpan(
            children: _inline(block.text, base, codeStyle, linkStyle),
            style: base,
          ),
        );
    }
  }

  String _bullet(String line) {
    final match = RegExp(r'^([-*+]|\d+\.)\s+').firstMatch(line.trimLeft());
    final marker = match?.group(1) ?? '-';
    return marker.endsWith('.') ? marker : '•';
  }

  String _stripBullet(String line) =>
      line.trimLeft().replaceFirst(RegExp(r'^([-*+]|\d+\.)\s+'), '');

  List<InlineSpan> _inline(
    String text,
    TextStyle base,
    TextStyle codeStyle,
    TextStyle linkStyle,
  ) {
    final spans = <InlineSpan>[];
    final pattern = RegExp(r'(\*\*[^*]+\*\*|\*[^*\n]+\*|`[^`\n]+`|\[[^\]\n]+\]\([^)\n]+\))');
    var last = 0;
    for (final match in pattern.allMatches(text)) {
      if (match.start > last) {
        spans.add(TextSpan(text: text.substring(last, match.start)));
      }
      final token = match.group(0)!;
      if (token.startsWith('**') && token.endsWith('**') && token.length > 4) {
        spans.add(TextSpan(
          text: token.substring(2, token.length - 2),
          style: const TextStyle(fontWeight: FontWeight.w700),
        ));
      } else if (token.startsWith('`') && token.endsWith('`') && token.length > 2) {
        spans.add(TextSpan(text: token.substring(1, token.length - 1), style: codeStyle));
      } else if (token.startsWith('[')) {
        final link = RegExp(r'\[([^\]]+)\]\(([^)]+)\)').firstMatch(token);
        spans.add(TextSpan(
          text: link?.group(1) ?? token,
          style: linkStyle,
        ));
      } else if (token.length > 2) {
        spans.add(TextSpan(
          text: token.substring(1, token.length - 1),
          style: const TextStyle(fontStyle: FontStyle.italic),
        ));
      } else {
        spans.add(TextSpan(text: token));
      }
      last = match.end;
    }
    if (last < text.length) spans.add(TextSpan(text: text.substring(last)));
    return spans;
  }

  List<_Block> _parseBlocks(String source) {
    final blocks = <_Block>[];
    final buffer = StringBuffer();
    final code = StringBuffer();
    var inCode = false;

    void flush() {
      final text = buffer.toString().trimRight();
      buffer.clear();
      if (text.trim().isNotEmpty) blocks.add(_Block('p', text));
    }

    for (final raw in source.split('\n')) {
      final trimmed = raw.trimLeft();
      if (trimmed.startsWith('```')) {
        if (inCode) {
          blocks.add(_Block('code', code.toString().trimRight()));
          code.clear();
          inCode = false;
        } else {
          flush();
          inCode = true;
        }
        continue;
      }
      if (inCode) {
        code.writeln(raw);
        continue;
      }
      if (trimmed.isEmpty) {
        flush();
        continue;
      }
      final heading = RegExp(r'^(#{1,6})\s+(.*)$').firstMatch(trimmed);
      if (heading != null) {
        flush();
        blocks.add(_Block(
          'h',
          heading.group(2)!,
          headingLevel: heading.group(1)!.length,
        ));
        continue;
      }
      if (trimmed.startsWith('> ')) {
        flush();
        blocks.add(_Block('quote', trimmed.substring(2)));
        continue;
      }
      if (RegExp(r'^([-*+]|\d+\.)\s+').hasMatch(trimmed)) {
        flush();
        blocks.add(_Block('li', trimmed));
        continue;
      }
      buffer.writeln(raw);
    }
    flush();
    if (inCode && code.isNotEmpty) blocks.add(_Block('code', code.toString().trimRight()));
    return blocks;
  }
}

class _Block {
  _Block(this.kind, this.text, {this.headingLevel = 0});

  final String kind;
  final String text;
  final int headingLevel;
}