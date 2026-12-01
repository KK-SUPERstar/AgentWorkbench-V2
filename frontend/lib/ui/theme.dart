import 'package:material_ui/material_ui.dart';

/// Design tokens carried over from the Qt shell so the migration keeps the
/// same visual language (dark canvas, lime accent, 13px baseline).
class AppColors {
  const AppColors({
    required this.canvas,
    required this.surface,
    required this.surface2,
    required this.surface3,
    required this.line,
    required this.lineSoft,
    required this.text,
    required this.text2,
    required this.text3,
    required this.primary,
    required this.primaryFg,
    required this.lime,
    required this.success,
    required this.warning,
    required this.danger,
  });

  final Color canvas;
  final Color surface;
  final Color surface2;
  final Color surface3;
  final Color line;
  final Color lineSoft;
  final Color text;
  final Color text2;
  final Color text3;
  final Color primary;
  final Color primaryFg;
  final Color lime;
  final Color success;
  final Color warning;
  final Color danger;

  static const dark = AppColors(
    canvas: Color(0xFF0B1220),
    surface: Color(0xFF111A2B),
    surface2: Color(0xFF16213A),
    surface3: Color(0xFF1D2A45),
    line: Color(0xFF26334D),
    lineSoft: Color(0xFF1C2740),
    text: Color(0xFFE6EDF9),
    text2: Color(0xFFB9C6DC),
    text3: Color(0xFF8FA6C8),
    primary: Color(0xFF2563EB),
    primaryFg: Color(0xFFFFFFFF),
    lime: Color(0xFFC8F26B),
    success: Color(0xFF34D399),
    warning: Color(0xFFF59E0B),
    danger: Color(0xFFF87171),
  );

  static const light = AppColors(
    canvas: Color(0xFFF5F7FB),
    surface: Color(0xFFFFFFFF),
    surface2: Color(0xFFF1F4F9),
    surface3: Color(0xFFE7ECF4),
    line: Color(0xFFD7DEEA),
    lineSoft: Color(0xFFE8EDF5),
    text: Color(0xFF101828),
    text2: Color(0xFF475467),
    text3: Color(0xFF667085),
    primary: Color(0xFF2563EB),
    primaryFg: Color(0xFFFFFFFF),
    lime: Color(0xFFB8E84A),
    success: Color(0xFF059669),
    warning: Color(0xFFB45309),
    danger: Color(0xFFDC2626),
  );
}

class AppTheme {
  static ThemeData build(AppColors c, {bool dark = true}) {
    final base = dark ? ThemeData.dark(useMaterial3: true) : ThemeData.light(useMaterial3: true);
    return base.copyWith(
      scaffoldBackgroundColor: c.canvas,
      canvasColor: c.canvas,
      colorScheme: base.colorScheme.copyWith(
        primary: c.primary,
        surface: c.surface,
        error: c.danger,
        onPrimary: c.primaryFg,
        onSurface: c.text,
      ),
      dividerColor: c.lineSoft,
      textTheme: base.textTheme.apply(
        bodyColor: c.text,
        displayColor: c.text,
        fontSizeFactor: 1.0,
      ),
      tooltipTheme: const TooltipThemeData(waitDuration: Duration(milliseconds: 350)),
      scrollbarTheme: ScrollbarThemeData(
        thumbColor: WidgetStatePropertyAll(c.line),
        thickness: const WidgetStatePropertyAll(6),
      ),
      inputDecorationTheme: InputDecorationTheme(
        filled: true,
        fillColor: c.surface2,
        hintStyle: TextStyle(color: c.text3, fontSize: 12),
        contentPadding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
        border: OutlineInputBorder(
          borderRadius: BorderRadius.circular(8),
          borderSide: BorderSide(color: c.lineSoft),
        ),
        enabledBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(8),
          borderSide: BorderSide(color: c.lineSoft),
        ),
        focusedBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(8),
          borderSide: BorderSide(color: c.primary),
        ),
      ),
    );
  }
}

/// Inherited access to the active palette.
class Palette extends InheritedWidget {
  const Palette({super.key, required this.colors, required this.isDark, required super.child});

  final AppColors colors;
  final bool isDark;

  static AppColors of(BuildContext context) {
    final widget = context.dependOnInheritedWidgetOfExactType<Palette>();
    return widget?.colors ?? AppColors.dark;
  }

  static bool darkOf(BuildContext context) =>
      context.dependOnInheritedWidgetOfExactType<Palette>()?.isDark ?? true;

  @override
  bool updateShouldNotify(Palette oldWidget) => oldWidget.colors != colors || oldWidget.isDark != isDark;
}