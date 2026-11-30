import 'dart:async';

import 'package:flutter/material.dart';

import '../../core/live_turn.dart';
import '../theme.dart';
import '../widgets.dart';

/// Floating execution status bar shown under the message stream (Qt parity):
/// state, elapsed time, current tool and a pulse indicator.
class ExecutionStatusBar extends StatefulWidget {
  const ExecutionStatusBar({super.key, required this.live, required this.sessionStatus});

  final LiveTurn? live;
  final String sessionStatus;

  @override
  State<ExecutionStatusBar> createState() => _ExecutionStatusBarState();
}

class _ExecutionStatusBarState extends State<ExecutionStatusBar> {
  Timer? _ticker;

  @override
  void initState() {
    super.initState();
    _ticker = Timer.periodic(const Duration(seconds: 1), (_) {
      if (!mounted) return;
      if (widget.live?.running == true) setState(() {});
    });
  }

  @override
  void dispose() {
    _ticker?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    final live = widget.live;
    final running = live?.running == true || const {'running', 'queued', 'tool'}.contains(widget.sessionStatus);
    final state = live?.tools.isNotEmpty == true && (live!.tools.last.finished == false)
        ? 'tool'
        : (running ? 'running' : 'idle');
    final label = switch (state) {
      'tool' => '工具执行中 · ${live!.tools.last.name}',
      'running' => '模型执行中',
      _ => '空闲',
    };
    final tone = switch (state) {
      'tool' => Tone.warn,
      'running' => Tone.live,
      _ => Tone.idle,
    };
    return Container(
      height: 26,
      margin: const EdgeInsets.symmetric(horizontal: 24),
      padding: const EdgeInsets.symmetric(horizontal: 10),
      decoration: BoxDecoration(
        color: colors.surface2,
        borderRadius: BorderRadius.circular(7),
        border: Border.all(color: colors.lineSoft),
      ),
      child: Row(
        children: [
          Dot(tone: tone, size: 7),
          const SizedBox(width: 7),
          Text(label, style: TextStyle(fontSize: 10.5, color: colors.text2)),
          if (running) ...[
            const SizedBox(width: 8),
            Text('${live?.elapsedSeconds ?? 0}s', style: TextStyle(fontSize: 10, color: colors.text3)),
          ],
          const Spacer(),
          if (live != null && live.tools.isNotEmpty)
            Text('工具 ${live.tools.where((t) => t.finished).length}/${live.tools.length}',
                style: TextStyle(fontSize: 10, color: colors.text3)),
          const SizedBox(width: 8),
          Pill(label: widget.sessionStatus, tone: statusTone(widget.sessionStatus)),
        ],
      ),
    );
  }
}