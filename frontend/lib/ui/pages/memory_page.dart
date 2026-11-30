import 'package:flutter/material.dart';

import '../../core/app_store.dart';
import '../theme.dart';
import '../widgets.dart';

/// Memory center: five tabs mirror the Qt screen (spaces/archive/grants/audit/settings).
class MemoryPage extends StatefulWidget {
  const MemoryPage({super.key, required this.store});

  final AppStore store;

  @override
  State<MemoryPage> createState() => _MemoryPageState();
}

class _MemoryPageState extends State<MemoryPage> with SingleTickerProviderStateMixin {
  late final TabController _tabs = TabController(length: 5, vsync: this);
  List<Map<String, dynamic>> _spaces = const [];
  List<Map<String, dynamic>> _grants = const [];
  List<Map<String, dynamic>> _audit = const [];
  List<Map<String, dynamic>> _entries = const [];
  Map<String, dynamic> _settings = const {};
  String? _spaceId;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    _tabs.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    final api = widget.store.api;
    if (api == null) return;
    try {
      final spaces = await api.get('/memory/spaces');
      final grants = await api.get('/memory/grants', query: {'include_revoked': true});
      final audit = await api.get('/memory/audit', query: {'limit': 100});
      final settings = await api.get('/memory/settings');
      if (!mounted) return;
      final spaceRows = _items(spaces);
      setState(() {
        _spaces = spaceRows;
        _grants = _items(grants);
        _audit = _items(audit);
        _settings = (settings as Map?)?.cast<String, dynamic>() ?? const {};
        _spaceId ??= spaceRows.isEmpty ? null : spaceRows.first['id'] as String?;
        _error = null;
      });
      if (_spaceId != null) await _loadEntries(_spaceId!);
    } catch (error) {
      if (!mounted) return;
      setState(() => _error = '$error');
    }
  }

  Future<void> _loadEntries(String spaceId) async {
    final api = widget.store.api;
    if (api == null) return;
    try {
      final data = await api.get('/memory/entries', query: {'space_id': spaceId, 'include_deleted': true, 'limit': 200});
      if (!mounted) return;
      setState(() => _entries = _items(data));
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    }
  }

  Future<void> _restore(String entryId) async {
    final api = widget.store.api;
    if (api == null) return;
    try {
      await api.post('/memory/entries/$entryId/restore');
      if (_spaceId != null) await _loadEntries(_spaceId!);
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    }
  }

  Future<void> _revoke(String grantId) async {
    final api = widget.store.api;
    if (api == null) return;
    try {
      await api.delete('/memory/grants/$grantId');
      await _load();
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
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
          padding: const EdgeInsets.fromLTRB(20, 16, 20, 6),
          child: Row(
            children: [
              Expanded(
                child: SectionHeader(
                  title: '记忆中心',
                  subtitle: '${_spaces.length} 个空间 · ${_grants.length} 条授权 · ${_audit.length} 条审计',
                ),
              ),
              IconButton(onPressed: _load, icon: const Icon(Icons.refresh, size: 17)),
            ],
          ),
        ),
        if (_error != null)
          Padding(padding: const EdgeInsets.symmetric(horizontal: 20), child: Text(_error!, style: TextStyle(color: colors.danger, fontSize: 11))),
        TabBar(
          controller: _tabs,
          isScrollable: true,
          tabAlignment: TabAlignment.start,
          labelStyle: const TextStyle(fontSize: 11.5),
          tabs: const [
            Tab(text: '空间浏览'),
            Tab(text: '归档'),
            Tab(text: '授权'),
            Tab(text: '审计'),
            Tab(text: '设置'),
          ],
        ),
        Expanded(
          child: TabBarView(
            controller: _tabs,
            children: [
              _spacesTab(colors),
              _archiveTab(colors),
              _grantsTab(colors),
              _auditTab(colors),
              _settingsTab(colors),
            ],
          ),
        ),
      ],
    );
  }

  Widget _spacesTab(AppColors colors) {
    if (_spaces.isEmpty) {
      return const EmptyState(icon: Icons.psychology_outlined, title: '暂无记忆空间', detail: '项目/会话/工作组空间随会话与任务自动建立');
    }
    return Row(
      children: [
        SizedBox(
          width: 220,
          child: ListView.builder(
            padding: const EdgeInsets.fromLTRB(20, 10, 8, 20),
            itemCount: _spaces.length,
            itemBuilder: (context, index) {
              final space = _spaces[index];
              final id = space['id'] as String? ?? '';
              final selected = id == _spaceId;
              return GestureDetector(
                onTap: () {
                  setState(() => _spaceId = id);
                  _loadEntries(id);
                },
                child: Container(
                  margin: const EdgeInsets.only(bottom: 4),
                  padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 8),
                  decoration: BoxDecoration(
                    color: selected ? colors.surface2 : Colors.transparent,
                    borderRadius: BorderRadius.circular(7),
                  ),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(space['name'] as String? ?? id, maxLines: 1, overflow: TextOverflow.ellipsis,
                          style: TextStyle(fontSize: 11.5, fontWeight: FontWeight.w600, color: colors.text)),
                      Text('${space['kind']} · ${id}', style: TextStyle(fontSize: 9, color: colors.text3), maxLines: 1, overflow: TextOverflow.ellipsis),
                    ],
                  ),
                ),
              );
            },
          ),
        ),
        Expanded(
          child: Padding(
            padding: const EdgeInsets.fromLTRB(8, 10, 20, 20),
            child: _entries.isEmpty
                ? const EmptyState(icon: Icons.memory, title: '该空间暂无条目')
                : ListView.builder(
                    itemCount: _entries.length,
                    itemBuilder: (context, index) {
                      final entry = _entries[index];
                      final deleted = entry['deleted_at'] != null;
                      return Padding(
                        padding: const EdgeInsets.only(bottom: 6),
                        child: SurfaceCard(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Row(
                                children: [
                                  Expanded(
                                    child: Text(entry['title'] as String? ?? '(无标题)',
                                        style: TextStyle(fontSize: 12, fontWeight: FontWeight.w600, color: colors.text)),
                                  ),
                                  Pill(label: entry['kind'] as String? ?? 'note', tone: Tone.idle),
                                  if (deleted) ...[
                                    const SizedBox(width: 6),
                                    const Pill(label: '已删除', tone: Tone.error),
                                  ],
                                ],
                              ),
                              const SizedBox(height: 4),
                              Text('${entry['content'] ?? ''}', maxLines: 3, overflow: TextOverflow.ellipsis,
                                  style: TextStyle(fontSize: 10.5, color: colors.text2)),
                            ],
                          ),
                        ),
                      );
                    },
                  ),
          ),
        ),
      ],
    );
  }

  Widget _archiveTab(AppColors colors) {
    final deleted = _entries.where((e) => e['deleted_at'] != null).toList();
    if (deleted.isEmpty) {
      return const EmptyState(icon: Icons.inventory_2_outlined, title: '没有已删除条目');
    }
    return ListView.builder(
      padding: const EdgeInsets.all(20),
      itemCount: deleted.length,
      itemBuilder: (context, index) {
        final entry = deleted[index];
        return Padding(
          padding: const EdgeInsets.only(bottom: 6),
          child: SurfaceCard(
            child: Row(
              children: [
                Expanded(
                  child: Text(entry['title'] as String? ?? '(无标题)',
                      style: TextStyle(fontSize: 11.5, color: colors.text)),
                ),
                TextButton(
                  onPressed: () => _restore(entry['id'] as String),
                  child: const Text('恢复', style: TextStyle(fontSize: 11)),
                ),
              ],
            ),
          ),
        );
      },
    );
  }

  Widget _grantsTab(AppColors colors) {
    if (_grants.isEmpty) {
      return const EmptyState(icon: Icons.key_outlined, title: '暂无授权记录');
    }
    return ListView.builder(
      padding: const EdgeInsets.all(20),
      itemCount: _grants.length,
      itemBuilder: (context, index) {
        final grant = _grants[index];
        final revoked = grant['revoked_at'] != null;
        return Padding(
          padding: const EdgeInsets.only(bottom: 6),
          child: SurfaceCard(
            child: Row(
              children: [
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text('${grant['permission']} · ${grant['mode']}',
                          style: TextStyle(fontSize: 11.5, fontWeight: FontWeight.w600, color: colors.text)),
                      Text('session=${grant['session_id']} space=${grant['space_id']}',
                          style: TextStyle(fontSize: 9.5, color: colors.text3), maxLines: 1, overflow: TextOverflow.ellipsis),
                    ],
                  ),
                ),
                Pill(label: revoked ? '已撤销' : '有效', tone: revoked ? Tone.idle : Tone.live),
                if (!revoked)
                  TextButton(
                    onPressed: () => _revoke(grant['id'] as String),
                    child: const Text('撤销', style: TextStyle(fontSize: 11)),
                  ),
              ],
            ),
          ),
        );
      },
    );
  }

  Widget _auditTab(AppColors colors) {
    if (_audit.isEmpty) {
      return const EmptyState(icon: Icons.receipt_long_outlined, title: '暂无审计记录');
    }
    return ListView.builder(
      padding: const EdgeInsets.all(20),
      itemCount: _audit.length,
      itemBuilder: (context, index) {
        final row = _audit[index];
        return Padding(
          padding: const EdgeInsets.only(bottom: 4),
          child: Row(
            children: [
              Pill(label: row['action'] as String? ?? '', tone: Tone.idle),
              const SizedBox(width: 8),
              Expanded(
                child: Text('${row['reason'] ?? ''}',
                    maxLines: 1, overflow: TextOverflow.ellipsis, style: TextStyle(fontSize: 10.5, color: colors.text2)),
              ),
              Text(relativeTime(row['created_at'] as String?), style: TextStyle(fontSize: 9, color: colors.text3)),
            ],
          ),
        );
      },
    );
  }

  Widget _settingsTab(AppColors colors) {
    return ListView(
      padding: const EdgeInsets.all(20),
      children: [
        SurfaceCard(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text('记忆设置', style: TextStyle(fontSize: 12, fontWeight: FontWeight.w700, color: colors.text)),
              const SizedBox(height: 8),
              for (final entry in _settings.entries)
                Padding(
                  padding: const EdgeInsets.only(bottom: 4),
                  child: Text('${entry.key}: ${entry.value}', style: TextStyle(fontSize: 11, color: colors.text2)),
                ),
              const SizedBox(height: 8),
              Row(
                children: [
                  FilledButton(
                    onPressed: () async {
                      final api = widget.store.api;
                      if (api == null) return;
                      await api.patch('/memory/settings', body: {'auto_record': _settings['auto_record'] != true});
                      await _load();
                    },
                    child: Text('切换自动记录（当前 ${_settings['auto_record'] == true ? '开' : '关'}）', style: const TextStyle(fontSize: 11)),
                  ),
                ],
              ),
            ],
          ),
        ),
      ],
    );
  }
}