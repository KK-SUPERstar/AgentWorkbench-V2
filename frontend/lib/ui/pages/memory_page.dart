import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../../core/app_store.dart';
import '../../core/models.dart';
import '../theme.dart';
import '../widgets.dart';
import '../dialogs/memory_file_dialog.dart';

/// Memory center: spaces, entries, archive, grants, inheritance, members,
/// audit and settings. Every write goes through the same REST endpoints the
/// Qt screen used, so permission/audit side effects stay identical.
class MemoryPage extends StatefulWidget {
  const MemoryPage({super.key, required this.store});

  final AppStore store;

  @override
  State<MemoryPage> createState() => _MemoryPageState();
}

class _MemoryPageState extends State<MemoryPage> with SingleTickerProviderStateMixin {
  late final TabController _tabs = TabController(length: 6, vsync: this);
  List<Map<String, dynamic>> _spaces = const [];
  List<Map<String, dynamic>> _grants = const [];
  List<Map<String, dynamic>> _audit = const [];
  List<Map<String, dynamic>> _entries = const [];
  List<Map<String, dynamic>> _files = const [];
  List<Map<String, dynamic>> _searchHits = const [];
  Map<String, dynamic>? _spaceDetail;
  Map<String, dynamic> _settings = const {};
  String? _spaceId;
  String _query = '';
  String _auditAction = 'all';
  String? _auditSessionId;
  String? _error;
  bool _busy = false;
  bool _bootLoaded = false;
  String? _eventSignature;
  Timer? _refreshDebounce;

  @override
  void initState() {
    super.initState();
    widget.store.addListener(_onStoreReady);
    _load();
  }

  @override
  void dispose() {
    _refreshDebounce?.cancel();
    widget.store.removeListener(_onStoreReady);
    _tabs.dispose();
    super.dispose();
  }

  void _onStoreReady() {
    if (!_bootLoaded) {
      if (widget.store.api == null) return;
      _load();
      return;
    }
    _applyFocus();
    _refreshOnEvent();
  }

  /// The topology panel asks for a specific space; honour it once the space
  /// list is known, then clear the request so it never re-triggers.
  void _applyFocus() {
    final focus = widget.store.memoryFocusSpaceId;
    if (focus == null || _spaceId == focus) return;
    if (!_spaces.any((space) => space['id']?.toString() == focus)) return;
    widget.store.clearMemoryFocus();
    setState(() => _spaceId = focus);
    unawaited(_loadEntries(focus));
  }

  /// Parity with legacy `MemoryCenter.on_event`: refresh on session and
  /// memory-related runtime events, debounced so bursts (a turn writing five
  /// entries) collapse into one reload instead of five.
  void _refreshOnEvent() {
    final events = widget.store.recentEvents;
    if (events.isEmpty) return;
    final last = events.last;
    final kind = '${last['kind'] ?? ''}';
    final relevant = kind == 'session_created' ||
        kind == 'session_deleted' ||
        kind.startsWith('memory');
    if (!relevant) return;
    final signature = '${last['ts']}|$kind|${last['session_id']}';
    if (signature == _eventSignature) return;
    _eventSignature = signature;
    _refreshDebounce?.cancel();
    _refreshDebounce = Timer(const Duration(milliseconds: 250), () {
      if (!mounted) return;
      unawaited(_reloadAll());
    });
  }

  Future<void> _reloadAll() async {
    await _load();
    final spaceId = _spaceId;
    if (spaceId != null) await _loadEntries(spaceId);
  }


  Future<void> _load() async {
    final api = widget.store.api;
    if (api == null) return;
    _bootLoaded = true;
    try {
      final spaces = await api.memorySpaces();
      final grants = await api.memoryGrants();
      final audit = await api.get('/memory/audit', query: {'limit': 100});
      final settings = await api.get('/memory/settings');
      var files = <Map<String, dynamic>>[];
      try {
        files = _items(await api.get('/memory/files'));
      } catch (_) {
        files = const [];
      }
      if (!mounted) return;
      setState(() {
        _spaces = spaces;
        _grants = grants;
        _audit = _items(audit);
        _settings = (settings as Map?)?.cast<String, dynamic>() ?? const {};
        _files = files;
        if (_spaceId == null || !spaces.any((s) => s['id'] == _spaceId)) {
          _spaceId = spaces.isEmpty ? null : spaces.first['id']?.toString();
        }
        _error = null;
      });
      final focus = widget.store.memoryFocusSpaceId;
      if (focus != null && _spaces.any((space) => space['id']?.toString() == focus)) {
        widget.store.clearMemoryFocus();
        setState(() => _spaceId = focus);
      }
      if (_spaceId != null) {
        await _loadEntries(_spaceId!);
        await _loadSpaceDetail(_spaceId!);
      }
    } catch (error) {
      if (!mounted) return;
      setState(() => _error = '$error');
    }
  }

  /// 空间详情只补列表里没有的字段（状态、归属、创建时间），不覆盖列表行。
  Future<void> _loadSpaceDetail(String spaceId) async {
    final api = widget.store.api;
    if (api == null) return;
    Map<String, dynamic>? detail;
    try {
      detail = (await api.get('/memory/spaces/$spaceId') as Map?)?.cast<String, dynamic>();
    } catch (_) {
      detail = null;
    }
    if (!mounted || _spaceId != spaceId) return;
    setState(() => _spaceDetail = detail);
  }

  /// 跨空间检索：`/memory/search` 是全库范围，和当前空间内的条目过滤不是一回事。
  Future<void> _searchAcross(String query) async {
    final api = widget.store.api;
    if (api == null) return;
    final q = query.trim();
    if (q.isEmpty) {
      setState(() => _searchHits = const []);
      return;
    }
    try {
      final hits = _items(await api.get('/memory/search', query: {'q': q}));
      if (!mounted) return;
      setState(() => _searchHits = hits);
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    }
  }

  Future<void> _loadEntries(String spaceId) async {
    final api = widget.store.api;
    if (api == null) return;
    try {
      final data = await api.memoryEntries(
        spaceId,
        includeDeleted: true,
        query: _query.trim().isEmpty ? null : _query.trim(),
      );
      if (!mounted) return;
      setState(() => _entries = data);
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    }
  }

