import 'package:material_ui/material_ui.dart';

import '../theme.dart';

/// 执行过程结构化卡片：工具调用/命令、文件变更、测试结果、任务进度。
/// 全部来自真实 execution_events（kind + payload），缺失字段如实展示，不伪造。

/// 工具/命令事件卡片（可折叠）。
class ToolEventCard extends StatefulWidget {
  const ToolEventCard({
    super.key,
    required this.kind,
    required this.toolName,
    this.status = '',
    this.args = '',
    this.result = '',
    this.durationMs,
    this.exitCode,
  });

  final String kind; // tool_call | tool_result | command
  final String toolName;
  final String status;
  final String args;
  final String result;
  final int? durationMs;
  final int? exitCode;

  @override
  State<ToolEventCard> createState() => _ToolEventCardState();
}

class _ToolEventCardState extends State<ToolEventCard> {
  bool _expanded = false;

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    final isError = widget.status == 'failed' || widget.status == 'error';
    final isRunning = widget.status == 'running' || widget.status.isEmpty;
    return Container(
      margin: const EdgeInsets.only(bottom: 6),
      decoration: BoxDecoration(
        color: colors.surface,
        borderRadius: BorderRadius.circular(8),
        border: Border.all(color: colors.lineSoft),
      ),
      child: Column(
        children: [
          InkWell(
            onTap: () => setState(() => _expanded = !_expanded),
            borderRadius: BorderRadius.circular(8),
            child: Padding(
              padding: const EdgeInsets.fromLTRB(9, 6, 6, 6),
              child: Row(
                children: [
                  Icon(
                    widget.kind == 'command' ? Icons.terminal : Icons.build_outlined,
                    size: 13,
                    color: isError
                        ? colors.danger
                        : isRunning
                            ? colors.warning
                            : colors.text2,
                  ),
                  const SizedBox(width: 6),
                  Expanded(
                    child: Text(
                      widget.toolName,
                      style: TextStyle(fontSize: 12, color: colors.text),
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                    ),
                  ),
                  if (widget.durationMs != null)
                    Text('${widget.durationMs}ms',
                        style: TextStyle(fontSize: 10, color: colors.text3)),
                  if (widget.exitCode != null)
                    Text('exit ${widget.exitCode}',
                        style: TextStyle(
                            fontSize: 10,
                            color: widget.exitCode == 0
                                ? colors.text3
                                : colors.danger)),
                  Icon(
                    _expanded
                        ? Icons.keyboard_arrow_up
                        : Icons.keyboard_arrow_down,
                    size: 15,
                    color: colors.text3,
                  ),
                ],
              ),
            ),
          ),
          if (_expanded) ...[
            const Divider(height: 1, thickness: 0.5),
            if (widget.args.isNotEmpty)
              Padding(
                padding: const EdgeInsets.fromLTRB(9, 6, 9, 2),
                child: _KvRow(label: '参数', value: widget.args, colors: colors),
              ),
            if (widget.result.isNotEmpty)
              Padding(
                padding: const EdgeInsets.fromLTRB(9, 2, 9, 6),
                child: _KvRow(label: '结果', value: widget.result, colors: colors),
              ),
          ],
        ],
      ),
    );
  }
}

/// 文件变更卡片（Diff 预览，真实 file_change 事件）。
class FileDiffCard extends StatelessWidget {
  const FileDiffCard({
    super.key,
    required this.path,
    this.patch = '',
    this.status = '',
  });

  final String path;
  final String patch;
  final String status;

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    return Container(
      margin: const EdgeInsets.only(bottom: 6),
      padding: const EdgeInsets.all(9),
      decoration: BoxDecoration(
        color: colors.surface,
        borderRadius: BorderRadius.circular(8),
        border: Border.all(color: colors.lineSoft),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Icon(Icons.difference_outlined, size: 13, color: colors.text2),
              const SizedBox(width: 6),
              Expanded(
                child: Text(path,
                    style: TextStyle(fontSize: 12, color: colors.text),
                    maxLines: 1, overflow: TextOverflow.ellipsis),
              ),
              if (status.isNotEmpty)
                Text(status,
                    style: TextStyle(fontSize: 10, color: colors.text3)),
            ],
          ),
          if (patch.isNotEmpty) ...[
            const SizedBox(height: 6),
            Container(
              width: double.infinity,
              padding: const EdgeInsets.all(7),
              decoration: BoxDecoration(
                color: colors.surface2,
                borderRadius: BorderRadius.circular(6),
              ),
              child: Text(patch,
                  style: TextStyle(
                      fontFamily: 'Consolas',
                      fontSize: 11,
                      color: colors.text,
                      height: 1.4)),
            ),
          ],
        ],
      ),
    );
  }
}

