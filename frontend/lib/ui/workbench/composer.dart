import 'package:material_ui/material_ui.dart';
import 'package:flutter/services.dart';

import '../../core/models.dart';
import '../font_scaler.dart';
import '../theme.dart';
import '../widgets.dart';

/// Composer with the Qt parity controls: send/stop, workspace, permissions and
/// memory entry points.
class Composer extends StatefulWidget {
  const Composer({
    super.key,
    required this.session,
    required this.permissions,
    required this.memoryAuthorized,
    required this.running,
    required this.onSend,
    required this.onStop,
    required this.onPermission,
    required this.onWorkspace,
    required this.onMemoryGrant,
    required this.onOpenMemoryCenter,
    required this.onMemorySettings,
  });

  final SessionModel? session;
  final Map<String, bool> permissions;
  final bool memoryAuthorized;
  final bool running;
  final void Function(String text) onSend;
  final VoidCallback onStop;
  final void Function(String permission, bool grant) onPermission;
  final void Function(String? path) onWorkspace;
  final void Function(String permission, String mode, int? ttlSeconds) onMemoryGrant;
  final VoidCallback onOpenMemoryCenter;
  final VoidCallback onMemorySettings;

  @override
  State<Composer> createState() => _ComposerState();
}

class _ComposerState extends State<Composer> {
  final _controller = TextEditingController();
  final _focus = FocusNode();
  bool _sending = false;

  @override
  void dispose() {
    _controller.dispose();
    _focus.dispose();
    super.dispose();
  }

