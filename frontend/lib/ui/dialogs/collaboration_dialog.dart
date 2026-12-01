import 'package:material_ui/material_ui.dart';

import '../../core/app_store.dart';
import '../../core/models.dart';
import '../theme.dart';

/// Collaboration builder: explicit member set, directed help edges, budget and
/// initial task. Multi-session two-way collaborations require edges, so the
/// builder always seeds them from the chosen direction.
class CollaborationBuilderDialog extends StatefulWidget {
  const CollaborationBuilderDialog({super.key, required this.store, this.presetFrom, this.presetTo});

  final AppStore store;
  final String? presetFrom;
  final String? presetTo;

  @override
  State<CollaborationBuilderDialog> createState() => _CollaborationBuilderDialogState();
}

class _CollaborationBuilderDialogState extends State<CollaborationBuilderDialog> {
  final Set<String> _members = {};
  final List<List<String>> _edges = [];
  final _objective = TextEditingController();
  final _maxTokens = TextEditingController();
  final _maxModelCalls = TextEditingController();
  final _maxToolCalls = TextEditingController();
  final _maxWall = TextEditingController();
  String _initiator = '';
  String _partner = '';
  String _mode = 'relay';
  String _direction = 'one_way';
  int _maxDeliveries = 20;
  bool _busy = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    final ids = widget.store.sessions.map((s) => s.id).toList();
    final candidates = [
      if (widget.presetFrom != null && ids.contains(widget.presetFrom)) widget.presetFrom!,
      if (widget.presetTo != null && ids.contains(widget.presetTo)) widget.presetTo!,
    ];
    _members.addAll(candidates);
    if (_members.length < 2) {
      _members.addAll(ids.take(2));
    }
    _initiator = _members.isEmpty ? '' : _members.first;
    _partner = _members.length < 2 ? '' : _members.elementAt(1);
    _seedEdges();
  }

  @override
  void dispose() {
    _objective.dispose();
    _maxTokens.dispose();
    _maxModelCalls.dispose();
    _maxToolCalls.dispose();
    _maxWall.dispose();
    super.dispose();
  }

  void _seedEdges() {
    _edges.clear();
    if (_initiator.isEmpty || _partner.isEmpty || _initiator == _partner) return;
    _edges.add([_initiator, _partner]);
    if (_direction == 'two_way') _edges.add([_partner, _initiator]);
  }

  void _refreshEndpoints() {
    final selected = _members.toList();
    if (!selected.contains(_initiator)) _initiator = selected.isEmpty ? '' : selected.first;
    if (!selected.contains(_partner)) {
      _partner = selected.length < 2
          ? ''
          : selected.firstWhere((id) => id != _initiator, orElse: () => selected.last);
    }
    if (_initiator == _partner && selected.length > 1) {
      _partner = selected.firstWhere((id) => id != _initiator, orElse: () => selected.last);
    }
    _seedEdges();
  }

  Future<void> _submit() async {
    final api = widget.store.api;
    if (api == null || _busy) return;
    if (_members.length < 2) {
      setState(() => _error = '协作至少需要两个会话');
      return;
    }
    if (_initiator == _partner) {
      setState(() => _error = '发起会话与配对会话不能相同');
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final budget = <String, dynamic>{};
      void put(String key, TextEditingController controller) {
        final value = double.tryParse(controller.text.trim());
        if (value != null && value > 0) budget[key] = value;
      }

      put('max_tokens', _maxTokens);
      put('max_model_calls', _maxModelCalls);
      put('max_tool_calls', _maxToolCalls);
      put('max_wall_seconds', _maxWall);
      final collab = await api.post('/collaborations', body: {
        'member_session_ids': _members.toList(),
        'initiator_session_id': _initiator,
        'partner_session_id': _partner,
        'mode': _mode,
        'direction': _direction,
        'objective': _objective.text.trim(),
        'max_deliveries': _maxDeliveries,
        'edges': [for (final edge in _edges) {'from': edge[0], 'to': edge[1]}],
        if (budget.isNotEmpty) 'budget': budget,
      });
      if (mounted) Navigator.of(context).pop((collab as Map)['id']?.toString());
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  String _name(String id) {
    for (final session in widget.store.sessions) {
      if (session.id == id) return session.name;
    }
    return id;
  }

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    final sessions = widget.store.sessions;
    return Dialog(
      child: SizedBox(
        width: 780,
        height: 620,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(20, 16, 12, 8),
              child: Row(
                children: [
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text('创建协作图', style: TextStyle(fontSize: 15, fontWeight: FontWeight.w700, color: colors.text)),
                        Text('成员 + 有向边决定完成后把结果投递给谁；启动后会真实执行',
                            style: TextStyle(fontSize: 10, color: colors.text3)),
                      ],
                    ),
                  ),
                  IconButton(onPressed: () => Navigator.of(context).pop(), icon: const Icon(Icons.close, size: 17)),
                ],
              ),
            ),
            if (_error != null)
              Padding(
                padding: const EdgeInsets.symmetric(horizontal: 20),
                child: Text(_error!, style: TextStyle(fontSize: 11, color: colors.danger)),
              ),
            Expanded(
              child: Padding(
                padding: const EdgeInsets.fromLTRB(20, 4, 20, 12),
                child: Row(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    SizedBox(
                      width: 250,
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text('成员', style: TextStyle(fontSize: 10.5, fontWeight: FontWeight.w700, color: colors.text2)),
                          const SizedBox(height: 4),
                          Expanded(
                            child: ListView.builder(
                              itemCount: sessions.length,
                              itemBuilder: (context, index) {
                                final session = sessions[index];
                                return CheckboxListTile(
                                  value: _members.contains(session.id),
                                  dense: true,
                                  contentPadding: EdgeInsets.zero,
                                  title: Text(session.name,
                                      maxLines: 1, overflow: TextOverflow.ellipsis,
                                      style: const TextStyle(fontSize: 10.5)),
                                  subtitle: Text(session.status, style: TextStyle(fontSize: 9, color: colors.text3)),
                                  onChanged: (value) => setState(() {
                                    if (value == true) {
                                      _members.add(session.id);
                                    } else {
                                      _members.remove(session.id);
                                    }
                                    _refreshEndpoints();
                                  }),
                                );
                              },
                            ),
                          ),
                        ],
                      ),
                    ),
                    const SizedBox(width: 12),
                    Expanded(
                      child: SingleChildScrollView(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            DropdownButtonFormField<String>(
                              initialValue: _initiator.isEmpty ? null : _initiator,
                              decoration: const InputDecoration(labelText: '发起会话', isDense: true),
                              items: [
                                for (final id in _members)
                                  DropdownMenuItem(value: id, child: Text(_name(id), style: const TextStyle(fontSize: 11))),
                              ],
                              onChanged: (value) => setState(() {
                                _initiator = value ?? _initiator;
                                _refreshEndpoints();
                              }),
                            ),
                            const SizedBox(height: 8),
                            DropdownButtonFormField<String>(
                              initialValue: _partner.isEmpty ? null : _partner,
                              decoration: const InputDecoration(labelText: '配对会话', isDense: true),
                              items: [
                                for (final id in _members)
                                  DropdownMenuItem(value: id, child: Text(_name(id), style: const TextStyle(fontSize: 11))),
                              ],
                              onChanged: (value) => setState(() {
                                _partner = value ?? _partner;
                                _refreshEndpoints();
                              }),
                            ),
                            const SizedBox(height: 8),
                            Row(children: [
                              Expanded(
                                child: DropdownButtonFormField<String>(
                                  initialValue: _mode,
                                  decoration: const InputDecoration(labelText: '模式', isDense: true),
                                  items: const [
                                    DropdownMenuItem(value: 'relay', child: Text('中继 Relay', style: TextStyle(fontSize: 11))),
                                    DropdownMenuItem(value: 'active', child: Text('主动协作 Active', style: TextStyle(fontSize: 11))),
                                  ],
                                  onChanged: (value) => setState(() => _mode = value ?? 'relay'),
                                ),
                              ),
                              const SizedBox(width: 10),
                              Expanded(
                                child: DropdownButtonFormField<String>(
                                  initialValue: _direction,
                                  decoration: const InputDecoration(labelText: '方向', isDense: true),
                                  items: const [
                                    DropdownMenuItem(value: 'one_way', child: Text('单向', style: TextStyle(fontSize: 11))),
                                    DropdownMenuItem(value: 'two_way', child: Text('双向', style: TextStyle(fontSize: 11))),
                                  ],
                                  onChanged: (value) => setState(() {
                                    _direction = value ?? 'one_way';
                                    _seedEdges();
                                  }),
                                ),
                              ),
                            ]),
                            const SizedBox(height: 8),
                            Row(children: [
                              Expanded(
                                child: DropdownButtonFormField<int>(
                                  initialValue: _maxDeliveries,
                                  decoration: const InputDecoration(labelText: '最大投递', isDense: true),
                                  items: const [
                                    DropdownMenuItem(value: 5, child: Text('5', style: TextStyle(fontSize: 11))),
                                    DropdownMenuItem(value: 10, child: Text('10', style: TextStyle(fontSize: 11))),
                                    DropdownMenuItem(value: 20, child: Text('20', style: TextStyle(fontSize: 11))),
                                    DropdownMenuItem(value: 50, child: Text('50', style: TextStyle(fontSize: 11))),
                                    DropdownMenuItem(value: 100, child: Text('100', style: TextStyle(fontSize: 11))),
                                  ],
                                  onChanged: (value) => setState(() => _maxDeliveries = value ?? 20),
                                ),
                              ),
                              const SizedBox(width: 10),
                              Expanded(child: _field('Token 预算（可选）', _maxTokens)),
                            ]),
                            Row(children: [
                              Expanded(child: _field('模型调用上限', _maxModelCalls)),
                              const SizedBox(width: 10),
                              Expanded(child: _field('工具调用上限', _maxToolCalls)),
                              const SizedBox(width: 10),
                              Expanded(child: _field('时长上限(秒)', _maxWall)),
                            ]),
                            _field('初始任务', _objective, lines: 3),
                            Row(
                              children: [
                                Expanded(
                                  child: Text('通信边（有向图）',
                                      style: TextStyle(fontSize: 10.5, fontWeight: FontWeight.w700, color: colors.text2)),
                                ),
                                TextButton(onPressed: _seedEdges, child: const Text('重置', style: TextStyle(fontSize: 10))),
                                TextButton(
                                  onPressed: _addEdge,
                                  child: const Text('添加边', style: TextStyle(fontSize: 10)),
                                ),
                              ],
                            ),
                            for (var index = 0; index < _edges.length; index += 1)
                              Padding(
                                padding: const EdgeInsets.only(bottom: 4),
                                child: Row(
                                  children: [
                                    Icon(Icons.arrow_forward, size: 13, color: colors.text3),
                                    const SizedBox(width: 6),
                                    Expanded(
                                      child: Text('${_name(_edges[index][0])} → ${_name(_edges[index][1])}',
                                          style: TextStyle(fontSize: 10.5, color: colors.text2)),
                                    ),
                                    TextButton(
                                      onPressed: () => setState(() => _edges.removeAt(index)),
                                      child: const Text('删除', style: TextStyle(fontSize: 10)),
                                    ),
                                  ],
                                ),
                              ),
                          ],
                        ),
                      ),
                    ),
                  ],
                ),
              ),
            ),
            Padding(
              padding: const EdgeInsets.fromLTRB(20, 0, 20, 14),
              child: Row(
                mainAxisAlignment: MainAxisAlignment.end,
                children: [
                  OutlinedButton(onPressed: _busy ? null : () => Navigator.of(context).pop(), child: const Text('取消')),
                  const SizedBox(width: 8),
                  FilledButton(onPressed: _busy ? null : _submit, child: Text(_busy ? '启动中…' : '启动协作')),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }

  Future<void> _addEdge() async {
    if (widget.store.sessions.length < 2) return;
    final result = await showDialog<List<String>>(
      context: context,
      builder: (context) => _EdgeDialog(sessions: widget.store.sessions),
    );
    if (result == null) return;
    if (result[0] == result[1]) {
      setState(() => _error = '边的起点和终点不能相同');
      return;
    }
    setState(() => _edges.add(result));
  }

  Widget _field(String label, TextEditingController controller, {int lines = 1}) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 8),
      child: TextField(
        controller: controller,
        minLines: lines,
        maxLines: lines,
        keyboardType: lines == 1 ? TextInputType.number : TextInputType.multiline,
        decoration: InputDecoration(labelText: label, isDense: true, border: const OutlineInputBorder()),
        style: const TextStyle(fontSize: 11),
      ),
    );
  }
}

