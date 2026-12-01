import 'dart:convert';
import 'dart:math' as math;

import 'package:material_ui/material_ui.dart';

import '../../core/app_store.dart';
import '../../core/models.dart';
import '../theme.dart';
import '../widgets.dart';

/// Interactive topology canvas: draggable session nodes, directed edges from
/// collaborations, pan/zoom, connect mode and layout persistence.
class TopologyCanvas extends StatefulWidget {
  const TopologyCanvas({
    super.key,
    required this.store,
    required this.sessions,
    required this.edges,
    required this.positions,
    required this.onMove,
    required this.onSelectNode,
    required this.onConnect,
    required this.selectedSessionId,
  });

  final AppStore store;
  final List<SessionModel> sessions;
  final List<Map<String, dynamic>> edges;
  final Map<String, Offset> positions;
  final void Function(String sessionId, Offset position) onMove;
  final void Function(String sessionId) onSelectNode;
  final void Function(String fromId, String toId) onConnect;
  final String? selectedSessionId;

  @override
  State<TopologyCanvas> createState() => _TopologyCanvasState();
}

class _TopologyCanvasState extends State<TopologyCanvas> {
  final _transform = TransformationController();
  String? _connectSource;
  bool _connectMode = false;
  static const nodeSize = Size(190, 76);
  static const canvasSize = Size(2200, 1500);

  @override
  void dispose() {
    _transform.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    return Stack(
      children: [
        InteractiveViewer(
          transformationController: _transform,
          constrained: false,
          boundaryMargin: const EdgeInsets.all(400),
          minScale: 0.3,
          maxScale: 2.2,
          child: SizedBox(
            width: canvasSize.width,
            height: canvasSize.height,
            child: Stack(
              children: [
                Positioned.fill(
                  child: CustomPaint(
                    painter: _EdgePainter(
                      edges: widget.edges,
                      positions: widget.positions,
                      colors: colors,
                      nodeSize: nodeSize,
                    ),
                  ),
                ),
                for (final session in widget.sessions)
                  Positioned(
                    left: widget.positions[session.id]?.dx ?? 0,
                    top: widget.positions[session.id]?.dy ?? 0,
                    child: GestureDetector(
                      onPanUpdate: (details) {
                        final current = widget.positions[session.id] ?? Offset.zero;
                        widget.onMove(session.id, current + details.delta);
                      },
                      onTap: () => _onTapNode(session.id),
                      child: _NodeCard(
                        session: session,
                        selected: session.id == widget.selectedSessionId,
                        connectSource: session.id == _connectSource,
                        width: nodeSize.width,
                        height: nodeSize.height,
                      ),
                    ),
                  ),
              ],
            ),
          ),
        ),
        Positioned(
          right: 14,
          top: 12,
          child: SurfaceCard(
            padding: const EdgeInsets.all(6),
            child: Row(
              children: [
                IconButton(
                  tooltip: '缩小',
                  onPressed: () => _zoom(0.85),
                  icon: const Icon(Icons.remove, size: 16),
                ),
                IconButton(
                  tooltip: '放大',
                  onPressed: () => _zoom(1.18),
                  icon: const Icon(Icons.add, size: 16),
                ),
                IconButton(
                  tooltip: '自适应',
                  onPressed: _fit,
                  icon: const Icon(Icons.fit_screen, size: 16),
                ),
                IconButton(
                  tooltip: '自动布局',
                  onPressed: widget.sessions.isEmpty ? null : _autoLayout,
                  icon: const Icon(Icons.auto_fix_high, size: 16),
                ),
                const SizedBox(width: 4),
                FilterChip(
                  label: const Text('连线模式', style: TextStyle(fontSize: 10.5)),
                  selected: _connectMode,
                  onSelected: (value) => setState(() {
                    _connectMode = value;
                    _connectSource = null;
                  }),
                ),
              ],
            ),
          ),
        ),
        if (_connectMode)
          Positioned(
            left: 14,
            bottom: 12,
            child: SurfaceCard(
              padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
              child: Text(
                _connectSource == null ? '点击源节点，再点击目标节点建立有向边' : '已选源节点，点击目标节点完成连线',
                style: TextStyle(fontSize: 10.5, color: colors.text2),
              ),
            ),
          ),
      ],
    );
  }

  void _onTapNode(String sessionId) {
    if (_connectMode) {
      if (_connectSource == null) {
        setState(() => _connectSource = sessionId);
        return;
      }
      if (_connectSource == sessionId) {
        setState(() => _connectSource = null);
        return;
      }
      widget.onConnect(_connectSource!, sessionId);
      setState(() => _connectSource = null);
      return;
    }
    widget.onSelectNode(sessionId);
  }

  void _zoom(double factor) {
    _transform.value = _transform.value.clone()..scaleByDouble(factor, factor, factor, 1);
  }

  void _fit() {
    _transform.value = Matrix4.identity();
  }

  void _autoLayout() {
    final count = widget.sessions.length;
    final radius = math.max(240.0, count * 26.0);
    final center = Offset(canvasSize.width / 2, canvasSize.height / 2);
    for (var i = 0; i < count; i += 1) {
      final angle = (2 * math.pi * i / count) - math.pi / 2;
      final position = Offset(
        center.dx + radius * math.cos(angle) - nodeSize.width / 2,
        center.dy + radius * math.sin(angle) - nodeSize.height / 2,
      );
      widget.onMove(widget.sessions[i].id, position);
    }
  }
}

