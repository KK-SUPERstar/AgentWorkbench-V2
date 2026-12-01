import 'package:material_ui/material_ui.dart';

import '../../core/app_store.dart';
import '../../core/models.dart';
import '../theme.dart';
import '../widgets.dart';
import 'trace_logs_dialog.dart';

/// 会话诊断：执行事件回放、失败轮次、待消费投递数、工具调用历史、协作信号。
///
/// 这些数据原来只能从 WebSocket 实时流里看，页面一关就没了。这里补的是
/// 「事后可核对」：同一会话重开后能看到当时到底发生过什么。
Future<void> showSessionDiagnostics(
  BuildContext context, {
  required AppStore store,
  required String sessionId,
  required String sessionName,
}) {
  return showDialog<void>(
    context: context,
    builder: (_) => SessionDiagnosticsDialog(
      store: store,
      sessionId: sessionId,
      sessionName: sessionName,
    ),
  );
}

class SessionDiagnosticsDialog extends StatefulWidget {
  const SessionDiagnosticsDialog({
    super.key,
    required this.store,
    required this.sessionId,
    required this.sessionName,
  });

  final AppStore store;
  final String sessionId;
  final String sessionName;

  @override
  State<SessionDiagnosticsDialog> createState() => _SessionDiagnosticsDialogState();
}

