import 'package:material_ui/material_ui.dart';

import '../../core/app_store.dart';
import '../../core/models.dart';
import '../theme.dart';
import '../widgets.dart';

/// 会话信息与生命周期动作：重命名、记忆注入开关、权限明细、归档恢复。
///
/// 这四样此前都没有界面：名称只能由后端生成、记忆开关只能改配置、
/// 已授予的权限看不到凭据人和时间、归档后的会话在默认列表里消失且无法恢复。
Future<void> showSessionInfo(
  BuildContext context, {
  required AppStore store,
  required SessionModel session,
  VoidCallback? onChanged,
}) {
  return showDialog<void>(
    context: context,
    builder: (_) => SessionInfoDialog(store: store, session: session, onChanged: onChanged),
  );
}

class SessionInfoDialog extends StatefulWidget {
  const SessionInfoDialog({super.key, required this.store, required this.session, this.onChanged});

  final AppStore store;
  final SessionModel session;
  final VoidCallback? onChanged;

  @override
  State<SessionInfoDialog> createState() => _SessionInfoDialogState();
}

class _SessionInfoDialogState extends State<SessionInfoDialog> {
  late final TextEditingController _name = TextEditingController(text: widget.session.name);
  SessionModel? _detail;
  Map<String, bool> _permissions = const {};
  List<Map<String, dynamic>> _grants = const [];
  Map<String, dynamic>? _supervisor;
  bool _isSupervisorSession = false;
  bool _busy = false;
  bool _restoreSubscriptions = false;
  String? _error;
  String _note = '';

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    _name.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    final api = widget.store.api;
    if (api == null) {
      setState(() => _error = '后端未连接，无法读取会话信息');
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final results = await Future.wait<Object>([
        api.session(widget.session.id),
        api.sessionPermissions(widget.session.id),
        api.supervisorForSession(widget.session.id),
      ]);
      if (!mounted) return;
      final detail = results[0] as SessionModel;
      final payload = results[1] as Map<String, dynamic>;
      final supervision = results[2] as Map<String, dynamic>;
      final perms = ((payload['permissions'] as Map?) ?? const {}).map(
        (key, value) => MapEntry(key.toString(), value == true),
      );
      final grants = ((payload['grants'] as List?) ?? const [])
          .whereType<Map>()
          .map((e) => e.cast<String, dynamic>())
          .toList();
      setState(() {
        _detail = detail;
        _permissions = perms;
        _grants = grants;
        _supervisor = (supervision['supervisor'] as Map?)?.cast<String, dynamic>();
        _isSupervisorSession = supervision['is_supervisor'] == true;
        _name.text = detail.name;
      });
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _save(String label, Map<String, dynamic> changes) async {
    final api = widget.store.api;
    if (api == null) return;
    setState(() {
      _busy = true;
      _note = '';
      _error = null;
    });
    try {
      final updated = await api.updateSession(widget.session.id, changes);
      if (!mounted) return;
      setState(() {
        _detail = SessionModel.fromJson(updated);
        _note = '已保存：$label';
      });
      widget.onChanged?.call();
    } catch (error) {
      if (mounted) setState(() => _error = '保存失败：$error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _rename() async {
    final name = _name.text.trim();
    if (name.isEmpty) {
      setState(() => _error = '会话名称不能为空');
      return;
    }
    if (name == (_detail?.name ?? widget.session.name)) {
      setState(() => _note = '名称未变化，未发出请求');
      return;
    }
    await _save('名称', {'name': name});
  }

  Future<void> _toggleMemory(bool value) => _save('记忆注入${value ? '已开启' : '已关闭'}', {'memory_enabled': value});

  Future<void> _unarchive() async {
    final api = widget.store.api;
    if (api == null) return;
    setState(() {
      _busy = true;
      _note = '';
      _error = null;
    });
    try {
      await api.unarchiveSession(widget.session.id, restoreSubscriptions: _restoreSubscriptions);
      if (!mounted) return;
      setState(() => _note = '已恢复归档${_restoreSubscriptions ? '，同时恢复了订阅' : ''}');
      await _load();
      widget.onChanged?.call();
    } catch (error) {
      if (mounted) setState(() => _error = '恢复归档失败：$error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  SessionModel get _current => _detail ?? widget.session;

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    final session = _current;
    final archived = session.archived;
    return Dialog(
      backgroundColor: colors.surface,
      insetPadding: const EdgeInsets.all(28),
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
      child: SizedBox(
        width: 660,
        height: 640,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            _header(colors, session),
            if (_error != null) _banner(colors, _error!, isError: true),
            if (_note.isNotEmpty) _banner(colors, _note, isError: false),
            Expanded(
              child: _busy && _detail == null
                  ? const Center(child: SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2)))
                  : ListView(
                      padding: const EdgeInsets.fromLTRB(18, 12, 18, 18),
                      children: [
                        _nameRow(colors),
                        const SizedBox(height: 14),
                        _facts(colors, session),
                        const SizedBox(height: 14),
                        _memoryRow(colors, session),
                        const SizedBox(height: 14),
                        _supervisorBlock(colors),
                        const SizedBox(height: 14),
                        _permissionBlock(colors),
                        const SizedBox(height: 14),
                        _archiveBlock(colors, archived),
                      ],
                    ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _header(AppColors colors, SessionModel session) {
    return Container(
      padding: const EdgeInsets.fromLTRB(18, 12, 10, 12),
      decoration: BoxDecoration(border: Border(bottom: BorderSide(color: colors.lineSoft))),
      child: Row(
        children: [
          Icon(Icons.info_outline, size: 16, color: colors.primary),
          const SizedBox(width: 8),
          Text('会话信息', style: TextStyle(fontSize: 13, fontWeight: FontWeight.w700, color: colors.text)),
          const SizedBox(width: 8),
          Flexible(
            child: Text(
              session.id,
              overflow: TextOverflow.ellipsis,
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
    );
  }

  Widget _banner(AppColors colors, String text, {required bool isError}) {
    final color = isError ? colors.danger : colors.success;
    return Container(
      margin: const EdgeInsets.fromLTRB(16, 10, 16, 0),
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
      decoration: BoxDecoration(
        color: color.withValues(alpha: 0.08),
        borderRadius: BorderRadius.circular(8),
        border: Border.all(color: color.withValues(alpha: 0.3)),
      ),
      child: Text(text, style: TextStyle(fontSize: 11, color: color)),
    );
  }

  Widget _nameRow(AppColors colors) {
    return Row(
      children: [
        Expanded(
          child: TextField(
            controller: _name,
            decoration: const InputDecoration(
              labelText: '会话名称',
              isDense: true,
              border: OutlineInputBorder(),
            ),
            style: const TextStyle(fontSize: 12),
            onSubmitted: (_) => _rename(),
          ),
        ),
        const SizedBox(width: 8),
        FilledButton(
          onPressed: _busy ? null : _rename,
          child: const Text('保存名称', style: TextStyle(fontSize: 10.5)),
        ),
      ],
    );
  }

  Widget _facts(AppColors colors, SessionModel session) {
    final rows = <(String, String)>[
      ('路由', session.adapterType),
      ('模型', session.modelDisplayName.isEmpty ? '—' : session.modelDisplayName),
      ('Agent', session.agentId ?? '—'),
      ('工作区', session.workspacePath ?? '未绑定'),
      ('状态', session.status),
      ('最近更新', relativeTime(session.updatedAt).isEmpty ? '—' : relativeTime(session.updatedAt)),
    ];
    return SurfaceCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          for (final row in rows)
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 2.5),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  SizedBox(
                    width: 74,
                    child: Text(row.$1, style: TextStyle(fontSize: 10.5, color: colors.text3)),
                  ),
                  Expanded(
                    child: Text(
                      row.$2,
                      maxLines: 2,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(fontSize: 11, color: colors.text2),
                    ),
                  ),
                ],
              ),
            ),
        ],
      ),
    );
  }

  Widget _memoryRow(AppColors colors, SessionModel session) {
    return SurfaceCard(
      child: Row(
        children: [
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text('记忆注入', style: TextStyle(fontSize: 11.5, fontWeight: FontWeight.w600, color: colors.text)),
                const SizedBox(height: 3),
                Text(
                  session.memoryEnabled ? '下一次推理会带上已授权的记忆空间' : '关闭时不注入任何记忆，工具仍可显式读写已授权空间',
                  style: TextStyle(fontSize: 10, height: 1.5, color: colors.text3),
                ),
              ],
            ),
          ),
          Switch(
            value: session.memoryEnabled,
            onChanged: _busy ? null : _toggleMemory,
          ),
        ],
      ),
    );
  }

  Widget _supervisorBlock(AppColors colors) {
    final supervisor = _supervisor;
    final targets = (supervisor?['target_session_ids'] as List?) ?? const [];
    return SurfaceCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Text('监督者', style: TextStyle(fontSize: 11.5, fontWeight: FontWeight.w600, color: colors.text)),
              const SizedBox(width: 8),
              if (_isSupervisorSession) const Pill(label: '本会话就是监督者', tone: Tone.brand),
            ],
          ),
          const SizedBox(height: 4),
          if (supervisor == null)
            Text(
              '未绑定监督者：该会话的轮次不会被自动审查，也不会产生告警',
              style: TextStyle(fontSize: 10, height: 1.5, color: colors.text3),
            )
          else ...[
            Text(
              '${supervisor['name'] ?? supervisor['id'] ?? '未命名监督器'} · '
              '模式 ${supervisor['mode'] ?? 'remind'} · '
              '${supervisor['enabled'] == false ? '已停用' : '启用中'}',
              style: TextStyle(fontSize: 10.5, color: colors.text2),
            ),
            const SizedBox(height: 2),
            Text(
              '审查 ${targets.length} 个目标会话${supervisor['auto_pause'] == true ? ' · 触发严重告警时自动暂停' : ''}',
              style: TextStyle(fontSize: 9.5, color: colors.text3),
            ),
          ],
        ],
      ),
    );
  }

  Widget _permissionBlock(AppColors colors) {
    final entries = _permissions.entries.toList()..sort((a, b) => a.key.compareTo(b.key));
    return SurfaceCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Text('权限', style: TextStyle(fontSize: 11.5, fontWeight: FontWeight.w600, color: colors.text)),
              const SizedBox(width: 8),
              Text('${_grants.length} 条授权记录', style: TextStyle(fontSize: 10, color: colors.text3)),
            ],
          ),
          const SizedBox(height: 7),
          if (entries.isEmpty)
            Text('该会话没有任何权限标记，按默认只读处理', style: TextStyle(fontSize: 10, color: colors.text3))
          else
            Wrap(
              spacing: 6,
              runSpacing: 4,
              children: [
                for (final entry in entries)
                  Pill(
                    label: '${entry.key} ${entry.value ? '已授予' : '未授予'}',
                    tone: entry.value ? Tone.warn : Tone.idle,
                  ),
              ],
            ),
          if (_grants.isNotEmpty) ...[
            const SizedBox(height: 8),
            for (final grant in _grants)
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 2),
                child: Text(
                  '${grant['permission'] ?? '未知权限'} · ${grant['granted_by'] ?? '—'} · '
                  '${relativeTime(grant['granted_at']?.toString()).isEmpty ? '—' : relativeTime(grant['granted_at']?.toString())}'
                  '${grant['revoked_at'] == null ? '' : ' · 已撤销'}'
                  '${grant['reason'] == null ? '' : ' · ${grant['reason']}'}',
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(fontSize: 9.5, color: colors.text3),
                ),
              ),
          ],
        ],
      ),
    );
  }

  Widget _archiveBlock(AppColors colors, bool archived) {
    return SurfaceCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(archived ? '该会话已归档' : '该会话未归档',
              style: TextStyle(fontSize: 11.5, fontWeight: FontWeight.w600, color: colors.text)),
          const SizedBox(height: 3),
          Text(
            archived ? '归档后不在默认列表出现，订阅已停止；恢复后可选择是否重建订阅' : '归档入口在会话列表的「删除」流程里，此处只负责恢复',
            style: TextStyle(fontSize: 10, height: 1.5, color: colors.text3),
          ),
          if (archived) ...[
            const SizedBox(height: 6),
            Row(
              children: [
                Checkbox(
                  value: _restoreSubscriptions,
                  onChanged: _busy ? null : (value) => setState(() => _restoreSubscriptions = value == true),
                ),
                Text('同时恢复订阅', style: TextStyle(fontSize: 10, color: colors.text2)),
                const Spacer(),
                FilledButton(
                  onPressed: _busy ? null : _unarchive,
                  child: const Text('恢复归档', style: TextStyle(fontSize: 10.5)),
                ),
              ],
            ),
          ],
        ],
      ),
    );
  }
}
