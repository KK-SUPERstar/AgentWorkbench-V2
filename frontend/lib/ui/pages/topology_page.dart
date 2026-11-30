import 'package:flutter/material.dart';

import '../../core/app_store.dart';
import '../theme.dart';
import '../widgets.dart';

/// Topology skeleton: real sessions as nodes, real collaborations as edges.
/// S4 replaces the list with the interactive canvas (pan/zoom/connect/auto-layout).
class TopologyPage extends StatefulWidget {
  const TopologyPage({super.key, required this.store});

  final AppStore store;

  @override
  State<TopologyPage> createState() => _TopologyPageState();
}

class _TopologyPageState extends State<TopologyPage> {
  List<Map<String, dynamic>> _collaborations = const [];
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    final api = widget.store.api;
    if (api == null) return;
    try {
      final data = await api.get('/collaborations');
      final items = (data is Map ? data['items'] : null) as List? ?? const [];
      if (!mounted) return;
      setState(() {
        _collaborations = items.whereType<Map>().map((e) => e.cast<String, dynamic>()).toList();
        _error = null;
      });
    } catch (error) {
      if (!mounted) return;
      setState(() => _error = '$error');
    }
  }

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    final sessions = widget.store.sessions;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(20, 16, 20, 8),
          child: SectionHeader(
            title: '协作拓扑',
            subtitle: '${sessions.length} 个节点 · ${_collaborations.length} 条协作',
            trailing: IconButton(onPressed: _load, icon: const Icon(Icons.refresh, size: 17)),
          ),
        ),
        if (_error != null) Padding(padding: const EdgeInsets.symmetric(horizontal: 20), child: Text(_error!, style: TextStyle(color: colors.danger, fontSize: 11))),
        Expanded(
          child: sessions.isEmpty
              ? const EmptyState(icon: Icons.account_tree_outlined, title: '暂无会话节点', detail: '创建会话后，拓扑会以有向图展示协作关系')
              : ListView(
                  padding: const EdgeInsets.fromLTRB(20, 8, 20, 20),
                  children: [
                    Wrap(
                      spacing: 10,
                      runSpacing: 10,
                      children: [
                        for (final session in sessions)
                          _NodeCard(
                            name: session.name,
                            route: routeLabel(session.adapterType),
                            status: session.status,
                            active: session.id == widget.store.selectedId,
                            onTap: () {
                              widget.store.setPage(0);
                              widget.store.selectSession(session.id);
                            },
                          ),
                      ],
                    ),
                    const SizedBox(height: 18),
                    Text('有向边', style: TextStyle(fontSize: 11, fontWeight: FontWeight.w700, color: colors.text2)),
                    const SizedBox(height: 6),
                    if (_collaborations.isEmpty)
                      Text('当前没有进行中的协作', style: TextStyle(fontSize: 11, color: colors.text3))
                    else
                      for (final collab in _collaborations)
                        Padding(
                          padding: const EdgeInsets.only(bottom: 6),
                          child: SurfaceCard(
                            child: Row(
                              children: [
                                const Icon(Icons.arrow_forward, size: 15),
                                const SizedBox(width: 8),
                                Expanded(
                                  child: Text(
                                    '${collab['initiator_session_id'] ?? '?'} → ${collab['partner_session_id'] ?? '?'}'
                                    ' · ${collab['mode'] ?? ''} · ${collab['status'] ?? ''}',
                                    style: TextStyle(fontSize: 11.5, color: colors.text),
                                  ),
                                ),
                                Pill(label: '${collab['direction'] ?? ''}', tone: Tone.idle),
                              ],
                            ),
                          ),
                        ),
                    const SizedBox(height: 16),
                    Text(
                      '交互式画布（平移/缩放/连线/自动布局/位置保存）在 S4 完成；当前展示为真实协作数据的等价视图。',
                      style: TextStyle(fontSize: 10, color: colors.text3),
                    ),
                  ],
                ),
        ),
      ],
    );
  }
}

class _NodeCard extends StatelessWidget {
  const _NodeCard({
    required this.name,
    required this.route,
    required this.status,
    required this.active,
    required this.onTap,
  });

  final String name;
  final String route;
  final String status;
  final bool active;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    return GestureDetector(
      onTap: onTap,
      child: Container(
        width: 200,
        padding: const EdgeInsets.all(12),
        decoration: BoxDecoration(
          color: colors.surface,
          borderRadius: BorderRadius.circular(10),
          border: Border.all(color: active ? colors.primary : colors.lineSoft, width: active ? 1.4 : 1),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Dot(tone: statusTone(status), size: 7),
                const SizedBox(width: 6),
                Expanded(
                  child: Text(name, maxLines: 1, overflow: TextOverflow.ellipsis,
                      style: TextStyle(fontSize: 12, fontWeight: FontWeight.w600, color: colors.text)),
                ),
              ],
            ),
            const SizedBox(height: 6),
            Row(
              children: [
                Pill(label: route, tone: Tone.brand),
                const SizedBox(width: 6),
                Text(status, style: TextStyle(fontSize: 9.5, color: colors.text3)),
              ],
            ),
          ],
        ),
      ),
    );
  }
}