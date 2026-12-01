import 'package:material_ui/material_ui.dart';

/// Minimal rendering probe: a red screen with one label.
/// Used only to separate engine/present problems from UI-tree problems.
void main() {
  runApp(
    const MaterialApp(
      home: ColoredBox(
        color: Color(0xFFCC2222),
        child: Center(
          child: Text('SMOKE', style: TextStyle(color: Colors.white, fontSize: 48)),
        ),
      ),
    ),
  );
}
