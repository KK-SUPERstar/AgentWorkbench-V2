import 'dart:convert';

import 'package:material_ui/material_ui.dart';

import '../../core/app_store.dart';
import '../../core/models.dart';
import '../dialogs/accounts_dialog.dart';
import '../dialogs/agent_dialog.dart';
import '../dialogs/model_dialog.dart';
import '../dialogs/system_diagnostics_dialog.dart';
import '../font_scaler.dart';
import '../theme.dart';
import '../widgets.dart';

/// Settings: appearance (persisted), runtime keys, harness guard policy, model
/// and account inventory, guard events and backend process controls.
class SettingsPage extends StatefulWidget {
  const SettingsPage({
    super.key,
    required this.store,
    required this.isDark,
    required this.onToggleTheme,
  });

  final AppStore store;
  final bool isDark;
  final VoidCallback onToggleTheme;

  @override
  State<SettingsPage> createState() => _SettingsPageState();
}

class _EngineValueDialog extends StatefulWidget {
  const _EngineValueDialog({required this.engine, required this.settingKey, required this.initial});

  final String engine;
  final String settingKey;
  final dynamic initial;

  @override
  State<_EngineValueDialog> createState() => _EngineValueDialogState();
}

class _EngineValueDialogState extends State<_EngineValueDialog> {
  late final TextEditingController _controller;

  @override
  void initState() {
    super.initState();
    _controller = TextEditingController(text: const JsonEncoder.withIndent('  ').convert(widget.initial));
  }

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: Text('编辑 ${widget.engine}.${widget.settingKey}', style: const TextStyle(fontSize: 14)),
      content: SizedBox(
        width: 460,
        child: TextField(
          controller: _controller,
          maxLines: 8,
          style: const TextStyle(fontSize: 11, fontFamily: 'monospace'),
          decoration: const InputDecoration(
            helperText: '按 JSON 解析；字符串要带引号，true/false 不带',
            border: OutlineInputBorder(),
          ),
        ),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.of(context).pop(), child: const Text('取消')),
        FilledButton(
          onPressed: () => Navigator.of(context).pop(_controller.text),
          child: const Text('保存'),
        ),
      ],
    );
  }
}

class _SettingsPageState extends State<SettingsPage> {
  List<ModelConfig> _models = const [];
  List<Map<String, dynamic>> _webAccounts = const [];
  Map<String, dynamic> _codex = const {};
  Map<String, dynamic> _settings = const {};
  Map<String, dynamic> _guard = const {};
  Map<String, dynamic> _engineSettings = const {};
  final _engineController = TextEditingController(text: 'guard');
  String _engine = 'guard';
  String? _engineError;
  bool _engineBusy = false;
  Map<String, dynamic> _tools = const {};
  List<Map<String, dynamic>> _guardEvents = const [];
  String? _error;
  bool _busy = false;
  bool _guardDirty = false;
  bool _bootLoaded = false;

  static const _runtimeKeys = [
    'project_id',
    'max_concurrent_inference',
    'memory_auto_record',
    'ui_scale',
    'sidebar_width',
    'inspector_width',
    'web_home_mode',
    'codex_home_mode',
  ];

  @override
  void initState() {
    super.initState();
    widget.store.addListener(_onStoreReady);
    _load();
  }

  @override
  void dispose() {
    widget.store.removeListener(_onStoreReady);
    _engineController.dispose();
    super.dispose();
  }

  void _onStoreReady() {
    if (_bootLoaded) return;
    if (widget.store.api == null) return;
    _load();
  }