  Future<void> _createSpace() async {
    final api = widget.store.api;
    if (api == null) return;
    final values = await showDialog<Map<String, dynamic>>(
      context: context,
      builder: (context) => const _SpaceDialog(),
    );
    if (values == null) return;
    setState(() => _busy = true);
    try {
      await api.post('/memory/spaces', body: values);
      await _load();
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _archiveSpace() async {
    final api = widget.store.api;
    final id = _spaceId;
    if (api == null || id == null) return;
    final confirmed = await _confirm('归档记忆空间', '归档后该空间不再参与检索，条目保留。确定继续？');
    if (!confirmed) return;
    setState(() => _busy = true);
    try {
      await api.post('/memory/spaces/$id/archive');
      await _load();
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _writeEntry([Map<String, dynamic>? entry]) async {
    final api = widget.store.api;
    final spaceId = _spaceId;
    if (api == null || spaceId == null) return;
    final values = await showDialog<Map<String, dynamic>>(
      context: context,
      builder: (context) => _EntryDialog(entry: entry),
    );
    if (values == null) return;
    setState(() => _busy = true);
    try {
      await api.post('/memory/entries', body: {
        'space_id': spaceId,
        ...values,
        if (entry != null) 'entry_id': entry['id'],
      });
      if (entry != null) await _load();
      await _loadEntries(spaceId);
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _deleteEntry(String entryId, {bool hard = false}) async {
    final api = widget.store.api;
    if (api == null) return;
    final confirmed = await _confirm(hard ? '彻底删除条目' : '删除记忆条目', hard ? '该操作不可恢复，确定继续？' : '条目会进入归档，可随时恢复。');
    if (!confirmed) return;
    setState(() => _busy = true);
    try {
      await api.delete('/memory/entries/$entryId', query: {'hard': hard});
      if (_spaceId != null) await _loadEntries(_spaceId!);
      await _load();
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _restore(String entryId) async {
    final api = widget.store.api;
    if (api == null) return;
    try {
      await api.post('/memory/entries/$entryId/restore');
      if (_spaceId != null) await _loadEntries(_spaceId!);
      await _load();
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    }
  }

  Future<void> _createGrant() async {
    final api = widget.store.api;
    if (api == null) return;
    final values = await showDialog<Map<String, dynamic>>(
      context: context,
      builder: (context) => _GrantDialog(sessions: widget.store.sessions, spaces: _spaces),
    );
    if (values == null) return;
    setState(() => _busy = true);
    try {
      await api.post('/memory/grants', body: values);
      await _load();
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    } finally {
      if (mounted) setState(() => _busy = false);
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

  Future<void> _pruneGrants() async {
    final api = widget.store.api;
    if (api == null) return;
    try {
      await api.post('/memory/grants/prune');
      await _load();
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    }
  }

  Future<void> _inherit() async {
    final api = widget.store.api;
    final spaceId = _spaceId;
    if (api == null || spaceId == null) return;
    final values = await showDialog<Map<String, dynamic>>(
      context: context,
      builder: (context) => _InheritDialog(spaces: _spaces, toSpace: spaceId),
    );
    if (values == null) return;
    setState(() => _busy = true);
    try {
      await api.post('/memory/spaces/$spaceId/inherit', body: values);
      await _load();
      await _loadEntries(spaceId);
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _members() async {
    final api = widget.store.api;
    final spaceId = _spaceId;
    if (api == null || spaceId == null) return;
    final space = _spaces.firstWhere((s) => s['id'] == spaceId, orElse: () => const {});
    if (space['kind'] != 'workgroup') {
      setState(() => _error = '成员管理仅适用于工作组空间');
      return;
    }
    await showDialog<void>(
      context: context,
      builder: (context) => _MembersDialog(
        spaceId: spaceId,
        sessions: widget.store.sessions,
        store: widget.store,
      ),
    );
    await _load();
  }

  Future<void> _updateMemorySetting(String key, dynamic value) async {
    final api = widget.store.api;
    if (api == null) return;
    try {
      await api.patch('/memory/settings', body: {key: value});
      final settings = await api.get('/memory/settings');
      if (!mounted) return;
      setState(() => _settings = (settings as Map?)?.cast<String, dynamic>() ?? const {});
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    }
  }

  Future<bool> _confirm(String title, String detail) async {
    final result = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text(title, style: const TextStyle(fontSize: 14)),
        content: Text(detail, style: const TextStyle(fontSize: 12)),
        actions: [
          TextButton(onPressed: () => Navigator.of(context).pop(false), child: const Text('取消')),
          FilledButton(onPressed: () => Navigator.of(context).pop(true), child: const Text('确认')),
        ],
      ),
    );
    return result == true;
  }

  List<Map<String, dynamic>> _items(dynamic data) {
    final items = (data is Map ? data['items'] : null) as List? ?? const [];
    return items.whereType<Map>().map((e) => e.cast<String, dynamic>()).toList();
  }

  String _sessionName(String? id) {
    if (id == null) return '—';
    for (final session in widget.store.sessions) {
      if (session.id == id) return session.name;
    }
    return id;
  }

  Map<String, dynamic>? get _space => _spaces.where((s) => s['id'] == _spaceId).cast<Map<String, dynamic>?>().firstOrNull;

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
              IconButton(onPressed: _busy ? null : _load, icon: const Icon(Icons.refresh, size: 17)),
            ],
          ),
        ),
        if (_error != null)
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 20),
            child: Row(
              children: [
                Expanded(child: Text(_error!, style: TextStyle(fontSize: 11, color: colors.danger))),
                TextButton(onPressed: () => setState(() => _error = null), child: const Text('关闭', style: TextStyle(fontSize: 10))),
              ],
            ),
          ),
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
            Tab(text: '文件'),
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
              _filesTab(colors),
            ],
          ),
        ),
      ],
    );
  }

  Widget _spacesTab(AppColors colors) {
    if (_spaces.isEmpty) {
      return Column(
        children: [
          const Expanded(
            child: EmptyState(icon: Icons.psychology_outlined, title: '暂无记忆空间', detail: '项目/会话/工作组空间随会话与任务自动建立，也可手动创建'),
          ),
          Padding(
            padding: const EdgeInsets.only(bottom: 18),
            child: FilledButton(onPressed: _busy ? null : _createSpace, child: const Text('新建空间')),
          ),
        ],
      );
    }
    final space = _space;
    return Row(
      children: [
        SizedBox(
          width: 230,
          child: Column(
            children: [
              Expanded(
                child: ListView.builder(
                  padding: const EdgeInsets.fromLTRB(20, 10, 8, 6),
                  itemCount: _spaces.length,
                  itemBuilder: (context, index) {
                    final row = _spaces[index];
                    final id = row['id']?.toString() ?? '';
                    final selected = id == _spaceId;
                    return GestureDetector(
                      onTap: () {
                        setState(() {
                          _spaceId = id;
                          _spaceDetail = null;
                        });
                        _loadEntries(id);
                        _loadSpaceDetail(id);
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
                            Row(
                              children: [
                                Dot(tone: row['archived_at'] != null ? Tone.idle : Tone.live, size: 6),
                                const SizedBox(width: 5),
                                Expanded(
                                  child: Text(row['name']?.toString() ?? id,
                                      maxLines: 1, overflow: TextOverflow.ellipsis,
                                      style: TextStyle(fontSize: 11.5, fontWeight: FontWeight.w600, color: colors.text)),
                                ),
                              ],
                            ),
                            Text('${row['kind']} · $id',
                                style: TextStyle(fontSize: 9, color: colors.text3), maxLines: 1, overflow: TextOverflow.ellipsis),
                          ],
                        ),
                      ),
                    );
                  },
                ),
              ),
              Padding(
                padding: const EdgeInsets.fromLTRB(20, 0, 8, 14),
                child: SizedBox(
                  width: double.infinity,
                  child: OutlinedButton(
                    onPressed: _busy ? null : _createSpace,
                    child: const Text('新建空间', style: TextStyle(fontSize: 10.5)),
                  ),
                ),
              ),
            ],
          ),
        ),
        Expanded(
          child: Padding(
            padding: const EdgeInsets.fromLTRB(8, 10, 20, 20),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Row(
                  children: [
                    Expanded(
                      child: TextField(
                        decoration: const InputDecoration(
                          hintText: '搜索条目',
                          isDense: true,
                          prefixIcon: Icon(Icons.search, size: 15),
                          border: OutlineInputBorder(),
                        ),
                        style: const TextStyle(fontSize: 11),
                        onSubmitted: (value) {
                          setState(() => _query = value);
                          if (_spaceId != null) _loadEntries(_spaceId!);
                          _searchAcross(value);
                        },
                      ),
                    ),
                    const SizedBox(width: 8),
                    FilledButton(
                      onPressed: _busy ? null : () => _writeEntry(),
                      child: const Text('新建条目', style: TextStyle(fontSize: 10.5)),
                    ),
                  ],
                ),
                const SizedBox(height: 6),
                Wrap(
                  spacing: 6,
                  runSpacing: 4,
                  children: [
                    Pill(label: '${space?['kind'] ?? ''}', tone: Tone.brand),
                    if (space?['archived_at'] != null) const Pill(label: '已归档', tone: Tone.idle),
                    TextButton(onPressed: _busy ? null : _inherit, child: const Text('继承条目', style: TextStyle(fontSize: 10))),
                    TextButton(onPressed: _busy ? null : _members, child: const Text('成员', style: TextStyle(fontSize: 10))),
                    TextButton(onPressed: _busy || space?['archived_at'] != null ? null : _archiveSpace,
                        child: const Text('归档空间', style: TextStyle(fontSize: 10))),
                  ],
                ),
                if (_spaceDetail != null)
                  Padding(
                    padding: const EdgeInsets.only(top: 2),
                    child: Text(
                      '状态 ${_spaceDetail!['status'] ?? '—'} · 归属 ${_spaceDetail!['owner_id'] ?? '—'} · '
                      '创建 ${relativeTime(_spaceDetail!['created_at']?.toString()).isEmpty ? '—' : relativeTime(_spaceDetail!['created_at']?.toString())}',
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(fontSize: 9.5, color: colors.text3),
                    ),
                  ),
                if (_searchHits.isNotEmpty) ...[
                  const SizedBox(height: 6),
                  SurfaceCard(
                    padding: const EdgeInsets.all(9),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          '跨空间命中 ${_searchHits.length} 条（点击跳到对应空间）',
                          style: TextStyle(fontSize: 10, fontWeight: FontWeight.w700, color: colors.text2),
                        ),
                        const SizedBox(height: 4),
                        for (final hit in _searchHits.take(5))
                          InkWell(
                            onTap: () {
                              final id = hit['space_id']?.toString();
                              if (id == null || !_spaces.any((s) => s['id']?.toString() == id)) return;
                              setState(() {
                                _spaceId = id;
                                _spaceDetail = null;
                                _searchHits = const [];
                              });
                              _loadEntries(id);
                              _loadSpaceDetail(id);
                            },
                            child: Padding(
                              padding: const EdgeInsets.symmetric(vertical: 2),
                              child: Text(
                                '${hit['space_id'] ?? ''} · ${hit['title'] ?? hit['content'] ?? ''}',
                                maxLines: 1,
                                overflow: TextOverflow.ellipsis,
                                style: TextStyle(fontSize: 9.5, color: colors.text3),
                              ),
                            ),
                          ),
                      ],
                    ),
                  ),
                ],
                const SizedBox(height: 6),
                Expanded(
                  child: _entries.isEmpty
                      ? const EmptyState(icon: Icons.memory, title: '该空间暂无条目')
                      : ListView.builder(
                          itemCount: _entries.length,
                          itemBuilder: (context, index) => _entryCard(colors, _entries[index], archived: false),
                        ),
                ),
              ],
            ),
          ),
        ),
      ],
    );
  }

  Widget _entryCard(AppColors colors, Map<String, dynamic> entry, {required bool archived}) {
    final deleted = entry['deleted_at'] != null;
    return Padding(
      padding: const EdgeInsets.only(bottom: 6),
      child: GestureDetector(
        onTap: () => _showEntryDetail(entry),
        child: SurfaceCard(
        padding: const EdgeInsets.all(11),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Expanded(
                  child: Text(entry['title']?.toString() ?? '(无标题)',
                      maxLines: 1, overflow: TextOverflow.ellipsis,
                      style: TextStyle(fontSize: 12, fontWeight: FontWeight.w600, color: colors.text)),
                ),
                Pill(label: entry['kind']?.toString() ?? 'note', tone: Tone.idle),
                if (deleted) ...[
                  const SizedBox(width: 6),
                  const Pill(label: '已删除', tone: Tone.error),
                ],
              ],
            ),
            const SizedBox(height: 4),
            Text(entry['content']?.toString() ?? '', maxLines: archived ? 2 : 3, overflow: TextOverflow.ellipsis,
                style: TextStyle(fontSize: 10.5, color: colors.text2, height: 1.4)),
            const SizedBox(height: 4),
            Row(
              children: [
                Text(relativeTime(entry['updated_at']?.toString() ?? entry['created_at']?.toString()),
                    style: TextStyle(fontSize: 9, color: colors.text3)),
                const Spacer(),
                if (archived) ...[
                  TextButton(onPressed: _busy ? null : () => _restore(entry['id'] as String),
                      child: const Text('恢复', style: TextStyle(fontSize: 10))),
                  TextButton(
                      onPressed: _busy ? null : () => _deleteEntry(entry['id'] as String, hard: true),
                      child: const Text('彻底删除', style: TextStyle(fontSize: 10))),
                ] else ...[
                  TextButton(onPressed: _busy ? null : () => _writeEntry(entry),
                      child: const Text('编辑', style: TextStyle(fontSize: 10))),
                  TextButton(onPressed: _busy ? null : () => _deleteEntry(entry['id'] as String),
                      child: const Text('删除', style: TextStyle(fontSize: 10))),
                ],
              ],
            ),
          ],
          ),
        ),
      ),
    );
  }

  /// Legacy `SpaceBrowser` detail: full entry body, kind, provenance and
  /// version, read from the same endpoint the Qt panel used.
  Future<void> _showEntryDetail(Map<String, dynamic> entry) async {
    final api = widget.store.api;
    if (api == null) return;
    var detail = entry;
    try {
      final data = await api.get('/memory/entries/${entry['id']}');
      if (data is Map) detail = data.cast<String, dynamic>();
    } catch (_) {
      // Fall back to the list row we already have.
    }
    if (!mounted) return;
    await showDialog<void>(
      context: context,
      builder: (context) {
        final colors = Palette.of(context);
        return AlertDialog(
          title: Text(detail['title']?.toString() ?? '(无标题)'),
          content: SizedBox(
            width: 560,
            child: SingleChildScrollView(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Wrap(spacing: 6, children: [
                    Pill(label: detail['kind']?.toString() ?? 'note', tone: Tone.idle),
                    if (detail['deleted_at'] != null) const Pill(label: '已删除', tone: Tone.error),
                    Pill(label: 'v${detail['version'] ?? 1}', tone: Tone.idle),
                  ]),
                  const SizedBox(height: 10),
                  SelectableText(detail['content']?.toString() ?? '',
                      style: TextStyle(fontSize: 11.5, height: 1.55, color: colors.text)),
                  const SizedBox(height: 12),
                  _kvRow(colors, '空间', '${detail['space_id'] ?? '—'}'),
                  _kvRow(colors, '来源', '${detail['source'] ?? '—'}'),
                  _kvRow(colors, '会话', _sessionName(detail['contributed_session_id']?.toString())),
                  _kvRow(colors, '创建', '${detail['created_at'] ?? '—'}'),
                  _kvRow(colors, '更新', '${detail['updated_at'] ?? '—'}'),
                ],
              ),
            ),
          ),
          actions: [
            TextButton(onPressed: () => Navigator.of(context).pop(), child: const Text('关闭')),
            if (detail['deleted_at'] == null)
              FilledButton(
                onPressed: () {
                  Navigator.of(context).pop();
                  _writeEntry(detail);
                },
                child: const Text('编辑'),
              ),
          ],
        );
      },
    );
  }

  Widget _kvRow(AppColors colors, String label, String value) => Padding(
        padding: const EdgeInsets.only(bottom: 3),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            SizedBox(
              width: 56,
              child: Text(label, style: TextStyle(fontSize: 10, color: colors.text3)),
            ),
            Expanded(
              child: SelectableText(value,
                  style: TextStyle(fontSize: 10, color: colors.text2)),
            ),
          ],
        ),
      );

  Widget _archiveTab(AppColors colors) {
    final deleted = _entries.where((e) => e['deleted_at'] != null).toList();
    if (deleted.isEmpty) {
      return const EmptyState(icon: Icons.inventory_2_outlined, title: '没有已删除条目');
    }
    return ListView.builder(
      padding: const EdgeInsets.all(20),
      itemCount: deleted.length,
      itemBuilder: (context, index) => _entryCard(colors, deleted[index], archived: true),
    );
  }

  Widget _grantsTab(AppColors colors) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(20, 10, 20, 6),
          child: Row(
            children: [
              Expanded(
                child: Text('记忆授权（读/写权限、单次/限时/持续）',
                    style: TextStyle(fontSize: 10.5, color: colors.text3)),
              ),
              OutlinedButton(onPressed: _busy ? null : _pruneGrants,
                  child: const Text('清理过期', style: TextStyle(fontSize: 10))),
              const SizedBox(width: 6),
              FilledButton(onPressed: _busy ? null : _createGrant,
                  child: const Text('新增授权', style: TextStyle(fontSize: 10))),
            ],
          ),
        ),
        Expanded(
          child: _grants.isEmpty
              ? const EmptyState(icon: Icons.key_outlined, title: '暂无授权记录')
              : ListView.builder(
                  padding: const EdgeInsets.fromLTRB(20, 0, 20, 20),
                  itemCount: _grants.length,
                  itemBuilder: (context, index) {
                    final grant = _grants[index];
                    final revoked = grant['revoked_at'] != null;
                    return Padding(
                      padding: const EdgeInsets.only(bottom: 6),
                      child: SurfaceCard(
                        padding: const EdgeInsets.all(11),
                        child: Row(
                          children: [
                            Expanded(
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  Text(
                                    '${_sessionName(grant['session_id']?.toString())} · ${grant['permission']} · ${grant['mode']}',
                                    style: TextStyle(fontSize: 11.5, fontWeight: FontWeight.w600, color: colors.text),
                                  ),
                                  Text('space=${grant['space_id']} session=${grant['session_id']}',
                                      style: TextStyle(fontSize: 9.5, color: colors.text3), maxLines: 1, overflow: TextOverflow.ellipsis),
                                  if (grant['expires_at'] != null)
                                    Text('到期：${grant['expires_at']}', style: TextStyle(fontSize: 9, color: colors.text3)),
                                ],
                              ),
                            ),
                            Pill(label: revoked ? '已撤销' : '有效', tone: revoked ? Tone.idle : Tone.live),
                            if (!revoked)
                              TextButton(
                                onPressed: _busy ? null : () => _revoke(grant['id'] as String),
                                child: const Text('撤销', style: TextStyle(fontSize: 10)),
                              ),
                          ],
                        ),
                      ),
                    );
                  },
                ),
        ),
      ],
    );
  }

  static const _auditActions = <String>[
    'all',
    'read',
    'write',
    'delete',
    'grant',
    'revoke',
    'denied',
    'inherit',
    'migrate',
  ];

  /// Legacy `AuditPanel`: filter by action and by session, server-side so the
  /// panel never hides rows that only exist outside the loaded page.
  List<Map<String, dynamic>> get _visibleAudit {
    return _audit.where((row) {
      if (_auditSessionId != null && row['session_id']?.toString() != _auditSessionId) return false;
      if (_auditAction == 'all') return true;
      return row['action']?.toString() == _auditAction;
    }).toList();
  }

  Future<void> _reloadAudit() async {
    final api = widget.store.api;
    if (api == null) return;
    try {
      final data = await api.get('/memory/audit', query: {
        'limit': 200,
        if (_auditAction != 'all') 'action': _auditAction,
        if (_auditSessionId != null) 'session_id': _auditSessionId,
      });
      if (!mounted) return;
      setState(() => _audit = _items(data));
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    }
  }

  Future<void> _showAuditDetail(Map<String, dynamic> row) async {
    final colors = Palette.of(context);
    await showDialog<void>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text('审计 · ${row['action'] ?? ''}'),
        content: SizedBox(
          width: 480,
          child: SingleChildScrollView(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                _kvRow(colors, '动作', '${row['action'] ?? '—'}'),
                _kvRow(colors, '会话', _sessionName(row['session_id']?.toString())),
                _kvRow(colors, '空间', '${row['space_id'] ?? '—'}'),
                _kvRow(colors, '条目', '${row['entry_id'] ?? '—'}'),
                _kvRow(colors, '原因', '${row['reason'] ?? '—'}'),
                _kvRow(colors, '时间', '${row['created_at'] ?? '—'}'),
                if (row['trace_id'] != null) _kvRow(colors, 'Trace', '${row['trace_id']}'),
              ],
            ),
          ),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.of(context).pop(), child: const Text('关闭')),
        ],
      ),
    );
  }

  Widget _auditTab(AppColors colors) {
    final rows = _visibleAudit;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(20, 10, 20, 4),
          child: Row(
            children: [
              Text('动作', style: TextStyle(fontSize: 10, color: colors.text3)),
              const SizedBox(width: 6),
              DropdownButton<String>(
                value: _auditAction,
                isDense: true,
                style: TextStyle(fontSize: 10.5, color: colors.text2),
                items: _auditActions
                    .map((value) => DropdownMenuItem(
                          value: value,
                          child: Text(value == 'all' ? '全部' : value, style: const TextStyle(fontSize: 10.5)),
                        ))
                    .toList(),
                onChanged: _busy
                    ? null
                    : (value) async {
                        if (value == null) return;
                        setState(() => _auditAction = value);
                        await _reloadAudit();
                      },
              ),
              const SizedBox(width: 14),
              Text('会话', style: TextStyle(fontSize: 10, color: colors.text3)),
              const SizedBox(width: 6),
              Expanded(
                child: DropdownButton<String?>(
                  value: _auditSessionId,
                  isDense: true,
                  isExpanded: true,
                  style: TextStyle(fontSize: 10.5, color: colors.text2),
                  items: [
                    const DropdownMenuItem<String?>(value: null, child: Text('全部', style: TextStyle(fontSize: 10.5))),
                    ...widget.store.sessions.map((session) => DropdownMenuItem<String?>(
                          value: session.id,
                          child: Text(session.name, style: const TextStyle(fontSize: 10.5), overflow: TextOverflow.ellipsis),
                        )),
                  ],
                  onChanged: _busy
                      ? null
                      : (value) async {
                          setState(() => _auditSessionId = value);
                          await _reloadAudit();
                        },
                ),
              ),
              Text('${rows.length} 条', style: TextStyle(fontSize: 9.5, color: colors.text3)),
            ],
          ),
        ),
        Expanded(
          child: rows.isEmpty
              ? const EmptyState(icon: Icons.receipt_long_outlined, title: '暂无审计记录')
              : ListView.builder(
                  padding: const EdgeInsets.fromLTRB(20, 4, 20, 20),
                  itemCount: rows.length,
                  itemBuilder: (context, index) {
                    final row = rows[index];
                    final denied = row['action'] == 'denied';
                    return InkWell(
                      onTap: () => _showAuditDetail(row),
                      child: Padding(
                        padding: const EdgeInsets.symmetric(vertical: 3),
                        child: Row(
                          children: [
                            Pill(label: row['action']?.toString() ?? '', tone: denied ? Tone.error : Tone.idle),
                            const SizedBox(width: 8),
                            Expanded(
                              child: Text(
                                '${row['reason'] ?? ''}·${_sessionName(row['session_id']?.toString())}',
                                maxLines: 1,
                                overflow: TextOverflow.ellipsis,
                                style: TextStyle(fontSize: 10.5, color: colors.text2),
                              ),
                            ),
                            if (row['space_id'] != null)
                              Text('${row['space_id']}', style: TextStyle(fontSize: 9, color: colors.text3)),
                            const SizedBox(width: 8),
                            Text(relativeTime(row['created_at']?.toString()),
                                style: TextStyle(fontSize: 9, color: colors.text3)),
                          ],
                        ),
                      ),
                    );
                  },
                ),
        ),
      ],
    );
  }

  Widget _filesTab(AppColors colors) {
    final total = _files.length;
    final chars = _files.fold<int>(0, (sum, row) => sum + (row['content']?.toString().length ?? 0));
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(20, 12, 20, 4),
          child: Row(
            children: [
              Expanded(
                child: Text(
                  '$total 个 MEMORY.md 文件 · 合计 $chars 字 · 仅列出已落盘的文件',
                  style: TextStyle(fontSize: 10.5, color: colors.text3),
                ),
              ),
              TextButton(
                onPressed: _busy ? null : _reloadFiles,
                child: const Text('重新读取', style: TextStyle(fontSize: 10)),
              ),
            ],
          ),
        ),
        Expanded(
          child: _files.isEmpty
              ? const EmptyState(
                  icon: Icons.description_outlined,
                  title: '还没有写入任何记忆文件',
                  detail: '记忆内容在第一次写入时落盘；空列表说明既没有手动写入，也没有自动归档',
                )
              : ListView.builder(
                  padding: const EdgeInsets.fromLTRB(20, 4, 20, 20),
                  itemCount: _files.length,
                  itemBuilder: (context, index) {
                    final row = _files[index];
                    final scope = row['scope']?.toString() ?? '';
                    final content = row['content']?.toString() ?? '';
                    return Padding(
                      padding: const EdgeInsets.only(bottom: 6),
                      child: SurfaceCard(
                        padding: const EdgeInsets.fromLTRB(11, 8, 8, 8),
                        child: Row(
                          children: [
                            Expanded(
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  Text(
                                    '${row['name'] ?? 'MEMORY.md'}',
                                    maxLines: 1,
                                    overflow: TextOverflow.ellipsis,
                                    style: TextStyle(fontSize: 11.5, fontWeight: FontWeight.w600, color: colors.text),
                                  ),
                                  const SizedBox(height: 2),
                                  Text(
                                    '$scope · ${content.length} 字 · ${content.isEmpty ? '空文件' : content.split('\n').first}',
                                    maxLines: 1,
                                    overflow: TextOverflow.ellipsis,
                                    style: TextStyle(fontSize: 9.5, color: colors.text3),
                                  ),
                                ],
                              ),
                            ),
                            TextButton(
                              onPressed: () => _openFile(scope),
                              child: const Text('打开', style: TextStyle(fontSize: 10)),
                            ),
                          ],
                        ),
                      ),
                    );
                  },
                ),
        ),
      ],
    );
  }

  Future<void> _reloadFiles() async {
    final api = widget.store.api;
    if (api == null) return;
    try {
      final files = _items(await api.get('/memory/files'));
      if (!mounted) return;
      setState(() => _files = files);
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    }
  }

  Future<void> _openFile(String scope) async {
    await showDialog<void>(
      context: context,
      builder: (context) => MemoryFileDialog(store: widget.store, initialScope: scope),
    );
    await _reloadFiles();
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
              if (_settings.isEmpty)
                Text('读取中…', style: TextStyle(fontSize: 10.5, color: colors.text3))
              else
                for (final entry in _settings.entries)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 4),
                    child: Row(
                      children: [
                        Expanded(
                          child: Text('${entry.key}：${entry.value}',
                              style: TextStyle(fontSize: 11, color: colors.text2)),
                        ),
                        if (entry.value is bool)
                          Switch(
                            value: entry.value == true,
                            onChanged: (value) => _updateMemorySetting(entry.key, value),
                          )
                        else
                          TextButton(
                            onPressed: () async {
                              final controller = TextEditingController(text: '${entry.value}');
                              final value = await showDialog<String>(
                                context: context,
                                builder: (context) => AlertDialog(
                                  title: Text('修改 ${entry.key}', style: const TextStyle(fontSize: 13)),
                                  content: TextField(controller: controller, style: const TextStyle(fontSize: 11)),
                                  actions: [
                                    TextButton(onPressed: () => Navigator.of(context).pop(), child: const Text('取消')),
                                    FilledButton(
                                      onPressed: () => Navigator.of(context).pop(controller.text.trim()),
                                      child: const Text('保存'),
                                    ),
                                  ],
                                ),
                              );
                              controller.dispose();
                              if (value != null && value.isNotEmpty) {
                                _updateMemorySetting(entry.key, _coerce(value));
                              }
                            },
                            child: const Text('修改', style: TextStyle(fontSize: 10)),
                          ),
                      ],
                    ),
                  ),
            ],
          ),
        ),
      ],
    );
  }

  dynamic _coerce(String value) {
    if (value == 'true') return true;
    if (value == 'false') return false;
    final intValue = int.tryParse(value);
    if (intValue != null) return intValue;
    final doubleValue = double.tryParse(value);
    if (doubleValue != null) return doubleValue;
    return value;
  }
}

