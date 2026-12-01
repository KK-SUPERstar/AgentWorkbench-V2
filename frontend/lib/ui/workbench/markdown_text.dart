import 'package:material_ui/material_ui.dart';
import 'package:flutter/services.dart';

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
        return _CodeBlock(text: block.text, codeStyle: codeStyle, colors: colors);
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
      case 'table':
        return _TableBlock(lines: block.text.split('\n'), base: base, colors: colors);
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
    final table = StringBuffer();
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
      // 表格行：| a | b | 连续行合并为一个 table 块
      if (trimmed.startsWith('|') && trimmed.endsWith('|')) {
        flush();
        if (_isTableSeparator(trimmed)) {
          continue; // 分隔行跳过
        }
        table.writeln(trimmed);
        continue;
      } else if (table.isNotEmpty) {
        blocks.add(_Block('table', table.toString().trimRight()));
        table.clear();
      }
      buffer.writeln(raw);
    }
    flush();
    if (table.isNotEmpty) {
      blocks.add(_Block('table', table.toString().trimRight()));
    }
    if (inCode && code.isNotEmpty) blocks.add(_Block('code', code.toString().trimRight()));
    return blocks;
  }

  static final _tableSeparator = RegExp(r'^\|?(\s*:?-{3,}:?\s*\|)+(\s*:?-{3,}:?\s*)?\|?$');

  bool _isTableSeparator(String line) => _tableSeparator.hasMatch(line);
}

class _Block {
  _Block(this.kind, this.text, {this.headingLevel = 0});

  final String kind;
  final String text;
  final int headingLevel;
}

/// 代码块：等宽渲染 + 一键复制（真实内容，不做任何改写）。
class _CodeBlock extends StatelessWidget {
  const _CodeBlock({required this.text, required this.codeStyle, required this.colors});

  final String text;
  final TextStyle codeStyle;
  final AppColors colors;

  @override
  Widget build(BuildContext context) {
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.fromLTRB(8, 8, 4, 8),
      decoration: BoxDecoration(
        color: colors.surface2,
        borderRadius: BorderRadius.circular(8),
        border: Border.all(color: colors.lineSoft),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Expanded(
            child: Text(text, style: codeStyle.copyWith(height: 1.4)),
          ),
          IconButton(
            tooltip: '复制代码',
            visualDensity: VisualDensity.compact,
            iconSize: 13,
            padding: EdgeInsets.zero,
            constraints: const BoxConstraints(),
            icon: Icon(Icons.copy, size: 13, color: colors.text3),
            onPressed: () async {
              await Clipboard.setData(ClipboardData(text: text));
            },
          ),
        ],
      ),
    );
  }
}

/// 表格块：细边框、表头浅底、窄列自适应。
class _TableBlock extends StatelessWidget {
  const _TableBlock({required this.lines, required this.base, required this.colors});

  final List<String> lines;
  final TextStyle base;
  final AppColors colors;

  @override
  Widget build(BuildContext context) {
    final rows = <List<String>>[];
    for (final line in lines) {
      final cells = line
          .trim()
          .replaceAll(RegExp(r'^\|'), '')
          .replaceAll(RegExp(r'\|$'), '')
          .split('|')
          .map((c) => c.trim())
          .toList();
      if (cells.any((c) => c.isNotEmpty)) rows.add(cells);
    }
    if (rows.isEmpty) return const SizedBox.shrink();
    final columns = rows.fold<int>(0, (n, r) => r.length > n ? r.length : n);
    return Container(
      decoration: BoxDecoration(
        border: Border.all(color: colors.lineSoft),
        borderRadius: BorderRadius.circular(8),
      ),
      clipBehavior: Clip.antiAlias,
      child: Column(
        children: [
          for (var i = 0; i < rows.length; i++)
          Container(
            decoration: BoxDecoration(
              color: i == 0 ? colors.surface2 : Colors.transparent,
              border: Border(
                bottom: BorderSide(
                  color: i == rows.length - 1 ? Colors.transparent : colors.lineSoft,
                ),
              ),
            ),
            child: Row(
              children: [
                for (var c = 0; c < columns; c++)
                Expanded(
                  child: Container(
                    padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 5),
                    child: Text(
                      c < rows[i].length ? rows[i][c] : '',
                      style: base.copyWith(
                        fontSize: (base.fontSize ?? 12.5) - 0.5,
                        fontWeight: i == 0 ? FontWeight.w600 : FontWeight.normal,
                      ),
                      maxLines: 2,
                      overflow: TextOverflow.ellipsis,
                    ),
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}