  Future<void> _load() async {
    final api = widget.store.api;
    if (api == null) return;
    _bootLoaded = true;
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
      Map<String, dynamic> guard = const {};
      List<Map<String, dynamic>> guardEvents = const [];
      try {
        guard = await api.guardSettings();
        guardEvents = await api.guardEvents(limit: 30);
      } catch (_) {
        guard = const {};
      }
      Map<String, dynamic> tools = const {};
      try {
        tools = await api.harnessTools();
      } catch (_) {
        tools = const {};
      }
      if (!mounted) return;
      final modelRows = ((models as Map)['items'] as List? ?? const [])          .whereType<Map>()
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
        _guard = guard;
        _guardEvents = guardEvents;
        _tools = tools;
        _guardDirty = false;
        _error = null;
      });
      await _loadEngine(_engine);
    } catch (error) {
      if (!mounted) return;
      setState(() => _error = '$error');
    }
  }

  /// 引擎级设置是 `engine → {key: value}` 的自由结构，没有固定表单；
  /// 界面按实际返回的键逐条渲染，编辑时要求输入合法 JSON，避免把字符串
  /// 写进本来是数字/布尔的字段。
  Future<void> _loadEngine([String? engine]) async {
    final api = widget.store.api;
    if (api == null) return;
    final target = (engine ?? _engine).trim();
    if (target.isEmpty) return;
    setState(() {
      _engineBusy = true;
      _engineError = null;
    });
    try {
      final data = await api.get('/harness/settings/$target');
      if (!mounted) return;
      setState(() {
        _engine = target;
        _engineSettings = (data as Map?)?.cast<String, dynamic>() ?? const {};
      });
      if (_engineController.text != target) _engineController.text = target;
    } catch (error) {
      if (mounted) setState(() => _engineError = '$error');
    } finally {
      if (mounted) setState(() => _engineBusy = false);
    }
  }

  Future<void> _editEngineValue(String key, dynamic current) async {
    final api = widget.store.api;
    if (api == null) return;
    final raw = await showDialog<String>(
      context: context,
      builder: (context) => _EngineValueDialog(engine: _engine, settingKey: key, initial: current),
    );
    if (raw == null) return;
    dynamic parsed;
    try {
      parsed = jsonDecode(raw);
    } on FormatException catch (error) {
      if (mounted) setState(() => _engineError = '值不是合法 JSON：${error.message}');
      return;
    }
    setState(() => _engineBusy = true);
    try {
      await api.put('/harness/settings/$_engine', body: {'key': key, 'value': parsed});
      await _loadEngine(_engine);
    } catch (error) {
      if (mounted) setState(() => _engineError = '保存失败：$error');
    } finally {
      if (mounted) setState(() => _engineBusy = false);
    }
  }

  Future<void> _setSetting(String key, String value) async {    final api = widget.store.api;
    if (api == null) return;
    setState(() => _busy = true);
    try {
      await api.setSetting(key, value);
      await _load();
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _toggleTheme() async {
    widget.onToggleTheme();
    final next = (widget.isDark ? 'light' : 'dark');
    await _setSetting('theme', next);
  }

  Future<void> _saveGuard() async {
    final api = widget.store.api;
    if (api == null) return;
    setState(() => _busy = true);
    try {
      final updated = await api.updateGuardSettings(_guard);
      if (!mounted) return;
      setState(() {
        _guard = updated;
        _guardDirty = false;
      });
      await _load();
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _editSetting(String key, dynamic current) async {
    final controller = TextEditingController(text: current?.toString() ?? '');
    final value = await showDialog<String>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text('修改 $key', style: const TextStyle(fontSize: 14)),
        content: TextField(
          controller: controller,
          autofocus: true,
          decoration: const InputDecoration(isDense: true, border: OutlineInputBorder()),
          style: const TextStyle(fontSize: 11),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.of(context).pop(), child: const Text('取消')),
          FilledButton(
            onPressed: () => Navigator.of(context).pop(controller.text.trim()),
            child: const Text('保存'),
          ),
        ],
      ),
    );
    controller.dispose();
    if (value == null || value == (current?.toString() ?? '')) return;
    await _setSetting(key, value);
  }

  void _guardValue(String key, dynamic value) {
    setState(() {
      _guard = {..._guard, key: value};
      _guardDirty = true;
    });
  }

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    // 字号由 store 持有，改完必须立刻重画本页（滑块位置、百分比文字）。
    return ListenableBuilder(
      listenable: widget.store,
      builder: (context, _) => ListView(
      padding: const EdgeInsets.all(20),
      children: [
        const SectionHeader(title: '设置', subtitle: '主题、语言、运行时、守卫策略、账号与后端进程'),
        if (_error != null)
          Padding(
            padding: const EdgeInsets.only(top: 8),
            child: Row(
              children: [
                Expanded(child: Text(_error!, style: TextStyle(fontSize: 11, color: colors.danger))),
                TextButton(onPressed: () => setState(() => _error = null), child: const Text('关闭', style: TextStyle(fontSize: 10))),
              ],
            ),
          ),
        const SizedBox(height: 12),
        _card(colors, '外观', [
          Row(
            children: [
              Text('当前：${widget.isDark ? '深色' : '浅色'}', style: TextStyle(fontSize: 11, color: colors.text2)),
              const SizedBox(width: 12),
              OutlinedButton(onPressed: _busy ? null : _toggleTheme, child: const Text('切换主题', style: TextStyle(fontSize: 11))),
              const SizedBox(width: 8),
              Text('已写入 settings.theme', style: TextStyle(fontSize: 9.5, color: colors.text3)),
            ],
          ),
          const SizedBox(height: 8),
          Row(
            children: [
              Text('语言', style: TextStyle(fontSize: 11, color: colors.text2)),
              const SizedBox(width: 10),
              DropdownButton<String>(
                value: _localeValue,
                items: const [
                  DropdownMenuItem(value: 'system', child: Text('跟随系统', style: TextStyle(fontSize: 11))),
                  DropdownMenuItem(value: 'zh', child: Text('中文', style: TextStyle(fontSize: 11))),
                  DropdownMenuItem(value: 'en', child: Text('English', style: TextStyle(fontSize: 11))),
                ],
                onChanged: _busy ? null : (value) => _setSetting('language', value ?? 'system'),
              ),
            ],
          ),
          const SizedBox(height: 12),
          Row(
            children: [
              Text('全局字号', style: TextStyle(fontSize: 11, color: colors.text2)),
              const SizedBox(width: 10),
              Expanded(
                child: Slider(
                  value: widget.store.fontScale,
                  min: FontScalePresets.min,
                  max: FontScalePresets.max,
                  divisions: ((FontScalePresets.max - FontScalePresets.min) / FontScalePresets.step).round(),
                  label: FontScalePresets.label(widget.store.fontScale),
                  onChanged: (value) => widget.store.previewFontScale(value),
                  onChangeEnd: (value) => widget.store.setFontScale(value),
                ),
              ),
              SizedBox(
                width: 56,
                child: Text(
                  FontScalePresets.label(widget.store.fontScale),
                  textAlign: TextAlign.right,
                  style: TextStyle(fontSize: 10, color: colors.text3),
                ),
              ),
            ],
          ),
          Text(
            '影响全界面文字，缩放参与布局（换行/行高跟着变），不是整体拉伸。',
            style: TextStyle(fontSize: 9.5, color: colors.text3),
          ),
          const SizedBox(height: 4),
          Wrap(
            spacing: 6,
            children: [
              for (final preset in FontScalePresets.quick)
                OutlinedButton(
                  onPressed: () => widget.store.setFontScale(preset.value),
                  child: Text(preset.label, style: const TextStyle(fontSize: 10)),
                ),
            ],
          ),
          const SizedBox(height: 12),
          Row(
            children: [
              Text('等宽区域字号', style: TextStyle(fontSize: 11, color: colors.text2)),
              const SizedBox(width: 10),
              Expanded(
                child: Slider(
                  value: widget.store.monoFontScale,
                  min: FontScalePresets.min,
                  max: FontScalePresets.max,
                  divisions: ((FontScalePresets.max - FontScalePresets.min) / FontScalePresets.step).round(),
                  label: FontScalePresets.label(widget.store.monoFontScale),
                  onChanged: (value) => widget.store.previewMonoFontScale(value),
                  onChangeEnd: (value) => widget.store.setMonoFontScale(value),
                ),
              ),
              SizedBox(
                width: 56,
                child: Text(
                  FontScalePresets.label(widget.store.monoFontScale),
                  textAlign: TextAlign.right,
                  style: TextStyle(fontSize: 10, color: colors.text3),
                ),
              ),
            ],
          ),
          Text(
            '只管输入框与代码/日志等宽区域，独立于全局字号。',
            style: TextStyle(fontSize: 9.5, color: colors.text3),
          ),
        ]),
        const SizedBox(height: 10),
        _card(colors, 'Harness 守卫策略', [
          if (_guard.isEmpty)
            Text('守卫设置不可用', style: TextStyle(fontSize: 10.5, color: colors.text3))
          else ...[
            _guardSwitch(colors, 'enabled', '启用守卫'),
            _guardSwitch(colors, 'checkpoints_enabled', '启用检查点'),
            _guardNumber(colors, 'max_steps', '最大步数'),
            _guardNumber(colors, 'repeat_tool_threshold', '重复工具阈值'),
            _guardNumber(colors, 'no_progress_turns', '无进展 Turn 数'),
            _guardNumber(colors, 'repeat_window', '重复窗口'),
            const SizedBox(height: 6),
            Row(
              children: [
                FilledButton(
                  onPressed: _busy || !_guardDirty ? null : _saveGuard,
                  child: const Text('保存守卫设置', style: TextStyle(fontSize: 11)),
                ),
                if (_guardDirty) ...[
                  const SizedBox(width: 8),
                  Text('未保存', style: TextStyle(fontSize: 10, color: colors.warning)),
                ],
              ],
            ),
          ],
        ]),
        const SizedBox(height: 10),
        _card(colors, '工具能力（已登记 / 可执行）', _toolCapabilityRows(colors)),
        const SizedBox(height: 10),
        _card(colors, '引擎设置', _engineRows(colors)),
        const SizedBox(height: 10),
        _card(colors, '守卫事件', [
          if (_guardEvents.isEmpty)
            Text('暂无守卫事件', style: TextStyle(fontSize: 10.5, color: colors.text3))
          else
            for (final event in _guardEvents.take(10))
              Padding(
                padding: const EdgeInsets.only(bottom: 3),
                child: Row(
                  children: [
                    Pill(label: event['kind']?.toString() ?? 'event', tone: Tone.warn),
                    const SizedBox(width: 6),
                    Expanded(
                      child: Text(
                        '${event['session_id'] ?? ''} · ${event['detail'] ?? event['reason'] ?? ''}',
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: TextStyle(fontSize: 10, color: colors.text3),
                      ),
                    ),
                    Text(relativeTime(event['created_at']?.toString()), style: TextStyle(fontSize: 9, color: colors.text3)),
                  ],
                ),
              ),
        ]),
        const SizedBox(height: 10),
        _card(colors, '运行时设置', [
          if (_settings.isEmpty)
            Text('读取中…', style: TextStyle(fontSize: 10.5, color: colors.text3))
          else
            for (final key in [..._runtimeKeys, 'theme', 'language'])
              Padding(
                padding: const EdgeInsets.only(bottom: 3),
                child: Row(
                  children: [
                    SizedBox(width: 180, child: Text(key, style: TextStyle(fontSize: 10.5, color: colors.text2))),
                    Expanded(
                      child: Text('${_settings[key] ?? '—'}',
                          style: TextStyle(fontSize: 10.5, color: colors.text3),
                          maxLines: 1, overflow: TextOverflow.ellipsis),
                    ),
                    TextButton(
                      onPressed: _busy ? null : () => _editSetting(key, _settings[key]),
                      child: const Text('修改', style: TextStyle(fontSize: 10)),
                    ),
                  ],
                ),
              ),
        ]),
        const SizedBox(height: 10),
        _card(colors, '模型配置', [
          Row(
            children: [
              Expanded(child: Text('${_models.length} 个模型', style: TextStyle(fontSize: 11, color: colors.text2))),
              TextButton(
                onPressed: () => showDialog<void>(
                  context: context,
                  builder: (context) => ModelManagerDialog(store: widget.store),
                ),
                child: const Text('管理模型', style: TextStyle(fontSize: 10)),
              ),
              TextButton(
                onPressed: () => showDialog<void>(
                  context: context,
                  builder: (context) => AgentManagerDialog(store: widget.store),
                ),
                child: const Text('Agent 库', style: TextStyle(fontSize: 10)),
              ),
            ],
          ),
          const SizedBox(height: 6),
          if (_models.isEmpty)
            Text('暂无模型，先添加模型后会话与监督器才能运行', style: TextStyle(fontSize: 10.5, color: colors.text3))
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
        ]),
        const SizedBox(height: 10),
        _card(colors, '账号', [
          Wrap(spacing: 6, children: [
            OutlinedButton(
              onPressed: () => showDialog<void>(
                context: context,
                builder: (context) => AccountsDialog(store: widget.store, initialTab: 0),
              ),
              child: const Text('管理 Web 账号', style: TextStyle(fontSize: 10)),
            ),
            OutlinedButton(
              onPressed: () => showDialog<void>(
                context: context,
                builder: (context) => AccountsDialog(store: widget.store, initialTab: 1),
              ),
              child: const Text('Codex 账号', style: TextStyle(fontSize: 10)),
            ),
          ]),
          const SizedBox(height: 6),
          Text('Web 账号：${_webAccounts.length} 个', style: TextStyle(fontSize: 11, color: colors.text2)),
          Text(
            'Codex：${_codex['ok'] == true ? '已登录 ${_codex['account']?['email'] ?? ''}' : (_codex['error'] ?? '未登录/不可用')}',
            style: TextStyle(fontSize: 11, color: colors.text2),
          ),
          Text('CODEX_HOME：${_codex['codex_home'] ?? '-'}', style: TextStyle(fontSize: 10, color: colors.text3)),
        ]),
        const SizedBox(height: 10),
        _card(colors, '后端进程', [
          Text('状态：${widget.store.backendStatus.name}', style: TextStyle(fontSize: 11, color: colors.text2)),
          Text('PID：${widget.store.supervisor.backendPid ?? '-'}', style: TextStyle(fontSize: 11, color: colors.text2)),
          Text('端口：${widget.store.supervisor.port}', style: TextStyle(fontSize: 11, color: colors.text2)),
          Text('stderr 缓存：${widget.store.supervisor.stderrTail.length} 条', style: TextStyle(fontSize: 10, color: colors.text3)),
          const SizedBox(height: 8),
          Row(
            children: [
              OutlinedButton(
                onPressed: () => widget.store.restartBackend(),
                child: const Text('重启后端', style: TextStyle(fontSize: 11)),
              ),
              const SizedBox(width: 8),
              OutlinedButton(
                onPressed: () => showSystemDiagnostics(context, store: widget.store),
                child: const Text('系统诊断', style: TextStyle(fontSize: 11)),
              ),
            ],
          ),
        ]),
      ],
      ),
    );
  }

  String get _localeValue {
    final value = _settings['language']?.toString();
    if (value == 'zh' || value == 'en') return value!;
    return 'system';
  }

  /// Capability matrix: registered is not the same as runnable. Local tools are
  /// always executable; external sources carry their own flag and boundary.
  List<Widget> _engineRows(AppColors colors) {
    final entries = _engineSettings.entries.toList()..sort((a, b) => a.key.compareTo(b.key));
    return [
      Row(
        children: [
          SizedBox(
            width: 180,
            child: TextField(
              controller: _engineController,
              decoration: const InputDecoration(
                labelText: 'engine',
                isDense: true,
                border: OutlineInputBorder(),
              ),
              style: const TextStyle(fontSize: 11),
              onSubmitted: (value) => _loadEngine(value.trim()),
            ),
          ),
          const SizedBox(width: 8),
          FilledButton(
            onPressed: _engineBusy ? null : () => _loadEngine(),
            child: const Text('读取', style: TextStyle(fontSize: 10.5)),
          ),
          const SizedBox(width: 8),
          if (_engineBusy) const SizedBox(width: 14, height: 14, child: CircularProgressIndicator(strokeWidth: 2)),
          const Spacer(),
          Text('${entries.length} 个键', style: TextStyle(fontSize: 10, color: colors.text3)),
        ],
      ),
      if (_engineError != null)
        Padding(
          padding: const EdgeInsets.only(top: 6),
          child: Row(
            children: [
              Expanded(child: Text(_engineError!, style: TextStyle(fontSize: 10.5, color: colors.danger))),
              TextButton(onPressed: () => setState(() => _engineError = null), child: const Text('关闭', style: TextStyle(fontSize: 10))),
            ],
          ),
        ),
      const SizedBox(height: 6),
      if (entries.isEmpty)
        Text(
          '该引擎没有已保存的设置。这里显示的是后端真实存储，不预填默认值。',
          style: TextStyle(fontSize: 10.5, height: 1.5, color: colors.text3),
        )
      else
        for (final entry in entries)
          Padding(
            padding: const EdgeInsets.symmetric(vertical: 2),
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                SizedBox(
                  width: 160,
                  child: Text(
                    entry.key,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(fontSize: 10.5, fontWeight: FontWeight.w600, color: colors.text2),
                  ),
                ),
                Expanded(
                  child: Text(
                    _shortJson(entry.value),
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(fontSize: 10, color: colors.text3),
                  ),
                ),
                TextButton(
                  onPressed: _engineBusy ? null : () => _editEngineValue(entry.key, entry.value),
                  child: const Text('编辑', style: TextStyle(fontSize: 10)),
                ),
              ],
            ),
          ),
    ];
  }

  static String _shortJson(dynamic value) {
    final text = const JsonEncoder.withIndent('  ').convert(value).replaceAll('\n', ' ');
    return text.length > 160 ? '${text.substring(0, 160)}…' : text;
  }

  List<Widget> _toolCapabilityRows(AppColors colors) {
    if (_tools.isEmpty) {
      return [Text('工具能力不可用（后端未暴露 /harness/tools）', style: TextStyle(fontSize: 10.5, color: colors.text3))];
    }
    final items = (_tools['items'] as List? ?? const [])
        .whereType<Map>()
        .map((e) => e.cast<String, dynamic>())
        .toList();
    final sources = (_tools['sources'] as List? ?? const [])
        .whereType<Map>()
        .map((e) => e.cast<String, dynamic>())
        .toList();
    final counts = (_tools['counts'] as Map?)?.cast<String, dynamic>() ?? const <String, dynamic>{};
    return [
      Text(
        '已登记 ${counts['registered'] ?? items.length} · 可执行 ${counts['executable'] ?? 0}'
        ' · 来源 ${counts['sources'] ?? sources.length}（不可用 ${counts['unavailable_sources'] ?? 0}）',
        style: TextStyle(fontSize: 10.5, color: colors.text2),
      ),
      const SizedBox(height: 6),
      for (final tool in items)
        Padding(
          padding: const EdgeInsets.only(bottom: 3),
          child: Row(
            children: [
              SizedBox(
                width: 150,
                child: Text(tool['name']?.toString() ?? '',
                    maxLines: 1, overflow: TextOverflow.ellipsis,
                    style: TextStyle(fontSize: 10.5, color: colors.text)),
              ),
              SizedBox(
                width: 110,
                child: Text(tool['capability']?.toString() ?? '—',
                    style: TextStyle(fontSize: 10, color: colors.text3)),
              ),
              SizedBox(
                width: 70,
                child: Text('权限 ${tool['permission'] ?? '—'}',
                    style: TextStyle(fontSize: 9.5, color: colors.text3)),
              ),
              if (tool['side_effect'] == true)
                const Pill(label: '有副作用', tone: Tone.warn),
              const Spacer(),
              Pill(
                label: tool['executable'] == true ? '可执行' : '仅登记',
                tone: tool['executable'] == true ? Tone.live : Tone.idle,
              ),
            ],
          ),
        ),
      const SizedBox(height: 4),
      Text('外部来源（登记 ≠ 可执行）', style: TextStyle(fontSize: 10, color: colors.text3)),
      const SizedBox(height: 4),
      for (final source in sources)
        Padding(
          padding: const EdgeInsets.only(bottom: 5),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  Expanded(
                    child: Text(
                      '${source['name']} · ${source['kind']}${(source['transport'] ?? '') == '' ? '' : ' / ${source['transport']}'}',
                      maxLines: 1, overflow: TextOverflow.ellipsis,
                      style: TextStyle(fontSize: 10.5, color: colors.text),
                    ),
                  ),
                  Pill(
                    label: source['executable'] == true ? '可执行' : '仅登记',
                    tone: source['executable'] == true ? Tone.live : Tone.warn,
                  ),
                ],
              ),
              if ('${source['boundary'] ?? ''}'.isNotEmpty)
                Text(source['boundary'].toString(),
                    style: TextStyle(fontSize: 9.5, color: colors.text3)),
              if ('${source['note'] ?? ''}'.isNotEmpty)
                Text(source['note'].toString(),
                    style: TextStyle(fontSize: 9.5, color: colors.text3)),
            ],
          ),
        ),
    ];
  }

  Widget _card(AppColors colors, String title, List<Widget> children) {    return SurfaceCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(title, style: TextStyle(fontSize: 12, fontWeight: FontWeight.w700, color: colors.text)),
          const SizedBox(height: 8),
          ...children,
        ],
      ),
    );
  }

  Widget _guardSwitch(AppColors colors, String key, String label) {
    return Row(
      children: [
        SizedBox(width: 180, child: Text(label, style: TextStyle(fontSize: 10.5, color: colors.text2))),
        Switch(
          value: _guard[key] == true,
          onChanged: _busy ? null : (value) => _guardValue(key, value),
        ),
      ],
    );
  }

  Widget _guardNumber(AppColors colors, String key, String label) {
    final value = _guard[key];
    return Padding(
      padding: const EdgeInsets.only(bottom: 2),
      child: Row(
        children: [
          SizedBox(width: 180, child: Text(label, style: TextStyle(fontSize: 10.5, color: colors.text2))),
          SizedBox(
            width: 100,
            child: TextFormField(
              initialValue: value?.toString() ?? '',
              keyboardType: TextInputType.number,
              style: const TextStyle(fontSize: 11),
              decoration: const InputDecoration(isDense: true, border: OutlineInputBorder()),
              onChanged: (text) {
                final parsed = int.tryParse(text.trim());
                if (parsed != null) _guardValue(key, parsed);
              },
            ),
          ),
        ],
      ),
    );
  }
}