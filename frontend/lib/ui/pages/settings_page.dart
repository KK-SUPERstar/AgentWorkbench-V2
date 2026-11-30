import 'package:flutter/material.dart';

import '../../core/app_store.dart';
import '../../core/models.dart';
import '../theme.dart';
import '../widgets.dart';

class SettingsPage extends StatefulWidget {
  const SettingsPage({super.key, required this.store, required this.isDark, required this.onToggleTheme});

  final AppStore store;
  final bool isDark;
  final VoidCallback onToggleTheme;

  @override
  State<SettingsPage> createState() => _SettingsPageState();
}

class _SettingsPageState extends State<SettingsPage> {
  List<ModelConfig> _models = const [];
  List<Map<String, dynamic>> _webAccounts = const [];
  Map<String, dynamic> _codex = const {};
  Map<String, dynamic> _settings = const {};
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
      final models = await api.get('/models');
      final web = await api.get('/web-accounts');
      final settings = await api.get('/settings');
      Map<String, dynamic> codex = const {};
      try {
        codex = (await api.get('/codex/accounts', query: {'with_status': false})) as Map<String, dynamic>;
      } catch (_) {
        codex = const {'ok': false, 'error': 'Codex 状态不可用'};
      }
      if (!mounted) return;
      final modelRows = ((models as Map)['items'] as List? ?? const [])
          .whereType<Map>()
          .map((e) => ModelConfig.fromJson(e.cast<String, dynamic>()))
          .toList();
      final webRows = ((web as Map)['items'] as List? ?? const [])
          .whereType<Map>()
          .map((e) => e.cast<String, dynamic>())
          .toList();
      setState(() {
        _models = modelRows;
        _webAccounts = webRows;
        _codex = (codex as Map?)?.cast<String, dynamic>() ?? const {};
        _settings = (settings as Map?)?.cast<String, dynamic>() ?? const {};
        _error = null;
      });
    } catch (error) {
      if (!mounted) return;
      setState(() => _error = '$error');
    }
  }

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    return ListView(
      padding: const EdgeInsets.all(20),
      children: [
        SectionHeader(title: '设置', subtitle: '主题、模型、账号与运行时'),
        if (_error != null) Padding(
          padding: const EdgeInsets.only(top: 8),
          child: Text(_error!, style: TextStyle(fontSize: 11, color: colors.danger)),
        ),
        const SizedBox(height: 12),
        SurfaceCard(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text('外观', style: TextStyle(fontSize: 12, fontWeight: FontWeight.w700, color: colors.text)),
              const SizedBox(height: 6),
              Row(
                children: [
                  Text('当前：${widget.isDark ? '深色' : '浅色'}', style: TextStyle(fontSize: 11, color: colors.text2)),
                  const SizedBox(width: 12),
                  OutlinedButton(onPressed: widget.onToggleTheme, child: const Text('切换主题', style: TextStyle(fontSize: 11))),
                ],
              ),
            ],
          ),
        ),
        const SizedBox(height: 10),
        SurfaceCard(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  Text('模型配置', style: TextStyle(fontSize: 12, fontWeight: FontWeight.w700, color: colors.text)),
                  const Spacer(),
                  Text('${_models.length} 个', style: TextStyle(fontSize: 10, color: colors.text3)),
                ],
              ),
              const SizedBox(height: 6),
              if (_models.isEmpty)
                Text('暂无模型，请在 S5 的模型管理中添加（API Key 由后端 DPAPI 加密保存）',
                    style: TextStyle(fontSize: 10.5, color: colors.text3))
              else
                for (final model in _models)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 4),
                    child: Row(
                      children: [
                        Expanded(
                          child: Text('${model.displayName} · ${model.modelId}',
                              maxLines: 1, overflow: TextOverflow.ellipsis, style: TextStyle(fontSize: 11, color: colors.text)),
                        ),
                        Pill(label: model.provider, tone: Tone.idle),
                        const SizedBox(width: 6),
                        Pill(label: model.enabled ? '启用' : '停用', tone: model.enabled ? Tone.live : Tone.idle),
                      ],
                    ),
                  ),
            ],
          ),
        ),
        const SizedBox(height: 10),
        SurfaceCard(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text('账号', style: TextStyle(fontSize: 12, fontWeight: FontWeight.w700, color: colors.text)),
              const SizedBox(height: 6),
              Text('Web 账号：${_webAccounts.length} 个', style: TextStyle(fontSize: 11, color: colors.text2)),
              Text('Codex：${_codex['ok'] == true ? '已登录 ${_codex['account']?['email'] ?? ''}' : (_codex['error'] ?? '未登录/不可用')}',
                  style: TextStyle(fontSize: 11, color: colors.text2)),
              Text('CODEX_HOME：${_codex['codex_home'] ?? '-'}', style: TextStyle(fontSize: 10, color: colors.text3)),
            ],
          ),
        ),
        const SizedBox(height: 10),
        SurfaceCard(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text('运行时设置', style: TextStyle(fontSize: 12, fontWeight: FontWeight.w700, color: colors.text)),
              const SizedBox(height: 6),
              for (final entry in _settings.entries)
                Padding(
                  padding: const EdgeInsets.only(bottom: 3),
                  child: Text('${entry.key} = ${entry.value}', style: TextStyle(fontSize: 10.5, color: colors.text2)),
                ),
              if (_settings.isEmpty) Text('读取中…', style: TextStyle(fontSize: 10.5, color: colors.text3)),
            ],
          ),
        ),
        const SizedBox(height: 10),
        SurfaceCard(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text('后端进程', style: TextStyle(fontSize: 12, fontWeight: FontWeight.w700, color: colors.text)),
              const SizedBox(height: 6),
              Text('状态：${widget.store.backendStatus.name}', style: TextStyle(fontSize: 11, color: colors.text2)),
              Text('PID：${widget.store.supervisor.backendPid ?? '-'}', style: TextStyle(fontSize: 11, color: colors.text2)),
              Text('端口：${widget.store.supervisor.port}', style: TextStyle(fontSize: 11, color: colors.text2)),
              Text('日志：${widget.store.supervisor.stderrTail.length} 条 stderr 缓存', style: TextStyle(fontSize: 10, color: colors.text3)),
              const SizedBox(height: 8),
              OutlinedButton(
                onPressed: () => widget.store.restartBackend(),
                child: const Text('重启后端', style: TextStyle(fontSize: 11)),
              ),
            ],
          ),
        ),
      ],
    );
  }
}