class _SpaceDialog extends StatefulWidget {
  const _SpaceDialog();

  @override
  State<_SpaceDialog> createState() => _SpaceDialogState();
}

class _SpaceDialogState extends State<_SpaceDialog> {
  String _kind = 'project';
  final _name = TextEditingController();
  final _owner = TextEditingController();

  @override
  void dispose() {
    _name.dispose();
    _owner.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: const Text('新建记忆空间', style: TextStyle(fontSize: 14)),
      content: SizedBox(
        width: 380,
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            DropdownButtonFormField<String>(
              initialValue: _kind,
              decoration: const InputDecoration(labelText: '类型', isDense: true),
              items: const [
                DropdownMenuItem(value: 'project', child: Text('项目 project', style: TextStyle(fontSize: 11))),
                DropdownMenuItem(value: 'session', child: Text('会话 session', style: TextStyle(fontSize: 11))),
                DropdownMenuItem(value: 'workgroup', child: Text('工作组 workgroup', style: TextStyle(fontSize: 11))),
              ],
              onChanged: (value) => setState(() => _kind = value ?? 'project'),
            ),
            const SizedBox(height: 10),
            TextField(
              controller: _name,
              decoration: const InputDecoration(labelText: '名称', isDense: true, border: OutlineInputBorder()),
              style: const TextStyle(fontSize: 11),
            ),
            const SizedBox(height: 10),
            TextField(
              controller: _owner,
              decoration: InputDecoration(
                labelText: _kind == 'workgroup' ? '工作组 ID' : '归属 ID（可选）',
                isDense: true,
                border: const OutlineInputBorder(),
              ),
              style: const TextStyle(fontSize: 11),
            ),
          ],
        ),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.of(context).pop(), child: const Text('取消')),
        FilledButton(
          onPressed: () {
            final name = _name.text.trim();
            if (name.isEmpty) return;
            Navigator.of(context).pop(<String, dynamic>{
              'kind': _kind,
              'name': name,
              if (_owner.text.trim().isNotEmpty)
                _kind == 'workgroup' ? 'workgroup_id' : 'owner_id': _owner.text.trim(),
            });
          },
          child: const Text('创建'),
        ),
      ],
    );
  }
}

