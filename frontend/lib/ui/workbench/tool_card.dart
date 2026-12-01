import 'package:material_ui/material_ui.dart';

import '../../core/live_turn.dart';
import '../theme.dart';
import '../widgets.dart';

/// Collapsible tool call card: name, arguments, output, duration and status.
class ToolCard extends StatefulWidget {
  const ToolCard({super.key, required this.tool});

  final LiveTool tool;

  @override
  State<ToolCard> createState() => _ToolCardState();
}

class _ToolCardState extends State<ToolCard> {
  bool _expanded = false;

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    final tool = widget.tool;
    final tone = tool.failed ? Tone.error : (tool.finished ? Tone.live : Tone.warn);
    final color = switch (tone) {
      Tone.error => colors.danger,
      Tone.live => colors.success,
      Tone.warn => colors.warning,
      _ => colors.text3,
    };
    final output = tool.resultText ?? tool.stdout ?? tool.error ?? '';
    return Container(
      margin: const EdgeInsets.only(top: 6),
      decoration: BoxDecoration(
        color: colors.surface,
        borderRadius: BorderRadius.circular(8),
        border: Border.all(color: colors.lineSoft),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          InkWell(
            onTap: () => setState(() => _expanded = !_expanded),
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 8),
              child: Row(
                children: [
                  Icon(Icons.terminal, size: 14, color: color),
                  const SizedBox(width: 7),
                  Text(tool.name, style: TextStyle(fontSize: 11.5, fontWeight: FontWeight.w600, color: colors.text)),
                  const SizedBox(width: 8),
                  Pill(label: tool.status, tone: tone),
                  if (tool.durationMs != null) ...[
                    const SizedBox(width: 8),
                    Text('${tool.durationMs}ms', style: TextStyle(fontSize: 9.5, color: colors.text3)),
                  ],
                  const Spacer(),
                  Icon(_expanded ? Icons.expand_less : Icons.expand_more, size: 16, color: colors.text3),
                ],
              ),
            ),
          ),
          if (_expanded || tool.failed)
            Padding(
              padding: const EdgeInsets.fromLTRB(10, 0, 10, 9),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  if (tool.args.isNotEmpty)
                    _block(context, '参数', tool.args.entries.map((e) => '${e.key}: ${_short(e.value)}').join('\n')),
                  if (output.isNotEmpty) _block(context, tool.failed ? '错误' : '输出', _short(output, limit: 1600)),
                ],
              ),
            ),
        ],
      ),
    );
  }

  Widget _block(BuildContext context, String label, String body) {
    final colors = Palette.of(context);
    return Padding(
      padding: const EdgeInsets.only(top: 6),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(label, style: TextStyle(fontSize: 9.5, fontWeight: FontWeight.w700, color: colors.text3)),
          const SizedBox(height: 3),
          Container(
            width: double.infinity,
            padding: const EdgeInsets.all(8),
            decoration: BoxDecoration(color: colors.canvas, borderRadius: BorderRadius.circular(6)),
            child: SelectableText(
              body,
              style: TextStyle(fontSize: 10, height: 1.45, fontFamily: 'Consolas', color: colors.text2),
            ),
          ),
        ],
      ),
    );
  }

  String _short(Object? value, {int limit = 400}) {
    final text = value?.toString() ?? '';
    return text.length <= limit ? text : '${text.substring(0, limit)}…';
  }
}