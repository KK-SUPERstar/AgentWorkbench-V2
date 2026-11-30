import 'dart:async';

import 'package:flutter/material.dart';

import '../../core/app_store.dart';
import '../../core/models.dart';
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
    });
    widget.store.loadContext(sessionId);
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
    setState(() => _busy = true);
    try {
      switch (action) {
        case 'pause':
          await api.post('/collaborations/$id/pause');
        case 'resume':
          await api.post('/collaborations/$id/resume');
        case 'stop':
          await api.post('/collaborations/$id/stop',
              query: {'reason': '用户从拓扑页结束协作'});
      }
      await _load();
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _connect(String fromId, String toId) async {
    final api = widget.store.api;
    if (api == null) return;
    final request = await showDialog<_ConnectRequest>(
      context: context,
      builder: (context) => _ConnectDialog(
        fromName: _sessionName(fromId),
        toName: _sessionName(toId),
      ),
    );
    if (request == null) return;
    setState(() => _busy = true);
    try {
      await api.post('/collaborations', body: {
        'member_session_ids': [fromId, toId],
        'initiator_session_id': fromId,
        'partner_session_id': toId,
        'mode': request.mode,
        'direction': request.direction,
        'objective': request.objective,
        'max_deliveries': request.maxDeliveries,
        'edges': request.direction == 'two_way'
            ? [
                {'from': fromId, 'to': toId},
                {'from': toId, 'to': fromId},
              ]
            : [
                {'from': fromId, 'to': toId},
              ],
      });
      await _load();
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('协作已启动，可在详情面板暂停或结束')),
        );
      }
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    } finally {
      if (mounted) setState(() => _busy = false);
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
    final related = _collaborations
        .where((c) =>
            c['initiator_session_id'] == session.id ||
            c['partner_session_id'] == session.id)
        .length;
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
          _kv(colors, '相关协作', '$related'),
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

class _ConnectRequest {
  _ConnectRequest(this.mode, this.direction, this.objective, this.maxDeliveries);

  final String mode;
  final String direction;
  final String objective;
  final int maxDeliveries;
}

class _ConnectDialog extends StatefulWidget {
  const _ConnectDialog({required this.fromName, required this.toName});

  final String fromName;
  final String toName;

  @override
  State<_ConnectDialog> createState() => _ConnectDialogState();
}

class _ConnectDialogState extends State<_ConnectDialog> {
  String _mode = 'relay';
  String _direction = 'one_way';
  final _objective = TextEditingController();
  int _maxDeliveries = 20;

  @override
  void dispose() {
    _objective.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: const Text('建立协作', style: TextStyle(fontSize: 14)),
      content: SizedBox(
        width: 420,
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text('${widget.fromName} → ${widget.toName}',
                style: const TextStyle(fontSize: 12, fontWeight: FontWeight.w600)),
            const SizedBox(height: 6),
            const Text('确认后会真实启动协作，发起会话将收到初始任务并开始执行。',
                style: TextStyle(fontSize: 10.5)),
            const SizedBox(height: 12),
            DropdownButtonFormField<String>(
              initialValue: _mode,
              decoration: const InputDecoration(labelText: '模式', isDense: true),
              items: const [
                DropdownMenuItem(value: 'relay', child: Text('自动接力 relay', style: TextStyle(fontSize: 11))),
                DropdownMenuItem(value: 'active', child: Text('主动通信 active', style: TextStyle(fontSize: 11))),
              ],
              onChanged: (value) => setState(() => _mode = value ?? 'relay'),
            ),
            const SizedBox(height: 10),
            DropdownButtonFormField<String>(
              initialValue: _direction,
              decoration: const InputDecoration(labelText: '方向', isDense: true),
              items: const [
                DropdownMenuItem(value: 'one_way', child: Text('单向', style: TextStyle(fontSize: 11))),
                DropdownMenuItem(value: 'two_way', child: Text('双向', style: TextStyle(fontSize: 11))),
              ],
              onChanged: (value) => setState(() => _direction = value ?? 'one_way'),
            ),
            const SizedBox(height: 10),
            TextField(
              controller: _objective,
              minLines: 2,
              maxLines: 4,
              decoration: const InputDecoration(labelText: '初始任务', isDense: true, border: OutlineInputBorder()),
              style: const TextStyle(fontSize: 11),
            ),
            const SizedBox(height: 10),
            Row(
              children: [
                const Text('最大投递', style: TextStyle(fontSize: 11)),
                const SizedBox(width: 10),
                SizedBox(
                  width: 90,
                  child: DropdownButtonFormField<int>(
                    initialValue: _maxDeliveries,
                    decoration: const InputDecoration(isDense: true),
                    items: const [
                      DropdownMenuItem(value: 10, child: Text('10', style: TextStyle(fontSize: 11))),
                      DropdownMenuItem(value: 20, child: Text('20', style: TextStyle(fontSize: 11))),
                      DropdownMenuItem(value: 50, child: Text('50', style: TextStyle(fontSize: 11))),
                      DropdownMenuItem(value: 100, child: Text('100', style: TextStyle(fontSize: 11))),
                    ],
                    onChanged: (value) => setState(() => _maxDeliveries = value ?? 20),
                  ),
                ),
              ],
            ),
          ],
        ),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.of(context).pop(), child: const Text('取消')),
        FilledButton(
          onPressed: () => Navigator.of(context).pop(
            _ConnectRequest(_mode, _direction, _objective.text.trim(), _maxDeliveries),
          ),
          child: const Text('启动协作'),
        ),
      ],
    );
  }
}