class _EntryDialog extends StatefulWidget {
  const _EntryDialog({this.entry});

  final Map<String, dynamic>? entry;

  @override
  State<_EntryDialog> createState() => _EntryDialogState();
}

class _EntryDialogState extends State<_EntryDialog> {
  late final _title = TextEditingController(text: widget.entry?['title']?.toString() ?? '');
  late final _content = TextEditingController(text: widget.entry?['content']?.toString() ?? '');
  late String _kind = widget.entry?['kind']?.toString() ?? 'note';

  @override
  void dispose() {
    _title.dispose();
    _content.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: Text(widget.entry == null ? '新建记忆条目' : '编辑记忆条目', style: const TextStyle(fontSize: 14)),
      content: SizedBox(
        width: 480,
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            TextField(
              controller: _title,
              decoration: const InputDecoration(labelText: '标题', isDense: true, border: OutlineInputBorder()),
              style: const TextStyle(fontSize: 11),
            ),
            const SizedBox(height: 10),
            DropdownButtonFormField<String>(
              initialValue: _kind,
              decoration: const InputDecoration(labelText: '类型', isDense: true),
              items: const [
                DropdownMenuItem(value: 'note', child: Text('note', style: TextStyle(fontSize: 11))),
                DropdownMenuItem(value: 'fact', child: Text('fact', style: TextStyle(fontSize: 11))),
                DropdownMenuItem(value: 'preference', child: Text('preference', style: TextStyle(fontSize: 11))),
                DropdownMenuItem(value: 'decision', child: Text('decision', style: TextStyle(fontSize: 11))),
              ],
              onChanged: (value) => setState(() => _kind = value ?? 'note'),
            ),
            const SizedBox(height: 10),
            TextField(
              controller: _content,
              minLines: 5,
              maxLines: 10,
              decoration: const InputDecoration(labelText: '内容', isDense: true, border: OutlineInputBorder()),
              style: const TextStyle(fontSize: 11),
            ),
          ],
        ),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.of(context).pop(), child: const Text('取消')),
        FilledButton(
          onPressed: () {
            final content = _content.text.trim();
            if (content.isEmpty) return;
            Navigator.of(context).pop(<String, dynamic>{
              'title': _title.text.trim(),
              'content': content,
              'kind': _kind,
            });
          },
          child: const Text('保存'),
        ),
      ],
    );
  }
}

