import 'package:material_ui/material_ui.dart';

import 'app_store_provider.dart';

/// 全局字号调节的支持代码。
///
/// 设计上只有**一个**缩放来源：`AppStore.fontScale`，由 `main.dart` 注入
/// `MediaQuery.textScaler`。这样缩放参与布局计算（换行、行高、点击区域都跟着变），
/// 而不是把渲染结果整体拉伸。
///
/// 因此这里的 [MonoScope] 不做"字号乘法"——在已经全局缩放的树里再乘一次会双重放大。
/// `MediaQuery` 覆盖是**绝对值替换**，所以它直接把等宽区域的 `textScaler`
/// 换成 `monoFontScale`，与全局 `fontScale` 无关。
class MonoScope extends StatelessWidget {
  const MonoScope({super.key, required this.child});

  final Widget child;

  @override
  Widget build(BuildContext context) {
    final store = AppStoreProvider.of(context);
    return MediaQuery(
      data: MediaQuery.of(context).copyWith(
        textScaler: TextScaler.linear(store.monoFontScale),
      ),
      child: child,
    );
  }
}

/// 把 `AppStore.fontScale` 注入全树的 `MediaQuery.textScaler`。
///
/// 直接挂给 `MaterialApp.builder`，也供测试直接调用——保证测的就是生产路径。
Widget applyGlobalTextScale(BuildContext context, Widget? child) {
  final store = AppStoreProvider.of(context);
  return MediaQuery(
    data: MediaQuery.of(context).copyWith(textScaler: TextScaler.linear(store.fontScale)),
    child: child ?? const SizedBox.shrink(),
  );
}

/// 字号档位：85%–150%，5% 一档，默认 100%。
class FontScalePresets {
  const FontScalePresets._();

  static const double min = 0.85;
  static const double max = 1.50;
  static const double step = 0.05;
  static const double normal = 1.0;

  /// 常用四档，供设置页快捷按钮使用。
  static const List<({String label, double value})> quick = [
    (label: '较小', value: 0.85),
    (label: '标准', value: 1.0),
    (label: '较大', value: 1.25),
    (label: '特大', value: 1.5),
  ];

  /// 吸附到 5% 网格并夹在支持区间内，同时消掉浮点噪声。
  static double clamp(double value) {
    final snapped = (value / step).round() * step;
    return double.parse(snapped.clamp(min, max).toStringAsFixed(2));
  }

  static String label(double value) => '${(value * 100).round()}%';
}
