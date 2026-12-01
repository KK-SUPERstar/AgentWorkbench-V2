import 'package:material_ui/material_ui.dart';

import '../../core/app_store.dart';
import '../theme.dart';
import '../widgets.dart';

/// Session subscription dialog: observe/wake, event presets, rate limits and
/// the current inbox. Wakes are explicit and always require authorization.
class SubscriptionDialog extends StatefulWidget {
  const SubscriptionDialog({super.key, required this.store, required this.sessionId});

  final AppStore store;
  final String sessionId;

  @override
  State<SubscriptionDialog> createState() => _SubscriptionDialogState();
}

class _SubscriptionDialogState extends State<SubscriptionDialog> {
  List<Map<String, dynamic>> _subscriptions = const [];
  List<Map<String, dynamic>> _collaborations = const [];
  List<Map<String, dynamic>> _inbox = const [];
  Map<String, dynamic> _status = const {};
  final _objectiveController = TextEditingController();
  String _collaborationId = '';
  String _triggerMode = 'observe';
  String _preset = 'control';
  final Set<String> _sources = {};
  int _batchMs = 1000;
  int _maxEvents = 20;
  int _maxWakes = 6;
  int _cooldown = 10;
  int _chain = 8;
  int _pending = 500;
  int _priority = 0;
  bool _busy = false;
  String? _error;