class _GrantDialog extends StatefulWidget {
  const _GrantDialog({required this.sessions, required this.spaces});

  final List<SessionModel> sessions;
  final List<Map<String, dynamic>> spaces;

  @override
  State<_GrantDialog> createState() => _GrantDialogState();
}

class _GrantDialogState extends State<_GrantDialog> {
  String _sessionId = '';
  String _spaceId = '';
  String _permission = 'read';
  String _mode = 'persistent';
  int _ttl = 3600;

  @override
  void initState() {
    super.initState();
    if (widget.sessions.isNotEmpty) _sessionId = widget.sessions.first.id;
    if (widget.spaces.isNotEmpty) _spaceId = widget.spaces.first['id']?.toString() ?? '';
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: const Text('新增记忆授权', style: TextStyle(fontSize: 14)),
      content: SizedBox(
        width: 420,
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            DropdownButtonFormField<String>(
              initialValue: _sessionId.isEmpty ? null : _sessionId,
              decoration: const InputDecoration(labelText: '会话', isDense: true),
              items: [
                for (final session in widget.sessions)
                  DropdownMenuItem(value: session.id,
                      child: Text(session.name, style: const TextStyle(fontSize: 11), overflow: TextOverflow.ellipsis)),
              ],
              onChanged: (value) => setState(() => _sessionId = value ?? ''),
            ),
            const SizedBox(height: 10),
            DropdownButtonFormField<String>(
              initialValue: _spaceId.isEmpty ? null : _spaceId,
              decoration: const InputDecoration(labelText: '记忆空间', isDense: true),
              items: [
                for (final space in widget.spaces)
                  DropdownMenuItem(value: space['id']?.toString() ?? '',
                      child: Text('${space['name'] ?? space['id']}', style: const TextStyle(fontSize: 11), overflow: TextOverflow.ellipsis)),
              ],
              onChanged: (value) => setState(() => _spaceId = value ?? ''),
            ),
            const SizedBox(height: 10),
            Row(
              children: [
                Expanded(
                  child: DropdownButtonFormField<String>(
                    initialValue: _permission,
                    decoration: const InputDecoration(labelText: '权限', isDense: true),
                    items: const [
                      DropdownMenuItem(value: 'read', child: Text('只读', style: TextStyle(fontSize: 11))),
                      DropdownMenuItem(value: 'write', child: Text('读写', style: TextStyle(fontSize: 11))),
                    ],
                    onChanged: (value) => setState(() => _permission = value ?? 'read'),
                  ),
                ),
                const SizedBox(width: 10),
                Expanded(
                  child: DropdownButtonFormField<String>(
                    initialValue: _mode,
                    decoration: const InputDecoration(labelText: '有效期', isDense: true),
                    items: const [
                      DropdownMenuItem(value: 'once', child: Text('单次', style: TextStyle(fontSize: 11))),
                      DropdownMenuItem(value: 'timed', child: Text('限时', style: TextStyle(fontSize: 11))),
                      DropdownMenuItem(value: 'persistent', child: Text('持续', style: TextStyle(fontSize: 11))),
                    ],
                    onChanged: (value) => setState(() => _mode = value ?? 'persistent'),
                  ),
                ),
              ],
            ),
            if (_mode == 'timed') ...[
              const SizedBox(height: 10),
              Row(
                children: [
                  const Text('有效期（秒）', style: TextStyle(fontSize: 11)),
                  const SizedBox(width: 10),
                  DropdownButton<int>(
                    value: _ttl,
                    items: const [
                      DropdownMenuItem(value: 600, child: Text('600', style: TextStyle(fontSize: 11))),
                      DropdownMenuItem(value: 3600, child: Text('3600', style: TextStyle(fontSize: 11))),
                      DropdownMenuItem(value: 86400, child: Text('86400', style: TextStyle(fontSize: 11))),
                    ],
                    onChanged: (value) => setState(() => _ttl = value ?? 3600),
                  ),
                ],
              ),
            ],
          ],
        ),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.of(context).pop(), child: const Text('取消')),
        FilledButton(
          onPressed: _sessionId.isEmpty || _spaceId.isEmpty
              ? null
              : () => Navigator.of(context).pop(<String, dynamic>{
                    'session_id': _sessionId,
                    'space_id': _spaceId,
                    'permission': _permission,
                    'mode': _mode,
                    if (_mode == 'timed') 'ttl_seconds': _ttl,
                  }),
          child: const Text('授权'),
        ),
      ],
    );
  }
}