class _EdgeDialog extends StatefulWidget {
  const _EdgeDialog({required this.sessions});

  final List<SessionModel> sessions;

  @override
  State<_EdgeDialog> createState() => _EdgeDialogState();
}

class _EdgeDialogState extends State<_EdgeDialog> {
  late String _from = widget.sessions.first.id;
  late String _to = widget.sessions.length > 1 ? widget.sessions[1].id : widget.sessions.first.id;

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: const Text('添加边', style: TextStyle(fontSize: 14)),
      content: SizedBox(
        width: 380,
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            DropdownButtonFormField<String>(
              initialValue: _from,
              decoration: const InputDecoration(labelText: '从', isDense: true),
              items: [
                for (final session in widget.sessions)
                  DropdownMenuItem(value: session.id, child: Text(session.name, style: const TextStyle(fontSize: 11))),
              ],
              onChanged: (value) => setState(() => _from = value ?? _from),
            ),
            const SizedBox(height: 8),
            DropdownButtonFormField<String>(
              initialValue: _to,
              decoration: const InputDecoration(labelText: '到', isDense: true),
              items: [
                for (final session in widget.sessions)
                  DropdownMenuItem(value: session.id, child: Text(session.name, style: const TextStyle(fontSize: 11))),
              ],
              onChanged: (value) => setState(() => _to = value ?? _to),
            ),
          ],
        ),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.of(context).pop(), child: const Text('取消')),
        FilledButton(onPressed: () => Navigator.of(context).pop([_from, _to]), child: const Text('添加')),
      ],
    );
  }
}