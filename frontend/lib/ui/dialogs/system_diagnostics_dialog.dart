import 'package:material_ui/material_ui.dart';

import '../../core/app_store.dart';
import '../theme.dart';

/// 系统诊断：进程身份、运行统计、崩溃日志。
///
/// 这三个接口原来只能手工 curl。界面上能看到的只有"状态：ready"和 PID，
/// 一旦后端重启、WebSocket 掉客户端、或崩溃日志里已经在报警，用户没有任何入口核对。
/// 这里补的是可核对性：进程是谁、跑了多久、数据库迁移到第几版、
/// WebSocket 积压/丢弃有没有发生、以及最近 50 条崩溃记录。
Future<void> showSystemDiagnostics(BuildContext context, {required AppStore store}) {
  return showDialog<void>(
    context: context,
    builder: (_) => SystemDiagnosticsDialog(store: store),
  );
}

class SystemDiagnosticsDialog extends StatefulWidget {
  const SystemDiagnosticsDialog({super.key, required this.store});

  final AppStore store;

  @override
  State<SystemDiagnosticsDialog> createState() => _SystemDiagnosticsDialogState();
}

class _SystemDiagnosticsDialogState extends State<SystemDiagnosticsDialog> {
  Map<String, dynamic> _info = const {};
  Map<String, dynamic> _stats = const {};
  List<Map<String, dynamic>> _crashes = const [];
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
      setState(() => _error = '后端未连接，无法读取系统信息');
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final results = await Future.wait<dynamic>([
        api.get('/system/info'),
        api.get('/system/stats'),
        api.get('/system/crash'),
      ]);
      if (!mounted) return;
      setState(() {
        _info = _asMap(results[0]);
        _stats = _asMap(results[1]);
        final crash = _asMap(results[2]);
        final items = crash['items'];
        _crashes = items is List
            ? items.whereType<Map>().map((e) => e.cast<String, dynamic>()).toList()
            : const [];
      });
    } catch (error) {
      // 读不到就是读不到：不把失败渲染成 0 会话 / 0 崩溃。
      if (mounted) setState(() => _error = '读取系统信息失败：$error');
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
        width: 760,
        height: 560,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            _header(colors),
            if (_error != null) _errorBanner(colors),
            Expanded(
              child: DefaultTabController(
                length: 3,
                child: Column(
                  children: [
                    TabBar(
                      labelColor: colors.text,
                      unselectedLabelColor: colors.text3,
                      indicatorColor: colors.primary,
                      isScrollable: true,
                      tabAlignment: TabAlignment.start,
                      tabs: [
                        const Tab(text: '进程与版本'),
                        const Tab(text: '运行统计'),
                        Tab(text: '崩溃日志 (${_crashes.length})'),
                      ],
                    ),
                    Expanded(
                      child: TabBarView(
                        children: [
                          _infoTab(colors),
                          _statsTab(colors),
                          _crashTab(colors),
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
          Icon(Icons.dns_outlined, size: 16, color: colors.primary),
          const SizedBox(width: 8),
          Text('系统诊断', style: TextStyle(fontSize: 13, fontWeight: FontWeight.w700, color: colors.text)),
          const SizedBox(width: 8),
          Text(
            '${_info['host'] ?? '-'}:${_info['port'] ?? '-'}',
            style: TextStyle(fontSize: 11, color: colors.text3),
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
      margin: const EdgeInsets.fromLTRB(16, 12, 16, 0),
      padding: const EdgeInsets.all(10),
      decoration: BoxDecoration(
        color: colors.danger.withValues(alpha: 0.08),
        borderRadius: BorderRadius.circular(8),
        border: Border.all(color: colors.danger.withValues(alpha: 0.3)),
      ),
      child: Row(
        children: [
          Icon(Icons.error_outline, size: 14, color: colors.danger),
          const SizedBox(width: 8),
          Expanded(
            child: Text(_error!, style: TextStyle(fontSize: 11, color: colors.danger)),
          ),
          TextButton(
            onPressed: _busy ? null : _load,
            child: const Text('重试', style: TextStyle(fontSize: 11)),
          ),
        ],
      ),
    );
  }

  Widget _infoTab(AppColors colors) {
    if (_info.isEmpty) return _empty(colors, _error == null ? '读取中…' : '进程信息不可用');
    final rows = <List<String>>[
      ['进程 PID', '${_info['pid'] ?? '-'}'],
      ['父进程 PID', '${_info['parent_pid'] ?? '-'}'],
      ['监听地址', '${_info['host'] ?? '-'}:${_info['port'] ?? '-'}'],
      ['版本', '${_info['version'] ?? '-'}'],
      ['就绪状态', _info['ready'] == true ? '已就绪' : '未就绪'],
      ['启动时间', '${_info['started_at'] ?? '-'}'],
      ['已运行', _uptime(_info['uptime_ms'])],
      ['数据库版本', _info['db_version'] == null ? '未知' : 'Migration ${_info['db_version']}'],
      ['WebSocket 客户端', '${_info['ws_clients'] ?? '-'}'],
      ['数据目录', '${_info['data_dir'] ?? '-'}'],
      ['日志目录', '${_info['log_dir'] ?? '-'}'],
    ];
    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        _note(colors, '这些字段来自后端进程自身（`GET /system/info`），不是客户端本地状态。'),
        const SizedBox(height: 10),
        for (final row in rows) _kv(colors, row[0], row[1]),
      ],
    );
  }

  Widget _statsTab(AppColors colors) {
    if (_stats.isEmpty) return _empty(colors, _error == null ? '读取中…' : '运行统计不可用');
    final backlog = _int(_stats['ws_backlog']);
    final dropped = _int(_stats['ws_dropped']);
    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        _note(colors, '统计口径为当前实例实时值（`GET /system/stats`）；会话数含已归档。'),
        const SizedBox(height: 10),
        _kv(colors, '会话总数', '${_int(_stats['sessions'])}'),
        _kv(colors, '任务总数', '${_int(_stats['tasks'])}'),
        _kv(colors, 'WebSocket 客户端', '${_int(_stats['ws_clients'])}'),
        _kv(colors, 'WebSocket 待发队列', '$backlog'),
        _kv(colors, 'WebSocket 丢弃事件', '$dropped'),
        if (dropped > 0) ...[
          const SizedBox(height: 8),
          Container(
            padding: const EdgeInsets.all(10),
            decoration: BoxDecoration(
              color: colors.warning.withValues(alpha: 0.08),
              borderRadius: BorderRadius.circular(8),
              border: Border.all(color: colors.warning.withValues(alpha: 0.3)),
            ),
            child: Row(
              children: [
                Icon(Icons.warning_amber_outlined, size: 14, color: colors.warning),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(
                    '已有 $dropped 条事件因客户端消费不过来被丢弃，实时视图可能缺帧，请到会话诊断回放核对。',
                    style: TextStyle(fontSize: 11, color: colors.warning),
                  ),
                ),
              ],
            ),
          ),
        ],
      ],
    );
  }

  Widget _crashTab(AppColors colors) {
    if (_crashes.isEmpty) {
      return _empty(colors, _error == null ? '最近没有崩溃记录（最多读 50 条）' : '崩溃日志不可用');
    }
    return ListView.separated(
      padding: const EdgeInsets.all(16),
      itemCount: _crashes.length,
      separatorBuilder: (_, _) => Divider(height: 16, color: colors.lineSoft),
      itemBuilder: (context, index) {
        final row = _crashes[index];
        final event = '${row['event'] ?? '-'}';
        final error = '${row['error'] ?? ''}';
        return Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Container(
                  padding: const EdgeInsets.symmetric(horizontal: 5, vertical: 1),
                  decoration: BoxDecoration(
                    color: colors.danger.withValues(alpha: 0.12),
                    borderRadius: BorderRadius.circular(3),
                  ),
                  child: Text(event, style: TextStyle(fontSize: 9, color: colors.danger)),
                ),
                const SizedBox(width: 6),
                Text('${row['ts'] ?? '-'}', style: TextStyle(fontSize: 9, color: colors.text3)),
                const SizedBox(width: 6),
                Text('side=${row['side'] ?? '-'}', style: TextStyle(fontSize: 9, color: colors.text3)),
                if (row['session_id'] != null) ...[
                  const SizedBox(width: 6),
                  Text('session=${row['session_id']}', style: TextStyle(fontSize: 9, color: colors.text3)),
                ],
              ],
            ),
            if (error.isNotEmpty) ...[
              const SizedBox(height: 4),
              SelectableText(error, style: TextStyle(fontSize: 11, color: colors.text)),
            ],
          ],
        );
      },
    );
  }

  Widget _note(AppColors colors, String text) =>
      Text(text, style: TextStyle(fontSize: 10, color: colors.text3, height: 1.5));

  Widget _kv(AppColors colors, String label, String value) {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 4),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          SizedBox(
            width: 130,
            child: Text(label, style: TextStyle(fontSize: 11, color: colors.text3)),
          ),
          Expanded(
            child: SelectableText(value, style: TextStyle(fontSize: 11, color: colors.text)),
          ),
        ],
      ),
    );
  }

  Widget _empty(AppColors colors, String text) {
    return Center(child: Text(text, style: TextStyle(fontSize: 11, color: colors.text3)));
  }

  static Map<String, dynamic> _asMap(dynamic raw) =>
      raw is Map ? raw.cast<String, dynamic>() : const {};

  static int _int(dynamic raw) => raw is num ? raw.toInt() : 0;

  static String _uptime(dynamic raw) {
    if (raw is! num) return '-';
    var ms = raw.toInt();
    if (ms < 0) return '-';
    final days = ms ~/ 86400000;
    ms -= days * 86400000;
    final hours = ms ~/ 3600000;
    ms -= hours * 3600000;
    final minutes = ms ~/ 60000;
    ms -= minutes * 60000;
    final seconds = ms ~/ 1000;
    final parts = <String>[];
    if (days > 0) parts.add('${days}d');
    if (hours > 0 || parts.isNotEmpty) parts.add('${hours}h');
    parts.add('${minutes}m');
    parts.add('${seconds}s');
    return parts.join(' ');
  }
}
