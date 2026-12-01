import 'package:material_ui/material_ui.dart';

import '../../core/app_store.dart';
import '../theme.dart';
import '../widgets.dart';

/// 按 trace id 反查一次请求在全部日志分类里的落点。
///
/// 错误卡片只显示一条分类日志；同一个 trace 下的 comm / agent / audit / tool
/// 记录分散在不同分类里，排查时必须能一次看全。
Future<void> showTraceLogs(
  BuildContext context, {
  required AppStore store,
  required String traceId,
}) {
  return showDialog<void>(
    context: context,
    builder: (_) => TraceLogsDialog(store: store, traceId: traceId),
  );
}

class TraceLogsDialog extends StatefulWidget {
  const TraceLogsDialog({super.key, required this.store, required this.traceId});

  final AppStore store;
  final String traceId;

  @override
  State<TraceLogsDialog> createState() => _TraceLogsDialogState();
}

class _TraceLogsDialogState extends State<TraceLogsDialog> {
  List<Map<String, dynamic>> _items = const [];
  Map<String, dynamic> _byCategory = const {};
  int _total = 0;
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
      setState(() => _error = '后端未连接，无法读取日志');
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final data = await api.traceLogs(widget.traceId);
      if (!mounted) return;
      setState(() {
        _items = ((data['items'] as List?) ?? const [])
            .whereType<Map>()
            .map((e) => e.cast<String, dynamic>())
            .toList();
        _byCategory = ((data['by_category'] as Map?) ?? const {}).cast<String, dynamic>();
        _total = data['total'] is num ? (data['total'] as num).toInt() : _items.length;
      });
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    return Dialog(
      backgroundColor: colors.surface,
      insetPadding: const EdgeInsets.all(28),
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
      child: SizedBox(
        width: 900,
        height: 620,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Container(
              padding: const EdgeInsets.fromLTRB(18, 12, 10, 12),
              decoration: BoxDecoration(border: Border(bottom: BorderSide(color: colors.lineSoft))),
              child: Row(
                children: [
                  Icon(Icons.route_outlined, size: 16, color: colors.primary),
                  const SizedBox(width: 8),
                  Text('trace 日志', style: TextStyle(fontSize: 13, fontWeight: FontWeight.w700, color: colors.text)),
                  const SizedBox(width: 8),
                  Flexible(
                    child: SelectableText(
                      widget.traceId,
                      maxLines: 1,
                      style: TextStyle(fontSize: 10.5, color: colors.text3),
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
            ),
            if (_error != null)
              Container(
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
                    Expanded(child: Text(_error!, style: TextStyle(fontSize: 11, color: colors.danger))),
                    TextButton(onPressed: _busy ? null : _load, child: const Text('重试')),
                  ],
                ),
              ),
            Expanded(
              child: _items.isEmpty && !_busy
                  ? const EmptyState(
                      icon: Icons.search_off,
                      title: '该 trace 没有日志记录',
                      detail: '日志按 trace id 落盘；如果请求发生在日志轮转之前，这里就是空的',
                    )
                  : ListView.builder(
                      padding: const EdgeInsets.fromLTRB(16, 8, 16, 16),
                      itemCount: _items.length + 1,
                      itemBuilder: (context, index) {
                        if (index == 0) return _summary(colors);
                        final row = _items[index - 1];
                        final level = row['level']?.toString() ?? 'info';
                        final color = switch (level) {
                          'error' => colors.danger,
                          'warn' || 'warning' => colors.warning,
                          _ => colors.text3,
                        };
                        return Padding(
                          padding: const EdgeInsets.symmetric(vertical: 4),
                          child: Row(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              SizedBox(
                                width: 150,
                                child: Text(
                                  '${row['ts'] ?? ''}',
                                  maxLines: 1,
                                  overflow: TextOverflow.ellipsis,
                                  style: TextStyle(fontSize: 9.5, color: colors.text3),
                                ),
                              ),
                              SizedBox(
                                width: 92,
                                child: Text(
                                  '${row['category'] ?? ''}',
                                  maxLines: 1,
                                  overflow: TextOverflow.ellipsis,
                                  style: TextStyle(fontSize: 10, fontWeight: FontWeight.w600, color: color),
                                ),
                              ),
                              SizedBox(
                                width: 64,
                                child: Text(
                                  '${row['event'] ?? ''}',
                                  maxLines: 1,
                                  overflow: TextOverflow.ellipsis,
                                  style: TextStyle(fontSize: 10, color: colors.text2),
                                ),
                              ),
                              Expanded(
                                child: Text(
                                  '${row['message'] ?? row['detail'] ?? ''}',
                                  maxLines: 3,
                                  overflow: TextOverflow.ellipsis,
                                  style: TextStyle(fontSize: 10, height: 1.4, color: colors.text3),
                                ),
                              ),
                            ],
                          ),
                        );
                      },
                    ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _summary(AppColors colors) {
    final parts = _byCategory.entries.map((e) => '${e.key} ${e.value}').join(' · ');
    return Padding(
      padding: const EdgeInsets.only(bottom: 6),
      child: Text(
        '$_total 条记录${parts.isEmpty ? '' : ' · $parts'}',
        style: TextStyle(fontSize: 10.5, color: colors.text2),
      ),
    );
  }
}
