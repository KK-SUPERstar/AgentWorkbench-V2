import 'package:flutter/material.dart';

import '../../core/app_store.dart';
import '../theme.dart';
import '../widgets.dart';

class SupervisionPage extends StatefulWidget {
  const SupervisionPage({super.key, required this.store});

  final AppStore store;

  @override
  State<SupervisionPage> createState() => _SupervisionPageState();
}

class _SupervisionPageState extends State<SupervisionPage> {
  List<Map<String, dynamic>> _supervisors = const [];
  List<Map<String, dynamic>> _alerts = const [];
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
      final supervisors = await api.get('/supervisors');
      final alerts = await api.get('/supervisors/alerts/all', query: {'limit': 50});
      if (!mounted) return;
      setState(() {
        _supervisors = _items(supervisors);
        _alerts = _items(alerts);
        _error = null;
      });
    } catch (error) {
      if (!mounted) return;
      setState(() => _error = '$error');
    }
  }

  List<Map<String, dynamic>> _items(dynamic data) {
    final items = (data is Map ? data['items'] : null) as List? ?? const [];
    return items.whereType<Map>().map((e) => e.cast<String, dynamic>()).toList();
  }

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(20, 16, 20, 8),
          child: Row(
            children: [
              Expanded(
                child: SectionHeader(
                  title: '监督',
                  subtitle: '${_supervisors.length} 个监督器 · ${_alerts.length} 条告警',
                ),
              ),
              IconButton(onPressed: _load, icon: const Icon(Icons.refresh, size: 17)),
            ],
          ),
        ),
        if (_error != null)
          Padding(padding: const EdgeInsets.symmetric(horizontal: 20), child: Text(_error!, style: TextStyle(color: colors.danger, fontSize: 11))),
        Expanded(
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Expanded(
                child: Padding(
                  padding: const EdgeInsets.fromLTRB(20, 4, 10, 20),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text('监督器', style: TextStyle(fontSize: 11, fontWeight: FontWeight.w700, color: colors.text2)),
                      const SizedBox(height: 6),
                      if (_supervisors.isEmpty)
                        Text('暂无监督器；可在 S5 通过对话框创建（规则、目标会话、自动暂停）',
                            style: TextStyle(fontSize: 11, color: colors.text3))
                      else
                        Expanded(
                          child: ListView.builder(
                            itemCount: _supervisors.length,
                            itemBuilder: (context, index) {
                              final item = _supervisors[index];
                              return Padding(
                                padding: const EdgeInsets.only(bottom: 6),
                                child: SurfaceCard(
                                  child: Row(
                                    children: [
                                      const Icon(Icons.shield_outlined, size: 16),
                                      const SizedBox(width: 8),
                                      Expanded(
                                        child: Column(
                                          crossAxisAlignment: CrossAxisAlignment.start,
                                          children: [
                                            Text(item['name'] as String? ?? '未命名监督器',
                                                style: TextStyle(fontSize: 12, fontWeight: FontWeight.w600, color: colors.text)),
                                            Text('目标会话：${(item['target_session_ids'] as List?)?.length ?? 0}',
                                                style: TextStyle(fontSize: 10, color: colors.text3)),
                                          ],
                                        ),
                                      ),
                                      Pill(label: item['mode'] as String? ?? 'remind', tone: Tone.idle),
                                      if (item['auto_pause'] == true) ...[
                                        const SizedBox(width: 6),
                                        const Pill(label: '自动暂停', tone: Tone.warn),
                                      ],
                                    ],
                                  ),
                                ),
                              );
                            },
                          ),
                        ),
                    ],
                  ),
                ),
              ),
              Expanded(
                child: Padding(
                  padding: const EdgeInsets.fromLTRB(0, 4, 20, 20),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text('告警流', style: TextStyle(fontSize: 11, fontWeight: FontWeight.w700, color: colors.text2)),
                      const SizedBox(height: 6),
                      if (_alerts.isEmpty)
                        Text('暂无告警', style: TextStyle(fontSize: 11, color: colors.text3))
                      else
                        Expanded(
                          child: ListView.builder(
                            itemCount: _alerts.length,
                            itemBuilder: (context, index) {
                              final alert = _alerts[index];
                              final level = alert['level'] as String? ?? 'info';
                              return Padding(
                                padding: const EdgeInsets.only(bottom: 6),
                                child: SurfaceCard(
                                  raised: true,
                                  child: Column(
                                    crossAxisAlignment: CrossAxisAlignment.start,
                                    children: [
                                      Row(
                                        children: [
                                          Pill(
                                            label: level,
                                            tone: level == 'critical' || level == 'error' ? Tone.error : (level == 'warn' ? Tone.warn : Tone.idle),
                                          ),
                                          const SizedBox(width: 6),
                                          Expanded(
                                            child: Text(alert['title'] as String? ?? alert['kind'] as String? ?? '告警',
                                                style: TextStyle(fontSize: 11, fontWeight: FontWeight.w600, color: colors.text)),
                                          ),
                                          Text(relativeTime(alert['created_at'] as String?), style: TextStyle(fontSize: 9, color: colors.text3)),
                                        ],
                                      ),
                                      if (alert['detail'] != null)
                                        Padding(
                                          padding: const EdgeInsets.only(top: 4),
                                          child: Text('${alert['detail']}', style: TextStyle(fontSize: 10.5, color: colors.text3), maxLines: 3, overflow: TextOverflow.ellipsis),
                                        ),
                                    ],
                                  ),
                                ),
                              );
                            },
                          ),
                        ),
                    ],
                  ),
                ),
              ),
            ],
          ),
        ),
      ],
    );
  }
}