class _InheritDialog extends StatefulWidget {
  const _InheritDialog({required this.spaces, required this.toSpace});

  final List<Map<String, dynamic>> spaces;
  final String toSpace;

  @override
  State<_InheritDialog> createState() => _InheritDialogState();
}

class _InheritDialogState extends State<_InheritDialog> {
  String _fromSpace = '';
  String _mode = 'inherit';

  @override
  void initState() {
    super.initState();
    final candidates = widget.spaces.where((s) => s['id'] != widget.toSpace).toList();
    if (candidates.isNotEmpty) _fromSpace = candidates.first['id']?.toString() ?? '';
  }

  @override
  Widget build(BuildContext context) {
    final candidates = widget.spaces.where((s) => s['id'] != widget.toSpace).toList();
    return AlertDialog(
      title: const Text('继承记忆条目', style: TextStyle(fontSize: 14)),
      content: SizedBox(
        width: 420,
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            DropdownButtonFormField<String>(
              initialValue: _fromSpace.isEmpty ? null : _fromSpace,
              decoration: const InputDecoration(labelText: '来源空间', isDense: true),
              items: [
                for (final space in candidates)
                  DropdownMenuItem(value: space['id']?.toString() ?? '',
                      child: Text('${space['name'] ?? space['id']}', style: const TextStyle(fontSize: 11), overflow: TextOverflow.ellipsis)),
              ],
              onChanged: (value) => setState(() => _fromSpace = value ?? ''),
            ),
            const SizedBox(height: 10),
            DropdownButtonFormField<String>(
              initialValue: _mode,
              decoration: const InputDecoration(labelText: '模式', isDense: true),
              items: const [
                DropdownMenuItem(value: 'inherit', child: Text('继承（复制，保留源条目）', style: TextStyle(fontSize: 11))),
                DropdownMenuItem(value: 'transfer', child: Text('转移（源条目软删除）', style: TextStyle(fontSize: 11))),
                DropdownMenuItem(value: 'merge', child: Text('合并（跳过同内容条目）', style: TextStyle(fontSize: 11))),
              ],
              onChanged: (value) => setState(() => _mode = value ?? 'inherit'),
            ),
            const SizedBox(height: 8),
            const Text('条目将复制到当前空间，审计记录会写入来源与目标空间。', style: TextStyle(fontSize: 10.5)),
          ],
        ),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.of(context).pop(), child: const Text('取消')),
        FilledButton(
          onPressed: _fromSpace.isEmpty
              ? null
              : () => Navigator.of(context).pop(<String, dynamic>{
                    'from_space': _fromSpace,
                    'to_space': widget.toSpace,
                    'mode': _mode,
                  }),
          child: const Text('执行'),
        ),
      ],
    );
  }
}

