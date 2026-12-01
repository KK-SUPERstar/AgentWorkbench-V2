import 'package:material_ui/material_ui.dart';

import '../theme.dart';

/// 实时运行指标栏：绑定真实后端数据，无法获取时显示 —（禁止模拟数值）。
///
/// 数据来源（GET /sessions/{id}/metrics）：
/// - 执行轮次：Runtime Turn（turn_count）
/// - 执行步数：实际模型及工具执行事件（step_count = requests + tool_calls）
/// - 生成速度 tok/s：需要生成耗时，当前后端未暴露 → —
/// - 累计 Token：Token Usage（usage.input + usage.output）
/// - 缓存命中率：供应商返回的缓存用量（cache_read / (cache_read + cache_write)）
/// - 上下文占用率：当前上下文 Token / 模型上下文上限，未暴露 → —
class RuntimeMetricsBar extends StatelessWidget {
  const RuntimeMetricsBar({
    super.key,
    required this.metrics,
    this.groupProgress = const {},
  });

  /// null 或字段缺失 → 显示 —
  final Map<String, dynamic>? metrics;
  final Map<String, dynamic> groupProgress;

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    final items = <_Metric>[];

    if (groupProgress.isNotEmpty) {
      // 群组模式：轮次用真实群组进度，其余指标聚合不可用 → —
      items.add(_Metric(
        label: '轮次',
        value: '${groupProgress['delivery_count'] ?? '—'}'
        '${groupProgress['max_rounds'] != null && (groupProgress['max_rounds'] as int) > 0 ? '/${groupProgress['max_rounds']}' : ''}',
      ));
      final metricsMap = metrics;
      final usage =
          metricsMap == null ? null : _usage(metricsMap);
      items.add(_Metric(label: '累计 Token', value: usage ?? '—'));
    } else {
      final m = metrics;
      if (m == null) {
        for (final label in const ['轮次', '步数', 'tok/s', '累计 Token', '缓存', '上下文']) {
          items.add(_Metric(label: label, value: '—'));
        }
      } else {
        items.add(_Metric(label: '轮次', value: '${m['turn_count'] ?? '—'}'));
        items.add(_Metric(label: '步数', value: '${m['step_count'] ?? '—'}'));
        items.add(_Metric(label: 'tok/s', value: m['tok_per_second'] == null ? '—' : m['tok_per_second'].toString()));
        items.add(_Metric(label: '累计 Token', value: _usage(m) ?? '—'));
        final cache = _cacheRate(m);
        items.add(_Metric(label: '缓存', value: cache == null ? '—' : '${(cache * 100).round()}%'));
        final ctx = m['context_usage'];
        items.add(_Metric(
          label: '上下文',
          value: ctx == null ? '—' : '${(ctx * 100).round()}%',
        ));
      }
    }

    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
      decoration: BoxDecoration(
        color: colors.surface2,
        borderRadius: BorderRadius.circular(12),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          for (var i = 0; i < items.length; i++) ...[
            if (i > 0) const SizedBox(width: 14),
            _MetricView(item: items[i]),
          ],
        ],
      ),
    );
  }

  String? _usage(Map<String, dynamic> m) {
    final usage = m['usage'];
    if (usage is Map) {
      final input = _num(usage['input_tokens']);
      final output = _num(usage['output_tokens']);
      if (input == null || output == null) return null;
      final total = input + output;
      if (total <= 0) return '0';
      return _compact(total);
    }
    return null;
  }

  double? _cacheRate(Map<String, dynamic> m) {
    final usage = m['usage'];
    if (usage is Map) {
      final read = _num(usage['cache_read_tokens']);
      final write = _num(usage['cache_write_tokens']);
      if (read == null || write == null) return null;
      final total = read + write;
      if (total <= 0) return null;
      return read / total;
    }
    return null;
  }

  int? _num(dynamic value) {
    if (value is int) return value;
    if (value is num) return value.toInt();
    if (value is String) return int.tryParse(value);
    return null;
  }

  String _compact(int value) {
    if (value >= 1000000) return '${(value / 1000000).toStringAsFixed(1)}M';
    if (value >= 1000) return '${(value / 1000).toStringAsFixed(1)}k';
    return '$value';
  }
}

class _Metric {
  const _Metric({required this.label, required this.value});

  final String label;
  final String value;
}

class _MetricView extends StatelessWidget {
  const _MetricView({required this.item});

  final _Metric item;

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    return Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        Text(item.value,
            style: TextStyle(
                fontSize: 12,
                fontWeight: FontWeight.w600,
                color: colors.text)),
        const SizedBox(height: 1),
        Text(item.label, style: TextStyle(fontSize: 9.5, color: colors.text3)),
      ],
    );
  }
}
