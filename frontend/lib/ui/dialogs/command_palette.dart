import 'package:material_ui/material_ui.dart';

import '../../core/app_store.dart';
import '../theme.dart';

/// Command palette (legacy `dialogs_v2.py#CommandPalette`): fuzzy filter over
/// pages, session jumps and the most-used dialogs; Enter runs the first hit.
class CommandPalette extends StatefulWidget {
  const CommandPalette({super.key, required this.store, this.onAction});

  final AppStore store;

  /// Called with the chosen action id; the shell decides what to open so the
  /// palette stays free of dialog wiring.
  final void Function(String action, String? sessionId)? onAction;

  @override
  State<CommandPalette> createState() => _CommandPaletteState();
}

class _CommandPaletteState extends State<CommandPalette> {
  final _controller = TextEditingController();
  String _query = '';
  int _index = 0;

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  List<_PaletteEntry> get _entries {
    final store = widget.store;
    final entries = <_PaletteEntry>[
      for (var i = 0; i < 6; i++)
        _PaletteEntry('page:$i', store.t('页面 · ${_pageTitles[i]}', _pageTitlesEn[i]), Icons.tab_unselected_outlined, null),
      _PaletteEntry('new_session', store.t('新建会话', 'New session'), Icons.add_circle_outline, null),
      _PaletteEntry('models', store.t('模型管理', 'Models'), Icons.memory_outlined, null),
      _PaletteEntry('agents', store.t('Agent 配置库', 'Agent library'), Icons.badge_outlined, null),
      _PaletteEntry('accounts', store.t('Web / Codex 账号', 'Web / Codex accounts'), Icons.key_outlined, null),
      _PaletteEntry('toggle_inspector', store.t('切换 Inspector', 'Toggle inspector'), Icons.view_sidebar_outlined, null),
      for (final session in store.sessions)
        _PaletteEntry('session:${session.id}', session.name, Icons.forum_outlined, session.id),
    ];
    final query = _query.trim().toLowerCase();
    if (query.isEmpty) return entries;
    return entries.where((entry) => entry.label.toLowerCase().contains(query)).toList();
  }

  void _run(_PaletteEntry entry) {
    Navigator.of(context).pop();
    widget.onAction?.call(entry.action, entry.sessionId);
  }

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    final entries = _entries;
    final selected = entries.isEmpty ? 0 : _index.clamp(0, entries.length - 1);
    return Dialog(
      backgroundColor: colors.surface,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12), side: BorderSide(color: colors.line)),
      child: SizedBox(
        width: 520,
        height: 420,
        child: Column(
          children: [
            Padding(
              padding: const EdgeInsets.all(12),
              child: TextField(
                controller: _controller,
                autofocus: true,
                onChanged: (value) => setState(() {
                  _query = value;
                  _index = 0;
                }),
                onSubmitted: (_) {
                  if (entries.isNotEmpty) _run(entries[selected]);
                },
                style: TextStyle(fontSize: 13, color: colors.text),
                decoration: InputDecoration(
                  hintText: widget.store.t('搜索会话、页面或命令…', 'Search sessions, pages or commands…'),
                  prefixIcon: Icon(Icons.search, size: 16, color: colors.text3),
                  isDense: true,
                ),
              ),
            ),
            Divider(height: 1, color: colors.lineSoft),
            Expanded(
              child: entries.isEmpty
                  ? Center(
                      child: Text(
                        widget.store.t('没有匹配项', 'No matches'),
                        style: TextStyle(fontSize: 12, color: colors.text3),
                      ),
                    )
                  : ListView.builder(
                      itemCount: entries.length,
                      itemBuilder: (context, index) {
                        final entry = entries[index];
                        final active = index == selected;
                        return InkWell(
                          onTap: () => _run(entry),
                          child: Container(
                            padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 9),
                            color: active ? colors.surface2 : Colors.transparent,
                            child: Row(
                              children: [
                                Icon(entry.icon, size: 15, color: colors.text2),
                                const SizedBox(width: 10),
                                Expanded(
                                  child: Text(
                                    entry.label,
                                    maxLines: 1,
                                    overflow: TextOverflow.ellipsis,
                                    style: TextStyle(fontSize: 12, color: colors.text),
                                  ),
                                ),
                                if (entry.sessionId != null)
                                  Text(
                                    widget.store.t('会话', 'session'),
                                    style: TextStyle(fontSize: 9, color: colors.text3),
                                  ),
                              ],
                            ),
                          ),
                        );
                      },
                    ),
            ),
            Padding(
              padding: const EdgeInsets.all(10),
              child: Row(
                children: [
                  Text(
                    widget.store.t('回车执行 · Esc 关闭', 'Enter to run · Esc to close'),
                    style: TextStyle(fontSize: 9.5, color: colors.text3),
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _PaletteEntry {
  const _PaletteEntry(this.action, this.label, this.icon, this.sessionId);

  final String action;
  final String label;
  final IconData icon;
  final String? sessionId;
}

const _pageTitles = ['工作台', '拓扑', '任务', '监督', '记忆中心', '设置'];
const _pageTitlesEn = ['Workbench', 'Topology', 'Tasks', 'Supervision', 'Memory', 'Settings'];