  void _submit() {
    final text = _controller.text.trim();
    if (text.isEmpty || widget.session == null) return;
    _controller.clear();
    _sending = true;
    widget.onSend(text);
    Future<void>.delayed(const Duration(milliseconds: 600), () {
      if (mounted) setState(() => _sending = false);
    });
  }

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    final session = widget.session;
    final readonly = session == null;
    return Container(
      padding: const EdgeInsets.fromLTRB(20, 6, 20, 10),
      child: Column(
        children: [
          Container(
            decoration: BoxDecoration(
              color: colors.surface,
              borderRadius: BorderRadius.circular(10),
              border: Border.all(color: colors.lineSoft),
            ),
            padding: const EdgeInsets.fromLTRB(10, 6, 8, 6),
            child: Column(
              children: [
                Row(
                  crossAxisAlignment: CrossAxisAlignment.end,
                  children: [
                    Expanded(
                      child: Shortcuts(
                        shortcuts: const {
                          SingleActivator(LogicalKeyboardKey.enter): _SendIntent(),
                        },
                        child: Actions(
                          actions: {
                            _SendIntent: CallbackAction<_SendIntent>(
                              onInvoke: (_) {
                                _submit();
                                return null;
                              },
                            ),
                          },
                          child: MonoScope(
                            child: TextField(
                              controller: _controller,
                              focusNode: _focus,
                              enabled: !readonly,
                              minLines: 1,
                              maxLines: 6,
                              style: TextStyle(fontSize: 12.5, color: colors.text),
                              decoration: InputDecoration(
                                hintText: readonly
                                    ? '请选择会话'
                                    : (session.workspacePath == null
                                        ? '输入消息（本地工具需先绑定工作目录）'
                                        : '输入消息 · Enter 发送，Shift+Enter 换行'),
                                border: InputBorder.none,
                                filled: false,
                                isDense: true,
                                contentPadding: const EdgeInsets.symmetric(vertical: 8),
                              ),
                            ),
                          ),
                        ),
                      ),
                    ),
                    const SizedBox(width: 8),
                    if (widget.running)
                      OutlinedButton(
                        onPressed: widget.onStop,
                        style: OutlinedButton.styleFrom(
                          minimumSize: const Size(0, 32),
                          padding: const EdgeInsets.symmetric(horizontal: 10),
                        ),
                        child: const Text('停止', style: TextStyle(fontSize: 11)),
                      )
                    else
                      FilledButton(
                        onPressed: (readonly || _sending) ? null : _submit,
                        style: FilledButton.styleFrom(
                          minimumSize: const Size(0, 32),
                          padding: const EdgeInsets.symmetric(horizontal: 14),
                        ),
                        child: Text(_sending ? '发送中…' : '发送', style: const TextStyle(fontSize: 11)),
                      ),
                  ],
                ),
                const Divider(height: 10, thickness: 0.5),
                Row(
                  children: [
                    _chip(
                      context,
                      icon: Icons.folder_outlined,
                      label: session?.workspacePath?.split('\\').last ?? '未绑定目录',
                      tone: session?.workspacePath == null ? Tone.warn : Tone.idle,
                      onTap: () => _workspaceDialog(context),
                    ),
                    const SizedBox(width: 6),
                    _permissionChip(context),
                    const SizedBox(width: 6),
                    _memoryChip(context),
                    const Spacer(),
                    Text('Enter 发送 · Shift+Enter 换行',
                        style: TextStyle(fontSize: 9, color: colors.text3)),
                  ],
                ),
              ],
            ),
          ),
          const SizedBox(height: 4),
          Text('本地工具在绑定工作目录内执行 · 权限变更会写入安全审计日志',
              style: TextStyle(fontSize: 9, color: colors.text3)),
        ],
      ),
    );
  }

  Widget _chip(BuildContext context, {required IconData icon, required String label, required Tone tone, required VoidCallback onTap}) {
    final colors = Palette.of(context);
    final color = switch (tone) {
      Tone.warn => colors.warning,
      Tone.live => colors.success,
      Tone.error => colors.danger,
      Tone.brand => colors.primary,
      Tone.idle => colors.text3,
    };
    return InkWell(
      onTap: onTap,
      borderRadius: BorderRadius.circular(6),
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 4),
        decoration: BoxDecoration(
          color: colors.surface2,
          borderRadius: BorderRadius.circular(6),
          border: Border.all(color: colors.lineSoft),
        ),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(icon, size: 12, color: color),
            const SizedBox(width: 4),
            ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 180),
              child: Text(label, overflow: TextOverflow.ellipsis, style: TextStyle(fontSize: 10, color: colors.text2)),
            ),
          ],
        ),
      ),
    );
  }

  Widget _permissionChip(BuildContext context) {
    final colors = Palette.of(context);
    final write = widget.permissions['write'] == true;
    final terminal = widget.permissions['terminal'] == true;
    final label = write || terminal
        ? [
            if (write) '写入',
            if (terminal) '终端',
          ].join('+')
        : '只读';
    return PopupMenuButton<String>(
      tooltip: '权限',
      onSelected: (value) {
        switch (value) {
          case 'write':
            widget.onPermission('write', !write);
          case 'terminal':
            widget.onPermission('terminal', !terminal);
        }
      },
      itemBuilder: (context) => [
        PopupMenuItem(
          value: 'write',
          child: Text(write ? '关闭写入权限' : '开启写入权限', style: TextStyle(fontSize: 12, color: colors.text)),
        ),
        PopupMenuItem(
          value: 'terminal',
          child: Text(terminal ? '关闭终端权限' : '开启终端权限', style: TextStyle(fontSize: 12, color: colors.text)),
        ),
      ],
      child: _chip(context, icon: Icons.lock_outline, label: label, tone: write || terminal ? Tone.warn : Tone.idle, onTap: () {}),
    );
  }

  Widget _memoryChip(BuildContext context) {
    final colors = Palette.of(context);
    return PopupMenuButton<String>(
      tooltip: '记忆',
      onSelected: (value) {
        switch (value) {
          case 'read_once':
            widget.onMemoryGrant('read', 'once', null);
          case 'read_timed':
            widget.onMemoryGrant('read', 'timed', 900);
          case 'read_persistent':
            widget.onMemoryGrant('read', 'persistent', null);
          case 'open':
            widget.onOpenMemoryCenter();
          case 'settings':
            widget.onMemorySettings();
        }
      },
      itemBuilder: (context) => [
        PopupMenuItem(value: 'read_once', child: Text('授予读取（本次）', style: TextStyle(fontSize: 12, color: colors.text))),
        PopupMenuItem(value: 'read_timed', child: Text('授予读取（15 分钟）', style: TextStyle(fontSize: 12, color: colors.text))),
        PopupMenuItem(value: 'read_persistent', child: Text('授予读取（长期）', style: TextStyle(fontSize: 12, color: colors.text))),
        const PopupMenuDivider(),
        PopupMenuItem(value: 'open', child: Text('打开记忆中心', style: TextStyle(fontSize: 12, color: colors.text))),
        PopupMenuItem(value: 'settings', child: Text('记忆设置', style: TextStyle(fontSize: 12, color: colors.text))),
      ],
      child: _chip(
        context,
        icon: Icons.psychology_outlined,
        label: widget.memoryAuthorized ? '记忆可读' : '记忆未授权',
        tone: widget.memoryAuthorized ? Tone.live : Tone.idle,
        onTap: () {},
      ),
    );
  }

  Future<void> _workspaceDialog(BuildContext context) async {
    final controller = TextEditingController(text: widget.session?.workspacePath ?? '');
    final result = await showDialog<String?>(
      context: context,
      builder: (dialogContext) {
        final colors = Palette.of(dialogContext);
        return AlertDialog(
          backgroundColor: colors.surface,
          title: Text('绑定工作目录', style: TextStyle(fontSize: 13, color: colors.text)),
          content: SizedBox(
            width: 520,
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text('输入本机绝对路径；切换目录会撤销写入/终端授权。留空表示解除绑定。',
                    style: TextStyle(fontSize: 11, color: colors.text3)),
                const SizedBox(height: 8),
                TextField(
                  controller: controller,
                  style: TextStyle(fontSize: 12, color: colors.text),
                  decoration: const InputDecoration(hintText: r'例如 G:\work\project'),
                ),
              ],
            ),
          ),
          actions: [
            TextButton(onPressed: () => Navigator.of(dialogContext).pop(null), child: const Text('取消')),
            TextButton(onPressed: () => Navigator.of(dialogContext).pop(''), child: const Text('解除绑定')),
            FilledButton(
              onPressed: () => Navigator.of(dialogContext).pop(controller.text.trim()),
              child: const Text('应用'),
            ),
          ],
        );
      },
    );
    controller.dispose();
    if (result == null) return;
    widget.onWorkspace(result.isEmpty ? null : result);
  }
}

class _SendIntent extends Intent {
  const _SendIntent();
}