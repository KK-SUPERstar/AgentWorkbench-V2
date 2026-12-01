import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../../core/live_turn.dart';
import '../theme.dart';
import '../widgets.dart';

/// Floating execution status bar shown under the message stream (Qt parity):
/// state, elapsed time, current tool and a pulse indicator.
///
/// Since H2 it also carries two harness signals that must stay visible but
/// never block work: code-index build progress and duplicate-read advice.
class ExecutionStatusBar extends StatefulWidget {
  const ExecutionStatusBar({
    super.key,
    required this.live,
    required this.sessionStatus,
    this.index,
    this.readAdvice = const [],
  });

  final LiveTurn? live;
  final String sessionStatus;

  /// `phase` is idle | building | ready | failed; see `AppStore.indexFor`.
  final Map<String, dynamic>? index;
  final List<Map<String, dynamic>> readAdvice;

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
          if (_indexPill != null) ...[
            const SizedBox(width: 8),
            _indexPill!,
          ],
          if (widget.readAdvice.isNotEmpty) ...[
            const SizedBox(width: 8),
            _advicePill(colors),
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

  /// Index chip: percentage while building, coverage when ready, error text
  /// when the build failed. Registered tools are irrelevant here; this is the
  /// index the session's own tools actually read from.
  Widget? get _indexPill {
    final index = widget.index;
    if (index == null) return null;
    final phase = index['phase']?.toString() ?? 'idle';
    final parser = index['parser']?.toString();
    switch (phase) {
      case 'building':
        final scanned = (index['scanned'] as num?)?.toInt() ?? 0;
        final total = (index['total'] as num?)?.toInt() ?? 0;
        final text = total > 0 ? '索引 $scanned/$total' : '索引构建中';
        return Tooltip(
          message: '后台构建代码索引，不阻塞工具调用',
          child: Pill(label: text, tone: Tone.warn),
        );
      case 'ready':
        final files = (index['files'] as num?)?.toInt() ?? 0;
        final symbols = (index['symbols'] as num?)?.toInt() ?? 0;
        final languages = index['languages'];
        final detail = [
          '文件 $files · 符号 $symbols',
          if (languages is List && languages.isNotEmpty) '语言 ${languages.take(3).join('/')}',
          if (parser != null && parser.isNotEmpty) '解析 $parser',
        ].join('\n');
        return Tooltip(message: detail, child: Pill(label: '索引 $files 文件', tone: Tone.live));
      case 'failed':
        return Tooltip(
          message: index['last_error']?.toString() ?? '索引构建失败',
          child: const Pill(label: '索引失败', tone: Tone.error),
        );
      default:
        if (index['available'] == false) {
          return const Tooltip(
            message: '会话未绑定工作区，索引不可用',
            child: Pill(label: '索引导航不可用', tone: Tone.idle),
          );
        }
        return null;
    }
  }

  Widget _advicePill(AppColors colors) {
    final count = widget.readAdvice.length;
    final latest = widget.readAdvice.last;
    final repeat = latest['repeat'] == true;
    final changed = latest['changed'] == true;
    final head = changed ? '文件已变更' : (repeat ? '重复读取' : '读取提示');
    final hint = latest['hint']?.toString() ?? '';
    final path = latest['path']?.toString() ?? '';
    return Tooltip(
      message: '$path\n$hint\n（仅提示，读取结果未受影响）',
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Pill(label: '$head ×$count', tone: Tone.warn),
          const SizedBox(width: 3),
          Icon(Icons.info_outline, size: 11, color: colors.text3),
        ],
      ),
    );
  }
}