class _NodeCard extends StatelessWidget {
  const _NodeCard({
    required this.session,
    required this.selected,
    required this.connectSource,
    required this.width,
    required this.height,
  });

  final SessionModel session;
  final bool selected;
  final bool connectSource;
  final double width;
  final double height;

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    final border = connectSource ? colors.warning : (selected ? colors.primary : colors.lineSoft);
    return Container(
      width: width,
      height: height,
      padding: const EdgeInsets.all(10),
      decoration: BoxDecoration(
        color: colors.surface,
        borderRadius: BorderRadius.circular(10),
        border: Border.all(color: border, width: selected || connectSource ? 1.6 : 1),
        boxShadow: selected ? [BoxShadow(color: colors.primary.withValues(alpha: 0.18), blurRadius: 10)] : null,
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Dot(tone: statusTone(session.status), size: 7),
              const SizedBox(width: 6),
              Expanded(
                child: Text(session.name,
                    maxLines: 1, overflow: TextOverflow.ellipsis,
                    style: TextStyle(fontSize: 12, fontWeight: FontWeight.w600, color: colors.text)),
              ),
            ],
          ),
          const SizedBox(height: 4),
          Text(
            session.modelDisplayName.isEmpty ? session.adapterType : session.modelDisplayName,
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
            style: TextStyle(fontSize: 9.5, color: colors.text3),
          ),
          const Spacer(),
          Row(
            children: [
              Pill(label: routeLabel(session.adapterType), tone: Tone.brand),
              const SizedBox(width: 5),
              Pill(label: session.status, tone: statusTone(session.status)),
            ],
          ),
        ],
      ),
    );
  }
}

class _EdgePainter extends CustomPainter {
  _EdgePainter({
    required this.edges,
    required this.positions,
    required this.colors,
    required this.nodeSize,
  });

  final List<Map<String, dynamic>> edges;
  final Map<String, Offset> positions;
  final AppColors colors;
  final Size nodeSize;

  @override
  void paint(Canvas canvas, Size size) {
    final paint = Paint()
      ..color = colors.line
      ..style = PaintingStyle.stroke
      ..strokeWidth = 1.6;
    final arrow = Paint()..color = colors.line;
    final active = Paint()
      ..color = colors.primary
      ..style = PaintingStyle.stroke
      ..strokeWidth = 2;
    for (final edge in edges) {
      final from = positions[edge['source'] as String? ?? ''];
      final to = positions[edge['target'] as String? ?? ''];
      if (from == null || to == null) continue;
      final start = Offset(from.dx + nodeSize.width, from.dy + nodeSize.height / 2);
      final end = Offset(to.dx, to.dy + nodeSize.height / 2);
      final bidirectional = edge['mode'] == 'two_way';
      final path = Path()
        ..moveTo(start.dx, start.dy)
        ..cubicTo(
          start.dx + (end.dx - start.dx) * 0.45, start.dy,
          start.dx + (end.dx - start.dx) * 0.55, end.dy,
          end.dx, end.dy,
        );
      canvas.drawPath(path, edge['selected'] == true ? active : paint);
      _drawArrow(canvas, arrow, end, start);
      if (bidirectional) _drawArrow(canvas, arrow, start, end);
    }
  }

  void _drawArrow(Canvas canvas, Paint paint, Offset tip, Offset from) {
    final direction = (tip - from);
    final angle = direction.direction;
    const length = 9.0;
    const spread = 0.45;
    final path = Path()
      ..moveTo(tip.dx, tip.dy)
      ..lineTo(tip.dx - length * math.cos(angle - spread), tip.dy - length * math.sin(angle - spread))
      ..lineTo(tip.dx - length * math.cos(angle + spread), tip.dy - length * math.sin(angle + spread))
      ..close();
    canvas.drawPath(path, paint);
  }

  @override
  bool shouldRepaint(covariant _EdgePainter oldDelegate) => true;
}

/// Layout helpers shared with the page (positions persist in `settings`).
class TopologyLayout {
  static Map<String, Offset> decode(String? raw, List<String> sessionIds) {
    final result = <String, Offset>{};
    if (raw != null && raw.isNotEmpty) {
      try {
        final decoded = jsonDecode(raw);
        if (decoded is Map) {
          decoded.forEach((key, value) {
            if (value is Map) {
              final x = (value['x'] as num?)?.toDouble();
              final y = (value['y'] as num?)?.toDouble();
              if (x != null && y != null) result[key.toString()] = Offset(x, y);
            }
          });
        }
      } catch (_) {
        // Corrupt layout falls back to the default grid.
      }
    }
    var index = 0;
    for (final id in sessionIds) {
      if (!result.containsKey(id)) {
        final column = index % 4;
        final row = index ~/ 4;
        result[id] = Offset(120 + column * 260, 100 + row * 150);
        index += 1;
      }
    }
    return result;
  }

  static String encode(Map<String, Offset> positions) {
    final data = <String, dynamic>{
      for (final entry in positions.entries) entry.key: {'x': entry.value.dx, 'y': entry.value.dy},
    };
    return jsonEncode(data);
  }
}