  static const _presets = {
    'control': ['session_status', 'turn_started', 'turn_finished', 'delivery', 'tool_call', 'tool_result'],
    'finish': ['turn_finished', 'delivery'],
    'all': <String>[],
  };

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    _objectiveController.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    final api = widget.store.api;
    if (api == null) return;
    try {
      final subs = await api.get('/sessions/${widget.sessionId}/subscriptions');
      final collabs = await api.get('/collaborations', query: {'session_id': widget.sessionId});
      final inbox = await api.get('/sessions/${widget.sessionId}/inbox', query: {'limit': 20});
      final status = await api.get('/sessions/${widget.sessionId}/subscriptions/status');
      if (!mounted) return;
      final collabRows = _items(collabs);
      setState(() {
        _subscriptions = _items(subs);
        _collaborations = collabRows;
        _inbox = _items(inbox);
        _status = (status as Map?)?.cast<String, dynamic>() ?? const {};
        _collaborationId = collabRows.isEmpty ? '' : collabRows.first['id']?.toString() ?? '';
        _error = null;
      });
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    }
  }

  Future<void> _create() async {
    final api = widget.store.api;
    if (api == null || _busy) return;
    if (_collaborationId.isEmpty) {
      setState(() => _error = '请选择协作');
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final kinds = _presets[_preset];
      await api.post('/sessions/${widget.sessionId}/subscriptions', body: {
        'collaboration_id': _collaborationId,
        'source_session_ids': _sources.isEmpty ? null : _sources.toList(),
        'event_kinds': kinds == null || kinds.isEmpty ? null : kinds,
        'trigger_mode': _triggerMode,
        'wake_authorized': _triggerMode == 'wake',
        'batch_window_ms': _batchMs,
        'max_events_per_wake': _maxEvents,
        'max_wakes_per_minute': _maxWakes,
        'cooldown_s': _cooldown,
        'max_chain_depth': _chain,
        'max_inbox_pending': _pending,
        'priority': _priority,
      });
      await _load();
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _toggle(Map<String, dynamic> subscription, bool enabled) async {
    final api = widget.store.api;
    if (api == null) return;
    try {
      await api.patch('/subscriptions/${subscription['id']}', body: {'enabled': enabled});
      await _load();
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    }
  }

  Future<void> _delete(Map<String, dynamic> subscription) async {
    final api = widget.store.api;
    if (api == null) return;
    try {
      await api.delete('/subscriptions/${subscription['id']}');
      await _load();
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    }
  }

  List<Map<String, dynamic>> _items(dynamic data) {
    final items = (data is Map ? data['items'] : null) as List? ?? const [];
    return items.whereType<Map>().map((e) => e.cast<String, dynamic>()).toList();
  }

  String _sessionName(String id) {
    for (final session in widget.store.sessions) {
      if (session.id == id) return session.name;
    }
    return id;
  }

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    return Dialog(
      child: SizedBox(
        width: 860,
        height: 600,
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
                        Text('会话订阅 · 监听', style: TextStyle(fontSize: 15, fontWeight: FontWeight.w700, color: colors.text)),
                        Text('${_sessionName(widget.sessionId)} · observe 只记录，wake 显式唤醒且需授权',
                            style: TextStyle(fontSize: 10, color: colors.text3)),
                      ],
                    ),
                  ),
                  IconButton(onPressed: _busy ? null : _load, icon: const Icon(Icons.refresh, size: 17)),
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
                padding: const EdgeInsets.fromLTRB(20, 4, 20, 14),
                child: Row(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Expanded(
                      flex: 5,
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text('现有订阅', style: TextStyle(fontSize: 10.5, fontWeight: FontWeight.w700, color: colors.text2)),
                          const SizedBox(height: 4),
                          Expanded(
                            child: _subscriptions.isEmpty
                                ? Text('暂无订阅', style: TextStyle(fontSize: 11, color: colors.text3))
                                : ListView.builder(
                                    itemCount: _subscriptions.length,
                                    itemBuilder: (context, index) {
                                      final sub = _subscriptions[index];
                                      final enabled = sub['enabled'] != false;
                                      return Padding(
                                        padding: const EdgeInsets.only(bottom: 5),
                                        child: SurfaceCard(
                                          padding: const EdgeInsets.all(10),
                                          child: Column(
                                            crossAxisAlignment: CrossAxisAlignment.start,
                                            children: [
                                              Row(
                                                children: [
                                                  Pill(label: sub['trigger_mode']?.toString() ?? 'observe',
                                                      tone: sub['trigger_mode'] == 'wake' ? Tone.warn : Tone.idle),
                                                  const SizedBox(width: 6),
                                                  Expanded(
                                                    child: Text(
                                                      (sub['event_kinds'] as List?)?.join(', ') ?? '全部白名单事件',
                                                      maxLines: 1,
                                                      overflow: TextOverflow.ellipsis,
                                                      style: TextStyle(fontSize: 10.5, color: colors.text2),
                                                    ),
                                                  ),
                                                  Switch(value: enabled, onChanged: (value) => _toggle(sub, value)),
                                                ],
                                              ),
                                              Text('协作 ${sub['collaboration_id'] ?? ''} · 来源 '
                                                  '${(sub['source_session_ids'] as List?)?.length ?? 0} · 冷却 ${sub['cooldown_s'] ?? 0}s',
                                                  style: TextStyle(fontSize: 9.5, color: colors.text3)),
                                              Align(
                                                alignment: Alignment.centerRight,
                                                child: TextButton(
                                                  onPressed: () => _delete(sub),
                                                  child: const Text('删除', style: TextStyle(fontSize: 10)),
                                                ),
                                              ),
                                            ],
                                          ),
                                        ),
                                      );
                                    },
                                  ),
                          ),
                          const SizedBox(height: 6),
                          Text('最近收件箱', style: TextStyle(fontSize: 10.5, fontWeight: FontWeight.w700, color: colors.text2)),
                          Expanded(
                            child: _inbox.isEmpty
                                ? Text('暂无事件', style: TextStyle(fontSize: 10.5, color: colors.text3))
                                : ListView.builder(
                                    itemCount: _inbox.length,
                                    itemBuilder: (context, index) {
                                      final item = _inbox[index];
                                      return Text(
                                        '${item['kind'] ?? ''} · ${item['status'] ?? ''} · ${item['created_at'] ?? ''}',
                                        maxLines: 1,
                                        overflow: TextOverflow.ellipsis,
                                        style: TextStyle(fontSize: 9.5, color: colors.text3),
                                      );
                                    },
                                  ),
                          ),
                          if (_status.isNotEmpty)
                            Text('状态：${_status.entries.take(4).map((e) => '${e.key}=${e.value}').join(' · ')}',
                                style: TextStyle(fontSize: 9, color: colors.text3)),
                        ],
                      ),
                    ),
                    const SizedBox(width: 14),
                    Expanded(
                      flex: 4,
                      child: SingleChildScrollView(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text('新建订阅', style: TextStyle(fontSize: 10.5, fontWeight: FontWeight.w700, color: colors.text2)),
                            const SizedBox(height: 4),
                            DropdownButtonFormField<String>(
                              initialValue: _collaborationId.isEmpty ? null : _collaborationId,
                              decoration: const InputDecoration(labelText: '协作', isDense: true),
                              items: [
                                for (final collab in _collaborations)
                                  DropdownMenuItem(
                                    value: collab['id']?.toString() ?? '',
                                    child: Text('${collab['mode']} · ${collab['id']}',
                                        style: const TextStyle(fontSize: 11), overflow: TextOverflow.ellipsis),
                                  ),
                              ],
                              onChanged: (value) => setState(() => _collaborationId = value ?? ''),
                            ),
                            const SizedBox(height: 8),
                            DropdownButtonFormField<String>(
                              initialValue: _triggerMode,
                              decoration: const InputDecoration(labelText: '触发模式', isDense: true),
                              items: const [
                                DropdownMenuItem(value: 'observe', child: Text('Observe · 只记录不唤醒', style: TextStyle(fontSize: 11))),
                                DropdownMenuItem(value: 'wake', child: Text('Wake · 显式唤醒本会话', style: TextStyle(fontSize: 11))),
                              ],
                              onChanged: (value) => setState(() => _triggerMode = value ?? 'observe'),
                            ),
                            const SizedBox(height: 8),
                            DropdownButtonFormField<String>(
                              initialValue: _preset,
                              decoration: const InputDecoration(labelText: '事件范围', isDense: true),
                              items: const [
                                DropdownMenuItem(value: 'control', child: Text('关键状态（状态/轮次/投递/工具）', style: TextStyle(fontSize: 11))),
                                DropdownMenuItem(value: 'finish', child: Text('仅完成与投递', style: TextStyle(fontSize: 11))),
                                DropdownMenuItem(value: 'all', child: Text('全部白名单事件', style: TextStyle(fontSize: 11))),
                              ],
                              onChanged: (value) => setState(() => _preset = value ?? 'control'),
                            ),
                            const SizedBox(height: 6),
                            Text('来源会话（留空=协作全部）', style: TextStyle(fontSize: 10, color: colors.text3)),
                            Wrap(
                              spacing: 4,
                              children: [
                                for (final session in widget.store.sessions)
                                  FilterChip(
                                    label: Text(session.name, style: const TextStyle(fontSize: 9.5)),
                                    selected: _sources.contains(session.id),
                                    onSelected: (value) => setState(() {
                                      if (value) {
                                        _sources.add(session.id);
                                      } else {
                                        _sources.remove(session.id);
                                      }
                                    }),
                                    visualDensity: VisualDensity.compact,
                                  ),
                              ],
                            ),
                            const SizedBox(height: 6),
                            _numberRow(colors, '批量窗口(ms)', _batchMs, (value) => setState(() => _batchMs = value)),
                            _numberRow(colors, '每次唤醒最多事件', _maxEvents, (value) => setState(() => _maxEvents = value)),
                            _numberRow(colors, '每分钟唤醒上限', _maxWakes, (value) => setState(() => _maxWakes = value)),
                            _numberRow(colors, '冷却(秒)', _cooldown, (value) => setState(() => _cooldown = value)),
                            _numberRow(colors, '最大链深', _chain, (value) => setState(() => _chain = value)),
                            _numberRow(colors, '待处理上限', _pending, (value) => setState(() => _pending = value)),
                            _numberRow(colors, '优先级', _priority, (value) => setState(() => _priority = value)),
                            const SizedBox(height: 8),
                            SizedBox(
                              width: double.infinity,
                              child: FilledButton(
                                onPressed: _busy ? null : _create,
                                child: Text(_busy ? '创建中…' : '创建订阅'),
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
          ],
        ),
      ),
    );
  }

  Widget _numberRow(AppColors colors, String label, int value, ValueChanged<int> onChanged) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 4),
      child: Row(
        children: [
          Expanded(child: Text(label, style: TextStyle(fontSize: 10, color: colors.text2))),
          SizedBox(
            width: 90,
            child: DropdownButton<int>(
              value: value,
              isDense: true,
              items: [
                for (final option in _optionsFor(value))
                  DropdownMenuItem(value: option, child: Text('$option', style: const TextStyle(fontSize: 10.5))),
              ],
              onChanged: (selected) => onChanged(selected ?? value),
            ),
          ),
        ],
      ),
    );
  }

  List<int> _optionsFor(int value) {
    final base = <int>{0, 1, 5, 10, 20, 30, 60, 100, 200, 500, 1000};
    base.add(value);
    final sorted = base.toList()..sort();
    return sorted;
  }
}