class _MembersDialog extends StatefulWidget {
  const _MembersDialog({required this.spaceId, required this.sessions, required this.store});

  final String spaceId;
  final List<SessionModel> sessions;
  final AppStore store;

  @override
  State<_MembersDialog> createState() => _MembersDialogState();
}

class _MembersDialogState extends State<_MembersDialog> {
  List<Map<String, dynamic>> _members = const [];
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
      final data = await api.get('/memory/spaces/${widget.spaceId}/members');
      if (!mounted) return;
      setState(() {
        _members = ((data is Map ? data['items'] : null) as List? ?? const [])
            .whereType<Map>()
            .map((e) => e.cast<String, dynamic>())
            .toList();
      });
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    }
  }

  Future<void> _add() async {
    final api = widget.store.api;
    if (api == null) return;
    final existing = _members.map((m) => m['session_id']?.toString()).toSet();
    final candidates = widget.sessions.where((s) => !existing.contains(s.id)).toList();
    if (candidates.isEmpty) {
      setState(() => _error = '没有可添加的会话');
      return;
    }
    final controller = TextEditingController();
    final result = await showDialog<Map<String, dynamic>>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('添加成员', style: TextStyle(fontSize: 14)),
        content: SizedBox(
          width: 380,
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              DropdownButtonFormField<String>(
                initialValue: candidates.first.id,
                decoration: const InputDecoration(labelText: '会话', isDense: true),
                items: [
                  for (final session in candidates)
                    DropdownMenuItem(value: session.id,
                        child: Text(session.name, style: const TextStyle(fontSize: 11), overflow: TextOverflow.ellipsis)),
                ],
                onChanged: (value) => controller.text = value ?? candidates.first.id,
              ),
              const SizedBox(height: 8),
              TextField(
                controller: controller..text = candidates.first.id,
                decoration: const InputDecoration(labelText: '会话 ID', isDense: true, border: OutlineInputBorder()),
                style: const TextStyle(fontSize: 11),
              ),
            ],
          ),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.of(context).pop(), child: const Text('取消')),
          FilledButton(
            onPressed: () {
              final id = controller.text.trim();
              if (id.isEmpty) return;
              Navigator.of(context).pop(<String, dynamic>{'session_id': id, 'role': 'member'});
            },
            child: const Text('添加'),
          ),
        ],
      ),
    );
    controller.dispose();
    if (result == null) return;
    try {
      await api.post('/memory/spaces/${widget.spaceId}/members', body: result);
      await _load();
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    }
  }

  Future<void> _remove(String sessionId) async {
    final api = widget.store.api;
    if (api == null) return;
    try {
      await api.delete('/memory/spaces/${widget.spaceId}/members/$sessionId');
      await _load();
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    }
  }

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    return AlertDialog(
      title: const Text('工作组成员', style: TextStyle(fontSize: 14)),
      content: SizedBox(
        width: 520,
        height: 360,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Row(
              children: [
                Expanded(
                  child: Text('成员离开会撤销其在该空间的授权，历史条目保留。',
                      style: TextStyle(fontSize: 10.5, color: colors.text3)),
                ),
                FilledButton(onPressed: _add, child: const Text('添加成员', style: TextStyle(fontSize: 10))),
              ],
            ),
            if (_error != null)
              Padding(
                padding: const EdgeInsets.only(top: 6),
                child: Text(_error!, style: TextStyle(fontSize: 10.5, color: colors.danger)),
              ),
            const SizedBox(height: 6),
            Expanded(
              child: _members.isEmpty
                  ? Text('暂无成员', style: TextStyle(fontSize: 11, color: colors.text3))
                  : ListView.builder(
                      itemCount: _members.length,
                      itemBuilder: (context, index) {
                        final member = _members[index];
                        final id = member['session_id']?.toString() ?? '';
                        final left = member['left_at'] != null;
                        return ListTile(
                          dense: true,
                          contentPadding: EdgeInsets.zero,
                          title: Text(id, style: TextStyle(fontSize: 11, color: colors.text)),
                          subtitle: Text('${member['role'] ?? 'member'} · ${left ? '已离开' : '在组'}',
                              style: TextStyle(fontSize: 9.5, color: colors.text3)),
                          trailing: left
                              ? null
                              : TextButton(onPressed: () => _remove(id), child: const Text('移除', style: TextStyle(fontSize: 10))),
                        );
                      },
                    ),
            ),
          ],
        ),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.of(context).pop(), child: const Text('关闭')),
      ],
    );
  }
}