import 'package:material_ui/material_ui.dart';

import '../../core/app_store.dart';
import '../theme.dart';
import '../widgets.dart';

/// Web account and Codex account management. Codex status/login reuse the
/// backend Codex controller (device-code flow), so no CLI is invoked here.
class AccountsDialog extends StatefulWidget {
  const AccountsDialog({super.key, required this.store, this.initialTab = 0});

  final AppStore store;
  final int initialTab;

  @override
  State<AccountsDialog> createState() => _AccountsDialogState();
}

class _AccountsDialogState extends State<AccountsDialog> with SingleTickerProviderStateMixin {
  late final TabController _tabs = TabController(length: 2, vsync: this, initialIndex: widget.initialTab);
  List<Map<String, dynamic>> _web = const [];
  Map<String, bool> _busyAccounts = const {};
  Map<String, dynamic> _codex = const {};
  final _label = TextEditingController();
  final _url = TextEditingController();
  String _platform = 'open-webui';
  String? _loginId;
  String? _loginHint;
  String? _error;
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    _loadWeb();
    _loadCodex();
  }

  @override
  void dispose() {
    _tabs.dispose();
    _label.dispose();
    _url.dispose();
    super.dispose();
  }

  Future<void> _loadWeb() async {
    final api = widget.store.api;
    if (api == null) return;
    try {
      final data = await api.get('/web-accounts');
      final rows = _items(data);
      // 占用状态逐条问后端：它在 runtime 里，前端算不出来。
      final busy = <String, bool>{};
      await Future.wait(rows.map((row) async {
        final id = row['id']?.toString() ?? '';
        if (id.isEmpty) return;
        try {
          busy[id] = await api.webAccountBusy(id);
        } catch (_) {
          busy[id] = false;
        }
      }));
      if (!mounted) return;
      setState(() {
        _web = rows;
        _busyAccounts = busy;
      });
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    }
  }

  Future<void> _loadCodex() async {
    final api = widget.store.api;
    if (api == null) return;
    try {
      final data = await api.get('/codex/accounts', query: {'with_status': true}, timeout: const Duration(seconds: 70));
      if (!mounted) return;
      setState(() => _codex = (data as Map?)?.cast<String, dynamic>() ?? const {});
    } catch (error) {
      if (mounted) setState(() => _codex = {'ok': false, 'error': '$error'});
    }
  }

  Future<void> _createWeb() async {
    final api = widget.store.api;
    if (api == null || _busy) return;
    final label = _label.text.trim();
    final url = _url.text.trim();
    if (label.isEmpty || url.isEmpty) {
      setState(() => _error = '账号名称与 URL 不能为空');
      return;
    }
    setState(() => _busy = true);
    try {
      await api.post('/web-accounts', body: {'label': label, 'url': url, 'platform': _platform});
      _label.clear();
      _url.clear();
      await _loadWeb();
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _deleteWeb(Map<String, dynamic> account) async {
    final api = widget.store.api;
    if (api == null) return;
    final id = account['id']?.toString() ?? '';
    if (_busyAccounts[id] == true) {
      final confirmed = await showDialog<bool>(
        context: context,
        builder: (context) => AlertDialog(
          title: const Text('账号正在使用中', style: TextStyle(fontSize: 14)),
          content: Text(
            '“${account['label'] ?? ''}”正被某个会话占用。删除后该会话的 Web 能力会失效，且无法恢复。',
            style: const TextStyle(fontSize: 12),
          ),
          actions: [
            TextButton(onPressed: () => Navigator.of(context).pop(false), child: const Text('取消')),
            FilledButton(onPressed: () => Navigator.of(context).pop(true), child: const Text('仍然删除')),
          ],
        ),
      );
      if (confirmed != true) return;
    }
    try {
      await api.delete('/web-accounts/$id');
      await _loadWeb();
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    }
  }

  Future<void> _codexLogin() async {
    final api = widget.store.api;
    if (api == null || _busy) return;
    setState(() {
      _busy = true;
      _error = null;
      _loginHint = '正在启动设备码登录…';
    });
    try {
      final result = await api.post('/codex/accounts/login', query: {'device_code': true});
      final map = (result as Map?)?.cast<String, dynamic>() ?? const {};
      final raw = (map['raw'] as Map?)?.cast<String, dynamic>() ?? const {};
      if (!mounted) return;
      setState(() {
        _loginId = map['login_id']?.toString();
        final code = raw['user_code'] ?? raw['userCode'] ?? raw['verification_code'];
        final uri = raw['verification_uri'] ?? raw['verificationUri'] ?? raw['url'];
        _loginHint = [
          if (code != null) '设备码：$code',
          if (uri != null) '打开：$uri',
          '完成浏览器授权后点击“完成登录”',
        ].join('\n');
      });
    } catch (error) {
      if (mounted) setState(() => _loginHint = '登录启动失败：$error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _codexWait() async {
    final api = widget.store.api;
    final id = _loginId;
    if (api == null || id == null || _busy) return;
    setState(() {
      _busy = true;
      _loginHint = '等待授权完成…';
    });
    try {
      final result = await api.get('/codex/accounts/login/$id',
          query: {'timeout': 120}, timeout: const Duration(seconds: 140));
      if (!mounted) return;
      final map = (result as Map?)?.cast<String, dynamic>() ?? const {};
      setState(() {
        _loginHint = map['success'] == true ? '登录成功' : '登录未完成：${map['error'] ?? map.toString()}';
        _loginId = null;
      });
      await _loadCodex();
    } catch (error) {
      if (mounted) setState(() => _loginHint = '等待失败：$error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _codexLogout() async {
    final api = widget.store.api;
    if (api == null || _busy) return;
    setState(() => _busy = true);
    try {
      await api.post('/codex/accounts/logout');
      await _loadCodex();
      if (mounted) setState(() => _loginHint = '已退出 Codex 账号');
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  List<Map<String, dynamic>> _items(dynamic data) {
    final items = (data is Map ? data['items'] : null) as List? ?? const [];
    return items.whereType<Map>().map((e) => e.cast<String, dynamic>()).toList();
  }

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    return Dialog(
      child: SizedBox(
        width: 720,
        height: 540,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(20, 16, 12, 4),
              child: Row(
                children: [
                  Expanded(
                    child: Text('账号', style: TextStyle(fontSize: 15, fontWeight: FontWeight.w700, color: colors.text)),
                  ),
                  IconButton(onPressed: () => Navigator.of(context).pop(), icon: const Icon(Icons.close, size: 17)),
                ],
              ),
            ),
            TabBar(
              controller: _tabs,
              isScrollable: true,
              tabAlignment: TabAlignment.start,
              labelStyle: const TextStyle(fontSize: 11.5),
              tabs: const [Tab(text: 'Web 账号'), Tab(text: 'Codex 账号')],
            ),
            if (_error != null)
              Padding(
                padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 4),
                child: Text(_error!, style: TextStyle(fontSize: 11, color: colors.danger)),
              ),
            Expanded(
              child: TabBarView(
                controller: _tabs,
                children: [_webTab(colors), _codexTab(colors)],
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _webTab(AppColors colors) {
    return Row(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Expanded(
          child: Padding(
            padding: const EdgeInsets.fromLTRB(20, 10, 8, 16),
            child: _web.isEmpty
                ? Text('暂无 Web 账号', style: TextStyle(fontSize: 11, color: colors.text3))
                : ListView.builder(
                    itemCount: _web.length,
                    itemBuilder: (context, index) {
                      final account = _web[index];
                      return Padding(
                        padding: const EdgeInsets.only(bottom: 5),
                        child: SurfaceCard(
                          padding: const EdgeInsets.all(10),
                          child: Row(
                            children: [
                              Expanded(
                                child: Column(
                                  crossAxisAlignment: CrossAxisAlignment.start,
                                  children: [
                                    Text(account['label']?.toString() ?? '',
                                        style: TextStyle(fontSize: 11.5, fontWeight: FontWeight.w600, color: colors.text)),
                                    Text('${account['url'] ?? ''}',
                                        maxLines: 1, overflow: TextOverflow.ellipsis,
                                        style: TextStyle(fontSize: 9.5, color: colors.text3)),
                                  ],
                                ),
                              ),
                              Pill(label: account['platform']?.toString() ?? '', tone: Tone.idle),
                              if (_busyAccounts[account['id']?.toString() ?? ''] == true)
                                const Padding(
                                  padding: EdgeInsets.only(left: 6),
                                  child: Pill(label: '占用中', tone: Tone.warn),
                                ),
                              TextButton(onPressed: () => _deleteWeb(account), child: const Text('删除', style: TextStyle(fontSize: 10))),
                            ],
                          ),
                        ),
                      );
                    },
                  ),
          ),
        ),
        SizedBox(
          width: 280,
          child: Padding(
            padding: const EdgeInsets.fromLTRB(8, 10, 20, 16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Text('新增 Web 账号', style: TextStyle(fontSize: 10.5, fontWeight: FontWeight.w700, color: colors.text2)),
                const SizedBox(height: 6),
                TextField(
                  controller: _label,
                  decoration: const InputDecoration(labelText: '名称', isDense: true, border: OutlineInputBorder()),
                  style: const TextStyle(fontSize: 11),
                ),
                const SizedBox(height: 8),
                TextField(
                  controller: _url,
                  decoration: const InputDecoration(labelText: 'URL', isDense: true, border: OutlineInputBorder()),
                  style: const TextStyle(fontSize: 11),
                ),
                const SizedBox(height: 8),
                DropdownButtonFormField<String>(
                  initialValue: _platform,
                  decoration: const InputDecoration(labelText: '平台', isDense: true),
                  items: const [
                    DropdownMenuItem(value: 'open-webui', child: Text('open-webui', style: TextStyle(fontSize: 11))),
                    DropdownMenuItem(value: 'chatgpt', child: Text('chatgpt', style: TextStyle(fontSize: 11))),
                    DropdownMenuItem(value: 'custom', child: Text('custom', style: TextStyle(fontSize: 11))),
                  ],
                  onChanged: (value) => setState(() => _platform = value ?? 'open-webui'),
                ),
                const SizedBox(height: 10),
                FilledButton(onPressed: _busy ? null : _createWeb, child: const Text('新增账号')),
                const SizedBox(height: 8),
                Text('Web 会话使用独立浏览器 profile；账号删除不影响已有会话。',
                    style: TextStyle(fontSize: 9.5, color: colors.text3)),
              ],
            ),
          ),
        ),
      ],
    );
  }

  Widget _codexTab(AppColors colors) {
    final account = (_codex['account'] as Map?)?.cast<String, dynamic>() ?? const {};
    return ListView(
      padding: const EdgeInsets.all(20),
      children: [
        SurfaceCard(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  Pill(label: _codex['ok'] == true ? '已登录' : '未登录/不可用',
                      tone: _codex['ok'] == true ? Tone.live : Tone.warn),
                  const SizedBox(width: 8),
                  Expanded(
                    child: Text('${account['email'] ?? _codex['error'] ?? ''}',
                        maxLines: 1, overflow: TextOverflow.ellipsis,
                        style: TextStyle(fontSize: 11, color: colors.text2)),
                  ),
                  TextButton(onPressed: _busy ? null : _loadCodex,
                      child: const Text('刷新状态', style: TextStyle(fontSize: 10))),
                ],
              ),
              const SizedBox(height: 6),
              Text('CODEX_HOME：${_codex['codex_home'] ?? '-'}', style: TextStyle(fontSize: 10, color: colors.text3)),
              Text('home_mode：${_codex['home_mode'] ?? '-'}', style: TextStyle(fontSize: 10, color: colors.text3)),
              const SizedBox(height: 10),
              Wrap(spacing: 8, runSpacing: 8, children: [
                FilledButton(onPressed: _busy ? null : _codexLogin, child: const Text('设备码登录')),
                OutlinedButton(
                  onPressed: _busy || _loginId == null ? null : _codexWait,
                  child: const Text('完成登录'),
                ),
                OutlinedButton(onPressed: _busy ? null : _codexLogout, child: const Text('退出登录')),
              ]),
              if (_loginHint != null) ...[
                const SizedBox(height: 8),
                SelectableText(_loginHint!, style: TextStyle(fontSize: 10.5, color: colors.text2, height: 1.5)),
              ],
            ],
          ),
        ),
        const SizedBox(height: 10),
        SurfaceCard(
          child: Text(
            'Codex 账号由后端 CodexAccountController 管理，登录态与 CLI 共用同一 home；'
            '原生路线会话绑定占位模型，不会与 API 路线混用。',
            style: TextStyle(fontSize: 10.5, color: colors.text3, height: 1.5),
          ),
        ),
      ],
    );
  }
}