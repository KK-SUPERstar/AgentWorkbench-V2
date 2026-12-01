import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../../core/app_store.dart';
import '../../core/models.dart';
import '../dialogs/collaboration_dialog.dart';
import '../theme.dart';
import '../topology/topology_canvas.dart';
import '../widgets.dart';

/// Interactive collaboration topology: every session is a node, every
/// collaboration edge is a directed connection. Node positions persist in
/// `settings` under `topology.layout`, so the graph survives restarts.
class TopologyPage extends StatefulWidget {
  const TopologyPage({super.key, required this.store});

  final AppStore store;

  @override
  State<TopologyPage> createState() => _TopologyPageState();
}

class _TopologyPageState extends State<TopologyPage> {
  List<Map<String, dynamic>> _collaborations = const [];
  List<Map<String, dynamic>> _edges = const [];
  Map<String, Offset> _positions = {};
  String? _selectedSessionId;
  String? _selectedCollabId;
  String? _error;
  bool _loading = true;
  bool _busy = false;
  bool _layoutReady = false;
  Timer? _saveTimer;
  String _signature = '';
  bool _bootLoaded = false;
  List<Map<String, dynamic>> _memoryRows = const [];
  bool _memoryLoading = false;
  List<Map<String, dynamic>> _sessionCollabs = const [];
  bool _sessionCollabsLoading = false;
  String? _actionNote;

  @override
  void initState() {
    super.initState();
    widget.store.addListener(_onStoreChanged);
    _signature = _currentSignature();
    _load();
  }

  @override
  void dispose() {
    _saveTimer?.cancel();
    widget.store.removeListener(_onStoreChanged);
    super.dispose();
  }

  String _currentSignature() => widget.store.sessions.map((s) => s.id).join(',');

  void _onStoreChanged() {
    if (!mounted) return;
    final signature = _currentSignature();
    if (signature == _signature) return;
    _signature = signature;
    if (!_layoutReady) {
      if (!_bootLoaded && widget.store.api != null) unawaited(_load());
      return;
    }
    _syncPositions();
  }

  void _syncPositions() {
    final ids = widget.store.sessions.map((s) => s.id).toList();
    if (ids.every(_positions.containsKey) && _positions.keys.every(ids.contains)) return;
    setState(() => _positions = TopologyLayout.decode(TopologyLayout.encode(_positions), ids));
  }

  Future<void> _load() async {
    final api = widget.store.api;
    if (api == null) {
      if (mounted) setState(() => _loading = false);
      return;
    }
    _bootLoaded = true;
    if (mounted) setState(() => _loading = true);
    try {
      var collaborations = <Map<String, dynamic>>[];
      try {
        collaborations = await api.collaborations();
      } catch (_) {
        collaborations = [];
      }
      String? layoutRaw;
      try {
        final setting = await api.setting('topology.layout');
        layoutRaw = setting['value']?.toString();
      } catch (_) {
        layoutRaw = null;
      }
      final edges = <Map<String, dynamic>>[];
      for (final collab in collaborations) {
        final id = collab['id']?.toString() ?? '';
        if (id.isEmpty) continue;
        var rows = <Map<String, dynamic>>[];
        try {
          rows = await api.collaborationEdges(id);
        } catch (_) {
          rows = [];
        }
        if (rows.isEmpty) {
          final from = collab['initiator_session_id']?.toString();
          final to = collab['partner_session_id']?.toString();
          if (from != null && to != null && from.isNotEmpty && to.isNotEmpty) {
            rows = [
              {'source': from, 'target': to},
              if (collab['direction'] == 'two_way') {'source': to, 'target': from},
            ];
          }
        }
        for (final row in rows) {
          edges.add({
            ...row,
            'collaboration_id': id,
            'status': collab['status'],
            'direction': collab['direction'],
            'mode': collab['direction'],
          });
        }
      }
      final ids = widget.store.sessions.map((s) => s.id).toList();
      final positions = TopologyLayout.decode(layoutRaw, ids);
      if (!mounted) return;
      setState(() {
        _collaborations = collaborations;
        _edges = edges;
        _positions = positions;
        _layoutReady = true;
        _loading = false;
        _error = null;
        if (_selectedSessionId != null && !ids.contains(_selectedSessionId)) {
          _selectedSessionId = null;
        }
        if (_selectedCollabId != null &&
            !collaborations.any((c) => c['id']?.toString() == _selectedCollabId)) {
          _selectedCollabId = null;
        }
      });
      _signature = _currentSignature();
    } catch (error) {
      if (!mounted) return;
      setState(() {
        _loading = false;
        _error = '$error';
      });
    }
  }