class _SessionDiagnosticsDialogState extends State<SessionDiagnosticsDialog> {
  List<Map<String, dynamic>> _events = const [];
  Map<String, dynamic> _errors = const {};
  int _pending = 0;
  List<ToolCallModel> _toolCalls = const [];
  List<Map<String, dynamic>> _signals = const [];
  Map<String, dynamic> _budget = const {};
  Map<String, dynamic> _usage = const {};
  bool _busy = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    final api = widget.store.api;
    if (api == null) {
      setState(() => _error = '后端未连接，无法读取诊断数据');
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final results = await Future.wait<dynamic>([
        api.sessionEvents(widget.sessionId),
        api.sessionErrors(widget.sessionId),
        api.sessionPending(widget.sessionId),
        api.toolCalls(widget.sessionId),
        api.sessionSignals(widget.sessionId),
        api.get('/harness/budget/session/${widget.sessionId}'),
        api.get('/harness/usage/session/${widget.sessionId}'),
      ]);
      if (!mounted) return;
      setState(() {
        _events = results[0] as List<Map<String, dynamic>>;
        _errors = results[1] as Map<String, dynamic>;
        _pending = results[2] as int;
        _toolCalls = results[3] as List<ToolCallModel>;
        _signals = results[4] as List<Map<String, dynamic>>;
        _budget = (results[5] as Map?)?.cast<String, dynamic>() ?? const {};
        _usage = (results[6] as Map?)?.cast<String, dynamic>() ?? const {};
      });
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  List<Map<String, dynamic>> get _errorItems {
    final raw = _errors['items'];
    if (raw is! List) return const [];
    return raw.whereType<Map>().map((e) => e.cast<String, dynamic>()).toList();
  }

  Map<String, dynamic>? get _latestError {
    final raw = _errors['latest'];
    return raw is Map ? raw.cast<String, dynamic>() : null;
  }

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    return Dialog(
      backgroundColor: colors.surface,
      insetPadding: const EdgeInsets.all(28),
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
      child: SizedBox(
        width: 820,
        height: 600,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            _header(colors),
            if (_error != null) _errorBanner(colors),
            Expanded(
              child: DefaultTabController(
                length: 6,
                child: Column(
                  children: [
                    TabBar(
                      labelColor: colors.text,
                      unselectedLabelColor: colors.text3,
                      indicatorColor: colors.primary,
                      isScrollable: true,
                      tabAlignment: TabAlignment.start,
                      tabs: [
                        Tab(text: '事件回放 (${_events.length})'),
                        Tab(text: '错误 (${_errorItems.length})'),
                        Tab(text: '待处理'),
                        Tab(text: '工具调用 (${_toolCalls.length})'),
                        Tab(text: '协作信号 (${_signals.length})'),
                        Tab(text: '用量与预算'),
                      ],
                    ),
                    Expanded(
                      child: TabBarView(
                        children: [
                          _eventsTab(colors),
                          _errorsTab(colors),
                          _pendingTab(colors),
                          _toolCallsTab(colors),
                          _signalsTab(colors),
                          _budgetTab(colors),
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
    );
  }

  Widget _header(AppColors colors) {
    return Container(
      padding: const EdgeInsets.fromLTRB(18, 12, 10, 12),
      decoration: BoxDecoration(border: Border(bottom: BorderSide(color: colors.lineSoft))),
      child: Row(
        children: [
          Icon(Icons.monitor_heart_outlined, size: 16, color: colors.primary),
          const SizedBox(width: 8),
          Text(
            '会话诊断',
            style: TextStyle(fontSize: 13, fontWeight: FontWeight.w700, color: colors.text),
          ),
          const SizedBox(width: 8),
          Flexible(
            child: Text(
              widget.sessionName,
              overflow: TextOverflow.ellipsis,
              style: TextStyle(fontSize: 11, color: colors.text3),
            ),
          ),
          const Spacer(),
          if (_busy) const SizedBox(width: 14, height: 14, child: CircularProgressIndicator(strokeWidth: 2)),
          IconButton(
            tooltip: '重新读取',
            onPressed: _busy ? null : _load,
            iconSize: 16,
            icon: Icon(Icons.refresh, color: colors.text3),
          ),
          IconButton(
            tooltip: '关闭',
            onPressed: () => Navigator.of(context).maybePop(),
            iconSize: 16,
            icon: Icon(Icons.close, color: colors.text3),
          ),
        ],
      ),
    );
  }

  Widget _errorBanner(AppColors colors) {
    return Container(
      margin: const EdgeInsets.fromLTRB(16, 10, 16, 0),
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 9),
      decoration: BoxDecoration(
        color: colors.danger.withValues(alpha: 0.08),
        borderRadius: BorderRadius.circular(8),
        border: Border.all(color: colors.danger.withValues(alpha: 0.3)),
      ),
      child: Row(
        children: [
          Icon(Icons.error_outline, size: 15, color: colors.danger),
          const SizedBox(width: 8),
          Expanded(
            child: Text(_error!, style: TextStyle(fontSize: 11, color: colors.danger)),
          ),
          TextButton(onPressed: _busy ? null : _load, child: const Text('重试')),
        ],
      ),
    );
  }

  Widget _eventsTab(AppColors colors) {
    if (_events.isEmpty) {
      return const EmptyState(
        icon: Icons.timeline,
        title: '该会话还没有执行事件记录',
        detail: '事件由 Runtime 在执行时写入；一次都没有跑过就是空的，不是加载失败',
      );
    }
    return ListView.separated(
      padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 10),
      itemCount: _events.length,
      separatorBuilder: (_, _) => Divider(height: 1, color: colors.lineSoft),
      itemBuilder: (context, index) {
        final event = _events[index];
        final kind = event['kind']?.toString() ?? 'unknown';
        final tool = event['tool_name']?.toString();
        final status = event['status']?.toString();
        final detail = _summarize(event['payload']);
        return Padding(
          padding: const EdgeInsets.symmetric(vertical: 7),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              SizedBox(
                width: 168,
                child: Text(
                  kind,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(fontSize: 11, fontWeight: FontWeight.w600, color: colors.text2),
                ),
              ),
              SizedBox(
                width: 78,
                child: Text(
                  relativeTime(event['created_at']?.toString()),
                  style: TextStyle(fontSize: 10, color: colors.text3),
                ),
              ),
              if (tool != null && tool.isNotEmpty)
                Padding(
                  padding: const EdgeInsets.only(right: 8),
                  child: Pill(label: tool, tone: Tone.brand),
                ),
              if (status != null && status.isNotEmpty) ...[
                Pill(label: status, tone: status == 'failed' ? Tone.error : Tone.idle),
                const SizedBox(width: 8),
              ],
              Expanded(
                child: Text(
                  detail,
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(fontSize: 10.5, color: colors.text3),
                ),
              ),
            ],
          ),
        );
      },
    );
  }

  Widget _errorsTab(AppColors colors) {
    final latest = _latestError;
    if (latest == null && _errorItems.isEmpty) {
      return const EmptyState(
        icon: Icons.verified_outlined,
        title: '该会话没有失败轮次',
        detail: '失败的轮次会连同错误分类与是否可重试一起记录下来，供事后核对',
      );
    }
    return ListView(
      padding: const EdgeInsets.fromLTRB(16, 12, 16, 16),
      children: [
        if (latest != null) ...[
          SurfaceCard(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  '最近一次失败 · ${latest['category'] ?? '未知分类'}',
                  style: TextStyle(fontSize: 11.5, fontWeight: FontWeight.w700, color: colors.danger),
                ),
                const SizedBox(height: 5),
                Text(
                  '${latest['code'] ?? ''}${latest['http_status'] == null ? '' : ' · HTTP ${latest['http_status']}'}'
                  '${latest['retryable'] == true ? ' · 可重试' : ''}',
                  style: TextStyle(fontSize: 10.5, color: colors.text2),
                ),
                if (latest['turn_id'] != null) ...[
                  const SizedBox(height: 3),
                  Text(
                    '轮次 ${latest['turn_id']} · ${relativeTime(latest['created_at']?.toString())}',
                    style: TextStyle(fontSize: 10, color: colors.text3),
                  ),
                ],
              ],
            ),
          ),
          const SizedBox(height: 12),
        ],
        for (final item in _errorItems)
          Padding(
            padding: const EdgeInsets.symmetric(vertical: 6),
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                SizedBox(
                  width: 150,
                  child: Text(
                    item['category']?.toString() ?? '未知分类',
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(fontSize: 11, fontWeight: FontWeight.w600, color: colors.text2),
                  ),
                ),
                SizedBox(
                  width: 180,
                  child: Text(
                    item['code']?.toString() ?? '',
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(fontSize: 10.5, color: colors.text3),
                  ),
                ),
                if (item['retryable'] == true)
                  const Padding(
                    padding: EdgeInsets.only(right: 8),
                    child: Pill(label: '可重试', tone: Tone.warn),
                  ),
                if (item['trace_id'] != null)
                  SizedBox(
                    width: 92,
                    child: TextButton(
                      onPressed: () => showTraceLogs(
                        context,
                        store: widget.store,
                        traceId: '${item['trace_id']}',
                      ),
                      child: const Text('trace 日志', style: TextStyle(fontSize: 9.5)),
                    ),
                  ),
                Expanded(
                  child: Text(
                    relativeTime(item['created_at']?.toString()),
                    style: TextStyle(fontSize: 10, color: colors.text3),
                  ),
                ),
              ],
            ),
          ),
      ],
    );
  }

  Widget _pendingTab(AppColors colors) {
    return ListView(
      padding: const EdgeInsets.fromLTRB(16, 14, 16, 16),
      children: [
        Row(
          children: [
            Expanded(
              child: StatCard(
                label: '待消费投递',
                value: '$_pending',
                hint: _pending == 0 ? '队列已清空' : 'Runtime 尚未取走',
                tone: _pending == 0 ? Tone.idle : Tone.warn,
              ),
            ),
            const SizedBox(width: 12),
            Expanded(
              child: StatCard(
                label: '执行事件',
                value: '${_events.length}',
                hint: '最近 200 条',
              ),
            ),
            const SizedBox(width: 12),
            Expanded(
              child: StatCard(
                label: '失败轮次',
                value: '${_errorItems.length}',
                hint: '最近 50 条',
                tone: _errorItems.isEmpty ? Tone.idle : Tone.error,
              ),
            ),
          ],
        ),
        const SizedBox(height: 14),
        Text(
          '「待消费投递」是投递表里还没被 Runtime 取走的条数，和「正在执行」不是一回事：'
          '它为 0 只说明队列清空，不代表会话空闲。',
          style: TextStyle(fontSize: 10.5, height: 1.6, color: colors.text3),
        ),
      ],
    );
  }

  Widget _toolCallsTab(AppColors colors) {
    if (_toolCalls.isEmpty) {
      return const EmptyState(
        icon: Icons.handyman_outlined,
        title: '该会话没有工具调用记录',
        detail: '工具调用落库后才有历史；只读对话不产生记录',
      );
    }
    return ListView.separated(
      padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 10),
      itemCount: _toolCalls.length,
      separatorBuilder: (_, _) => Divider(height: 1, color: colors.lineSoft),
      itemBuilder: (context, index) {
        final call = _toolCalls[index];
        final failed = call.status == 'failed' || call.error != null;
        return Padding(
          padding: const EdgeInsets.symmetric(vertical: 7),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              SizedBox(
                width: 140,
                child: Text(
                  call.toolName,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(fontSize: 11, fontWeight: FontWeight.w600, color: colors.text2),
                ),
              ),
              SizedBox(
                width: 74,
                child: Text(
                  relativeTime(call.createdAt).isEmpty ? (call.status) : relativeTime(call.createdAt),
                  style: TextStyle(fontSize: 9.5, color: colors.text3),
                ),
              ),
              Pill(label: call.status, tone: failed ? Tone.error : Tone.idle),
              const SizedBox(width: 8),
              if (call.durationMs != null)
                Padding(
                  padding: const EdgeInsets.only(right: 8),
                  child: Text('${call.durationMs}ms', style: TextStyle(fontSize: 9.5, color: colors.text3)),
                ),
              Expanded(
                child: Text(
                  failed ? (call.error ?? '失败') : _summarize(call.args),
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(fontSize: 10, color: failed ? colors.danger : colors.text3),
                ),
              ),
            ],
          ),
        );
      },
    );
  }

  Widget _signalsTab(AppColors colors) {
    if (_signals.isEmpty) {
      return const EmptyState(
        icon: Icons.hub_outlined,
        title: '该会话没有协作信号',
        detail: '只有参与运行中的协作时才会产生对端信号；单独会话永远是空的',
      );
    }
    return ListView.builder(
      padding: const EdgeInsets.fromLTRB(16, 10, 16, 16),
      itemCount: _signals.length,
      itemBuilder: (context, index) {
        final signal = _signals[index];
        final stale = signal['stale'] == true;
        final pending = signal['pending_deliveries'];
        return Padding(
          padding: const EdgeInsets.only(bottom: 6),
          child: SurfaceCard(
            padding: const EdgeInsets.fromLTRB(11, 8, 11, 8),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    Text(
                      '${signal['name'] ?? signal['session_id'] ?? '对端'}',
                      style: TextStyle(fontSize: 11.5, fontWeight: FontWeight.w600, color: colors.text),
                    ),
                    const SizedBox(width: 8),
                    Pill(label: '${signal['status'] ?? 'unknown'}', tone: stale ? Tone.warn : Tone.live),
                    if (stale) const Padding(padding: EdgeInsets.only(left: 6), child: Pill(label: 'stale', tone: Tone.error)),
                    const Spacer(),
                    if (pending != null)
                      Text('待投递 $pending', style: TextStyle(fontSize: 9.5, color: colors.text3)),
                  ],
                ),
                const SizedBox(height: 3),
                Text(
                  '最近事件 ${signal['last_event_kind'] ?? '—'} · '
                  '${signal['last_event_age_s'] == null ? '无时间戳' : '${signal['last_event_age_s']}s 前'}'
                  '${signal['last_delivery_status'] == null ? '' : ' · 上次投递 ${signal['last_delivery_status']}'}',
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(fontSize: 9.5, color: colors.text3),
                ),
              ],
            ),
          ),
        );
      },
    );
  }

  /// 用量与预算都来自后端聚合（`/harness/budget|usage/session/{id}`）。
  /// 成本状态可能是 known / partial / unknown，unknown 绝不能显示成 $0。
  Widget _budgetTab(AppColors colors) {
    final costStatus = _budget['cost_status']?.toString() ?? 'unknown';
    final cost = _budget['cost_usd'];
    final costText = switch (costStatus) {
      'known' => '\$${_money(cost)}',
      'partial' => '\$${_money(cost)}（部分记录缺价格）',
      _ => '未知（无价格记录，不按 0 计算）',
    };
    final budgetRows = <(String, String)>[
      ('输入 Token', '${_int(_budget['input_tokens'])}'),
      ('输出 Token', '${_int(_budget['output_tokens'])}'),
      ('缓存读 / 写', '${_int(_budget['cache_read_tokens'])} / ${_int(_budget['cache_write_tokens'])}'),
      ('请求数', '${_int(_budget['requests'])}'),
      ('成本', costText),
    ];
    final providers = (_budget['by_provider'] as Map?)?.cast<String, dynamic>() ?? const {};
    final models = (_budget['by_model'] as Map?)?.cast<String, dynamic>() ?? const {};
    final usageBuckets = _usage.entries.toList()..sort((a, b) => a.key.compareTo(b.key));
    return ListView(
      padding: const EdgeInsets.fromLTRB(16, 12, 16, 16),
      children: [
        Text('会话作用域：session / ${widget.sessionId}',
            style: TextStyle(fontSize: 10, color: colors.text3)),
        const SizedBox(height: 6),
        SurfaceCard(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              for (final row in budgetRows)
                Padding(
                  padding: const EdgeInsets.symmetric(vertical: 2),
                  child: Row(
                    children: [
                      SizedBox(
                        width: 96,
                        child: Text(row.$1, style: TextStyle(fontSize: 10.5, color: colors.text3)),
                      ),
                      Expanded(
                        child: Text(row.$2, style: TextStyle(fontSize: 11, color: colors.text2)),
                      ),
                    ],
                  ),
                ),
            ],
          ),
        ),
        const SizedBox(height: 12),
        Text('按 provider', style: TextStyle(fontSize: 10.5, fontWeight: FontWeight.w700, color: colors.text2)),
        const SizedBox(height: 4),
        if (providers.isEmpty)
          Text('没有 provider 维度的记录', style: TextStyle(fontSize: 10, color: colors.text3))
        else
          for (final entry in providers.entries) _bucketRow(colors, entry.key, entry.value),
        const SizedBox(height: 10),
        Text('按 model', style: TextStyle(fontSize: 10.5, fontWeight: FontWeight.w700, color: colors.text2)),
        const SizedBox(height: 4),
        if (models.isEmpty)
          Text('没有 model 维度的记录', style: TextStyle(fontSize: 10, color: colors.text3))
        else
          for (final entry in models.entries) _bucketRow(colors, entry.key, entry.value),
        const SizedBox(height: 10),
        Text('用量分桶（/harness/usage，默认按 provider）',
            style: TextStyle(fontSize: 10.5, fontWeight: FontWeight.w700, color: colors.text2)),
        const SizedBox(height: 4),
        if (usageBuckets.isEmpty)
          Text('该会话还没有写入任何用量记录', style: TextStyle(fontSize: 10, color: colors.text3))
        else
          for (final entry in usageBuckets) _bucketRow(colors, entry.key, entry.value),
      ],
    );
  }

  Widget _bucketRow(AppColors colors, String name, dynamic value) {
    final row = value is Map ? value.cast<String, dynamic>() : const <String, dynamic>{};
    final requests = _int(row['requests']);
    final tokens = _int(row['input_tokens']) + _int(row['output_tokens']);
    final status = row['cost_status']?.toString() ?? 'unknown';
    final cost = status == 'unknown' ? '成本未知' : '\$${_money(row['cost_usd'])}';
    return Padding(
      padding: const EdgeInsets.only(bottom: 3),
      child: Row(
        children: [
          SizedBox(
            width: 150,
            child: Text(name, maxLines: 1, overflow: TextOverflow.ellipsis,
                style: TextStyle(fontSize: 10, color: colors.text2)),
          ),
          Text('$requests 次 · $tokens token · $cost',
              style: TextStyle(fontSize: 9.5, color: colors.text3)),
        ],
      ),
    );
  }

  static int _int(Object? value) => value is num ? value.toInt() : 0;

  static String _money(Object? value) {
    if (value is num) return value.toStringAsFixed(value == value.roundToDouble() ? 0 : 4);
    return '—';
  }

  /// payload 只在列表里给一眼能看懂的摘要，完整内容留在数据库里，避免把
  /// 工具参数（可能含路径）铺满界面。
  static String _summarize(Object? payload) {
    if (payload is! Map || payload.isEmpty) return '';
    final parts = <String>[];
    for (final entry in payload.entries) {
      final value = '${entry.value}'.replaceAll('\n', ' ');
      parts.add('${entry.key}=${value.length > 40 ? '${value.substring(0, 40)}…' : value}');
      if (parts.length == 3) break;
    }
    final joined = parts.join(' · ');
    return joined.length > 110 ? '${joined.substring(0, 110)}…' : joined;
  }
}
