import 'dart:math' as math;

import 'package:material_ui/material_ui.dart';

import 'theme.dart';

/// Seven-day spark bars mirroring the legacy `SparkBars` widget: rounded
/// columns normalised to the busiest bucket, empty days drawn as a hairline.
class SparkBars extends StatelessWidget {
  const SparkBars({
    super.key,
    required this.values,
    this.height = 96,
    this.labels = const ['一', '二', '三', '四', '五', '六', '日'],
  });

  final List<int> values;
  final double height;
  final List<String> labels;

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    final padded = [...values.take(7), ...List.filled(math.max(0, 7 - values.length), 0)];
    return SizedBox(
      height: height,
      child: CustomPaint(
        painter: _SparkPainter(
          values: padded,
          labels: labels,
          barColor: colors.lime,
          emptyColor: colors.line,
          labelColor: colors.text3,
        ),
        size: Size.infinite,
      ),
    );
  }
}

class _SparkPainter extends CustomPainter {
  _SparkPainter({
    required this.values,
    required this.labels,
    required this.barColor,
    required this.emptyColor,
    required this.labelColor,
  });

  final List<int> values;
  final List<String> labels;
  final Color barColor;
  final Color emptyColor;
  final Color labelColor;

  @override
  void paint(Canvas canvas, Size size) {
    final rect = Rect.fromLTRB(4, 8, size.width - 4, size.height - 22);
    if (rect.width <= 0 || rect.height <= 0) return;
    final high = math.max(1, values.fold<int>(0, math.max));
    const gap = 8.0;
    final barWidth = math.min(20.0, math.max(8.0, (rect.width - gap * 6) / 7));
    final total = barWidth * 7 + gap * 6;
    final start = rect.left + math.max(0.0, (rect.width - total) / 2);
    final chartHeight = math.min(72.0, rect.height);
    final labelPainter = TextPainter(textDirection: TextDirection.ltr);
    for (var i = 0; i < 7; i++) {
      final value = values[i];
      final x = start + i * (barWidth + gap);
      final h = math.max(3.0, chartHeight * value / high);
      final bar = RRect.fromRectAndRadius(
        Rect.fromLTWH(x, rect.bottom - h, barWidth, h),
        const Radius.circular(4),
      );
      canvas.drawRRect(bar, Paint()..color = value > 0 ? barColor : emptyColor);
      labelPainter
        ..text = TextSpan(
          text: i < labels.length ? labels[i] : '',
          style: TextStyle(fontSize: 8, color: labelColor),
        )
        ..layout();
      labelPainter.paint(
        canvas,
        Offset(x + (barWidth - labelPainter.width) / 2, rect.bottom + 4),
      );
    }
  }

  @override
  bool shouldRepaint(covariant _SparkPainter old) =>
      old.values != values || old.barColor != barColor || old.labels != labels;
}