/// 测试结果卡片（真实 test_result 事件）。
class TestResultCard extends StatelessWidget {
  const TestResultCard({
    super.key,
    required this.summary,
    this.passed,
    this.failed,
    this.status = '',
  });

  final String summary;
  final int? passed;
  final int? failed;
  final String status;

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    final ok = failed == 0;
    return Container(
      margin: const EdgeInsets.only(bottom: 6),
      padding: const EdgeInsets.all(9),
      decoration: BoxDecoration(
        color: colors.surface,
        borderRadius: BorderRadius.circular(8),
        border: Border.all(
          color: ok ? colors.lineSoft : colors.danger.withValues(alpha: 0.4),
        ),
      ),
      child: Row(
        children: [
          Icon(ok ? Icons.check_circle_outline : Icons.error_outline,
              size: 14, color: ok ? colors.success : colors.danger),
          const SizedBox(width: 7),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(summary,
                    style: TextStyle(fontSize: 12, color: colors.text)),
                if (passed != null || failed != null)
                  Text(
                    '通过 ${passed ?? 0} · 失败 ${failed ?? 0}',
                    style: TextStyle(fontSize: 10.5, color: colors.text3),
                  ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

/// 任务进度卡片（真实 turn_started/turn_finished 聚合）。
class TaskProgressCard extends StatelessWidget {
  const TaskProgressCard({
    super.key,
    required this.turnCount,
    required this.running,
    this.status = '',
    this.chainDepth = 0,
  });

  final int turnCount;
  final bool running;
  final String status;
  final int chainDepth;

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    return Container(
      margin: const EdgeInsets.only(bottom: 6),
      padding: const EdgeInsets.symmetric(horizontal: 9, vertical: 6),
      decoration: BoxDecoration(
        color: colors.surface2,
        borderRadius: BorderRadius.circular(8),
        border: Border.all(color: colors.lineSoft),
      ),
      child: Row(
        children: [
          Icon(running ? Icons.sync : Icons.checklist_outlined,
              size: 13,
              color: running ? colors.warning : colors.text2),
          const SizedBox(width: 6),
          Text('执行轮次 $turnCount',
              style: TextStyle(fontSize: 11.5, color: colors.text2)),
          if (chainDepth > 0) ...[
            const SizedBox(width: 8),
            Text('链深 $chainDepth', style: TextStyle(fontSize: 10, color: colors.text3)),
          ],
          const Spacer(),
          if (status.isNotEmpty)
            Text(status, style: TextStyle(fontSize: 10, color: colors.text3)),
        ],
      ),
    );
  }
}

class _KvRow extends StatelessWidget {
  const _KvRow({required this.label, required this.value, required this.colors});

  final String label;
  final String value;
  final AppColors colors;

  @override
  Widget build(BuildContext context) {
    return Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text('$label：',
            style: TextStyle(fontSize: 10.5, color: colors.text3)),
        const SizedBox(width: 4),
        Expanded(
          child: Text(value,
              style: TextStyle(
                  fontFamily: value.length > 80 ? 'Consolas' : null,
                  fontSize: 11,
                  color: colors.text),
              maxLines: 6,
              overflow: TextOverflow.ellipsis),
        ),
      ],
    );
  }
}

/// 群组时间线的横向分隔条：轮次开始（第 N 轮）、验收通过/驳回、失败重试。
/// 只承载系统态信息，不参与消息气泡布局，避免和 Agent 输出混淆。
class TimelineDivider extends StatelessWidget {
  const TimelineDivider({super.key, required this.label, this.tone = 'neutral'});

  final String label;
  final String tone;

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    final color = switch (tone) {
      'success' => colors.success,
      'danger' => colors.danger,
      'warning' => colors.warning,
      _ => colors.text3,
    };
    final icon = switch (tone) {
      'success' => Icons.check_circle_outline,
      'danger' => Icons.error_outline,
      'warning' => Icons.restart_alt,
      _ => Icons.timeline,
    };
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 10, horizontal: 4),
      child: Row(
        children: [
          Expanded(child: Divider(color: color.withValues(alpha: 0.35), height: 1)),
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 8),
            child: Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                Icon(icon, size: 12, color: color),
                const SizedBox(width: 4),
                Text(label, style: TextStyle(fontSize: 10.5, color: color)),
              ],
            ),
          ),
          Expanded(child: Divider(color: color.withValues(alpha: 0.35), height: 1)),
        ],
      ),
    );
  }
}