  void _onMove(String sessionId, Offset position) {
    setState(() => _positions[sessionId] = position);
    _scheduleLayoutSave();
  }

  void _scheduleLayoutSave() {
    _saveTimer?.cancel();
    _saveTimer = Timer(const Duration(milliseconds: 700), _persistLayout);
  }

  Future<void> _persistLayout() async {
    final api = widget.store.api;
    if (api == null) return;
    try {
      await api.setSetting('topology.layout', TopologyLayout.encode(_positions));
    } catch (error) {
      if (mounted) setState(() => _error = '布局保存失败：$error');
    }
  }

  void _selectNode(String sessionId) {
    setState(() {
      _selectedSessionId = sessionId;
      _selectedCollabId = null;
      _memoryRows = const [];
      _sessionCollabs = const [];
      _actionNote = null;
    });
    widget.store.loadContext(sessionId);
    unawaited(_loadMemory(sessionId));
    unawaited(_loadSessionCollabs(sessionId));
  }

  /// 「这个会话卷进了哪些协作」。全局协作列表只按 status 过滤，看不出归属，
  /// 这一份是后端按成员关系算的。
  Future<void> _loadSessionCollabs(String sessionId) async {
    final api = widget.store.api;
    if (api == null) return;
    setState(() => _sessionCollabsLoading = true);
    var rows = <Map<String, dynamic>>[];
    try {
      rows = await api.sessionCollaborations(sessionId);
    } catch (_) {
      rows = const [];
    }
    if (!mounted) return;
    setState(() {
      _sessionCollabs = rows;
      _sessionCollabsLoading = false;
    });
  }

  /// Legacy `_render_memory_panel`: the session space, every workgroup the
  /// session belongs to, and the project space, each with an entry count and a
  /// jump into the memory centre.
  Future<void> _loadMemory(String sessionId) async {
    final api = widget.store.api;
    if (api == null) return;
    setState(() => _memoryLoading = true);
    final rows = <Map<String, dynamic>>[];
    try {
      final space = await api.post('/memory/spaces', body: {'kind': 'session', 'owner_id': sessionId});
      if (space is Map) {
        final id = space['id']?.toString() ?? '';
        final entries = await api.memoryEntries(id, includeDeleted: false, limit: 200);
        rows.add({'title': '会话记忆', 'space_id': id, 'count': entries.length});
      }
    } catch (_) {
      // Session space is created lazily; a failure here must not break the panel.
    }
    try {
      final spaces = await api.memorySpaces(kind: 'workgroup');
      for (final space in spaces) {
        final status = space['status']?.toString();
        if (status != null && status != 'active') continue;
        final id = space['id']?.toString();
        if (id == null || id.isEmpty) continue;
        final members = await api.get('/memory/spaces/$id/members');
        final list = (members is Map ? members['items'] : null) as List? ?? const [];
        final isMember = list.whereType<Map>().any(
              (m) => m['session_id']?.toString() == sessionId && m['removed_at'] == null,
            );
        if (!isMember) continue;
        final entries = await api.memoryEntries(id, includeDeleted: false, limit: 200);
        rows.add({
          'title': space['name']?.toString() ?? '工作组记忆',
          'space_id': id,
          'count': entries.length,
        });
      }
    } catch (_) {
      // Workgroup listing is optional metadata for the panel.
    }
    try {
      final space = await api.post('/memory/spaces', body: {'kind': 'project'});
      if (space is Map) {
        final id = space['id']?.toString() ?? '';
        final entries = await api.memoryEntries(id, includeDeleted: false, limit: 200);
        rows.add({'title': '项目记忆', 'space_id': id, 'count': entries.length});
      }
    } catch (_) {
      // Project space is always available, but degrade quietly if not.
    }
    if (!mounted) return;
    setState(() {
      _memoryRows = rows;
      _memoryLoading = false;
    });
  }

  void _openWorkbench(String sessionId) {
    widget.store.setPage(0);
    widget.store.selectSession(sessionId);
  }

  Future<void> _stopSession(String sessionId) async {
    final api = widget.store.api;
    if (api == null || _busy) return;
    setState(() => _busy = true);
    try {
      await api.post('/sessions/$sessionId/stop');
      await widget.store.refreshSessions();
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _collabAction(String action) async {
    final api = widget.store.api;
    final id = _selectedCollabId;
    if (api == null || id == null || _busy) return;
    if (action == 'stop') {
      final confirmed = await _confirm('结束协作', '结束后该协作不会再投递消息，确定继续？');
      if (!confirmed) return;
    }
    if (action == 'finish') {
      final confirmed = await _confirm(
        '完结协作',
        '完结会把协作标记为 ended、关联任务标记 completed，并取消所有未投递的投递。'
        '只想暂停消息流用「暂停」，想立刻切断用「结束协作」。',
      );
      if (!confirmed) return;
    }
    setState(() {
      _busy = true;
      _actionNote = null;
    });
    try {
      switch (action) {
        case 'pause':
          await api.post('/collaborations/$id/pause');
        case 'resume':
          await api.post('/collaborations/$id/resume');
        case 'stop':
          await api.post('/collaborations/$id/stop',
              query: {'reason': '用户从拓扑页结束协作'});
        case 'finish':
          final result = await api.finishCollaboration(id, reason: '用户从拓扑页完结协作');
          final status = result['status']?.toString() ?? '';
          final note = result['note']?.toString() ?? '';
          final failure = result['error']?.toString() ?? '';
          _actionNote = status == 'ok'
              ? (note.isNotEmpty ? note : '协作已完结，关联任务已标记完成')
              : (failure.isNotEmpty ? '完结失败：$failure' : '完结失败：$status');
      }
      await _load();
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _connect(String fromId, String toId) async {
    final id = await showDialog<String>(
      context: context,
      builder: (context) => CollaborationBuilderDialog(
        store: widget.store,
        presetFrom: fromId,
        presetTo: toId,
      ),
    );
    if (id == null) return;
    await _load();
    if (mounted) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('协作已启动，可在详情面板暂停或结束')),
      );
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

  String _sessionName(String id) {
    for (final session in widget.store.sessions) {
      if (session.id == id) return session.name;
    }
    return id;
  }

  SessionModel? _sessionById(String? id) {
    if (id == null) return null;
    for (final session in widget.store.sessions) {
      if (session.id == id) return session;
    }
    return null;
  }

  Map<String, dynamic>? get _selectedCollab {
    for (final collab in _collaborations) {
      if (collab['id']?.toString() == _selectedCollabId) return collab;
    }
    return null;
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
            subtitle: '${sessions.length} 个节点 · ${_collaborations.length} 条协作 · ${_edges.length} 条有向边',
            trailing: Row(
              children: [
                if (_loading)
                  const SizedBox(
                    width: 14,
                    height: 14,
                    child: CircularProgressIndicator(strokeWidth: 1.6),
                  ),
                IconButton(onPressed: _loading ? null : _load, icon: const Icon(Icons.refresh, size: 17)),
              ],
            ),
          ),
        ),
        if (_error != null) ...[
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 20),
            child: Row(
              children: [
                Expanded(child: Text(_error!, style: TextStyle(color: colors.danger, fontSize: 11))),
                TextButton(onPressed: () => setState(() => _error = null), child: const Text('关闭', style: TextStyle(fontSize: 10))),
              ],
            ),
          ),
        ],
        Expanded(
          child: sessions.isEmpty
              ? const EmptyState(icon: Icons.account_tree_outlined, title: '暂无会话节点', detail: '创建会话后，拓扑会以有向图展示协作关系')
              : Row(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Expanded(
                      child: Padding(
                        padding: const EdgeInsets.fromLTRB(9, 0, 9, 9),
                        child: TopologyCanvas(
                          store: widget.store,
                          sessions: sessions,
                          edges: _canvasEdges,
                          positions: _positions,
                          onMove: _onMove,
                          onSelectNode: _selectNode,
                          onConnect: _connect,
                          selectedSessionId: _selectedSessionId,
                        ),
                      ),
                    ),
                    SizedBox(width: 300, child: Padding(
                      padding: const EdgeInsets.fromLTRB(0, 0, 16, 16),
                      child: SingleChildScrollView(child: _sidePanel(colors)),
                    )),
                  ],
                ),
        ),
      ],
    );
  }

  List<Map<String, dynamic>> get _canvasEdges {
    final selected = _selectedCollabId;
    return _edges
        .map((edge) => {
              ...edge,
              'selected': selected != null && edge['collaboration_id'] == selected,
            })
        .toList();
  }

  Widget _sidePanel(AppColors colors) {
    final collab = _selectedCollab;
    if (collab != null) return _collabPanel(colors, collab);
    final session = _sessionById(_selectedSessionId);
    if (session != null) return _nodePanel(colors, session);
    return _collabList(colors);
  }

  Widget _nodePanel(AppColors colors, SessionModel session) {
    final incoming = _edges.where((e) => e['target'] == session.id).length;
    final outgoing = _edges.where((e) => e['source'] == session.id).length;
    return SurfaceCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Dot(tone: statusTone(session.status), size: 8),
              const SizedBox(width: 7),
              Expanded(
                child: Text(session.name, maxLines: 2, overflow: TextOverflow.ellipsis,
                    style: TextStyle(fontSize: 13, fontWeight: FontWeight.w700, color: colors.text)),
              ),
            ],
          ),
          const SizedBox(height: 8),
          Wrap(spacing: 6, runSpacing: 6, children: [
            Pill(label: routeLabel(session.adapterType), tone: Tone.brand),
            Pill(label: session.status, tone: statusTone(session.status)),
            if (session.memoryEnabled) const Pill(label: '记忆', tone: Tone.live),
          ]),
          const SizedBox(height: 10),
          _kv(colors, '模型', session.modelDisplayName.isEmpty ? '—' : session.modelDisplayName),
          _kv(colors, '工作目录', session.workspacePath ?? '—'),
          _kv(colors, '会话 ID', session.id),
          _kv(colors, '更新', relativeTime(session.updatedAt)),
          _kv(colors, '入边 / 出边', '$incoming / $outgoing'),
          _kv(
            colors,
            '相关协作',
            _sessionCollabsLoading ? '加载中…' : '${_sessionCollabs.length}',
          ),
          if (!_sessionCollabsLoading)
            for (final collab in _sessionCollabs.take(4))
              Padding(
                padding: const EdgeInsets.only(left: 2, top: 2),
                child: Text(
                  '${collab['status'] ?? 'unknown'} · ${_sessionName(collab['initiator_session_id']?.toString() ?? '')}'
                  ' → ${_sessionName(collab['partner_session_id']?.toString() ?? '')}',
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(fontSize: 9.5, color: colors.text3),
                ),
              ),
          const SizedBox(height: 10),
          Text('记忆', style: TextStyle(fontSize: 10.5, fontWeight: FontWeight.w700, color: colors.text2)),
          const SizedBox(height: 4),
          if (_memoryLoading)
            Text('加载中…', style: TextStyle(fontSize: 10, color: colors.text3))
          else if (_memoryRows.isEmpty)
            Text('暂无记忆空间', style: TextStyle(fontSize: 10, color: colors.text3))
          else
            for (final row in _memoryRows)
              InkWell(
                onTap: () {
                  final spaceId = row['space_id']?.toString() ?? '';
                  if (spaceId.isNotEmpty) widget.store.focusMemorySpace(spaceId);
                },
                child: Padding(
                  padding: const EdgeInsets.symmetric(vertical: 3),
                  child: Row(
                    children: [
                      Expanded(
                        child: Text(row['title']?.toString() ?? '',
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: TextStyle(fontSize: 10.5, color: colors.text)),
                      ),
                      Text('条目 ${row['count'] ?? 0}', style: TextStyle(fontSize: 9.5, color: colors.text3)),
                      const SizedBox(width: 2),
                      Icon(Icons.chevron_right, size: 14, color: colors.text3),
                    ],
                  ),
                ),
              ),
          const SizedBox(height: 12),
          Row(
            children: [
              Expanded(
                child: FilledButton(
                  onPressed: () => _openWorkbench(session.id),
                  child: const Text('打开工作台', style: TextStyle(fontSize: 11)),
                ),
              ),
              const SizedBox(width: 8),
              OutlinedButton(
                onPressed: session.isRunning && !_busy ? () => _stopSession(session.id) : null,
                child: const Text('停止', style: TextStyle(fontSize: 11)),
              ),
            ],
          ),
        ],
      ),
    );
  }

  Widget _collabPanel(AppColors colors, Map<String, dynamic> collab) {
    final status = collab['status']?.toString() ?? 'unknown';
    final direction = collab['direction']?.toString() ?? 'one_way';
    final deliveries = '${collab['delivery_count'] ?? 0}/${collab['max_deliveries'] ?? '—'}';
    return SurfaceCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text('协作连接', style: TextStyle(fontSize: 12, fontWeight: FontWeight.w700, color: colors.text)),
          const SizedBox(height: 6),
          Text(
            '${_sessionName(collab['initiator_session_id']?.toString() ?? '')} '
            '${direction == 'two_way' ? '↔' : '→'} '
            '${_sessionName(collab['partner_session_id']?.toString() ?? '')}',
            style: TextStyle(fontSize: 11, color: colors.text2),
          ),
          const SizedBox(height: 8),
          Wrap(spacing: 6, children: [
            Pill(label: status, tone: statusTone(status)),
            Pill(label: collab['mode']?.toString() ?? 'relay', tone: Tone.idle),
            Pill(label: direction == 'two_way' ? '双向' : '单向', tone: Tone.brand),
          ]),
          const SizedBox(height: 10),
          _kv(colors, '投递', deliveries),
          _kv(colors, '任务', collab['task_id']?.toString() ?? '—'),
          _kv(colors, '初始任务', collab['initial_task']?.toString() ?? '—'),
          _kv(colors, '结束原因', collab['ended_reason']?.toString() ?? '—'),
          _kv(colors, '协作 ID', collab['id']?.toString() ?? '—'),
          if (_actionNote != null) ...[
            const SizedBox(height: 8),
            Text(
              _actionNote!,
              style: TextStyle(fontSize: 10.5, color: colors.text2),
            ),
          ],
          const SizedBox(height: 12),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              if (status == 'running')
                OutlinedButton(
                  onPressed: _busy ? null : () => _collabAction('pause'),
                  child: const Text('暂停', style: TextStyle(fontSize: 11)),
                ),
              if (status == 'paused')
                FilledButton(
                  onPressed: _busy ? null : () => _collabAction('resume'),
                  child: const Text('恢复', style: TextStyle(fontSize: 11)),
                ),
              if (status == 'running' || status == 'paused')
                OutlinedButton(
                  onPressed: _busy ? null : () => _collabAction('stop'),
                  child: const Text('结束协作', style: TextStyle(fontSize: 11)),
                ),
              if (status == 'running' || status == 'paused')
                FilledButton(
                  onPressed: _busy ? null : () => _collabAction('finish'),
                  child: const Text('完结协作', style: TextStyle(fontSize: 11)),
                ),
              OutlinedButton(
                onPressed: () => setState(() {
                  _selectedCollabId = null;
                  final initiator = _sessionById(collab['initiator_session_id']?.toString());
                  _selectedSessionId = initiator?.id;
                }),
                child: const Text('查看发起会话', style: TextStyle(fontSize: 11)),
              ),
            ],
          ),
        ],
      ),
    );
  }

  Widget _collabList(AppColors colors) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        SurfaceCard(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text('选择节点或协作', style: TextStyle(fontSize: 12, fontWeight: FontWeight.w700, color: colors.text)),
              const SizedBox(height: 4),
              Text('点击画布节点查看会话；开启“连线模式”后依次点击两个节点即可建立协作。',
                  style: TextStyle(fontSize: 10.5, color: colors.text3)),
            ],
          ),
        ),
        const SizedBox(height: 10),
        Text('协作列表', style: TextStyle(fontSize: 11, fontWeight: FontWeight.w700, color: colors.text2)),
        const SizedBox(height: 6),
        if (_collaborations.isEmpty)
          Text('当前没有进行中的协作', style: TextStyle(fontSize: 11, color: colors.text3))
        else
          for (final collab in _collaborations)
            Padding(
              padding: const EdgeInsets.only(bottom: 6),
              child: GestureDetector(
                onTap: () => setState(() {
                  _selectedCollabId = collab['id']?.toString();
                  _selectedSessionId = null;
                }),
                child: SurfaceCard(
                  padding: const EdgeInsets.all(10),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Row(
                        children: [
                          Icon(Icons.arrow_forward, size: 13, color: colors.text3),
                          const SizedBox(width: 5),
                          Expanded(
                            child: Text(
                              '${_sessionName(collab['initiator_session_id']?.toString() ?? '')} → '
                              '${_sessionName(collab['partner_session_id']?.toString() ?? '')}',
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                              style: TextStyle(fontSize: 11, color: colors.text),
                            ),
                          ),
                          Pill(label: collab['status']?.toString() ?? '', tone: statusTone(collab['status']?.toString() ?? '')),
                        ],
                      ),
                      const SizedBox(height: 3),
                      Text('${collab['mode']} · ${collab['delivery_count'] ?? 0}/${collab['max_deliveries'] ?? '—'}',
                          style: TextStyle(fontSize: 9.5, color: colors.text3)),
                    ],
                  ),
                ),
              ),
            ),
      ],
    );
  }

  Widget _kv(AppColors colors, String label, String value) => Padding(
        padding: const EdgeInsets.only(bottom: 4),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            SizedBox(width: 66, child: Text(label, style: TextStyle(fontSize: 10, color: colors.text3))),
            Expanded(child: SelectableText(value, style: TextStyle(fontSize: 10.5, color: colors.text2))),
          ],
        ),
      );
}
