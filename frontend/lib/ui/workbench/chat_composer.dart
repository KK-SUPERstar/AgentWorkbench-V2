import 'package:material_ui/material_ui.dart';
import 'package:flutter/services.dart';

import '../../core/models.dart';
import '../app_store_provider.dart';
import '../theme.dart';
import 'attachment_ref.dart';
import 'mention_picker.dart';
import 'runtime_metrics_bar.dart';

/// 统一消息输入组件：普通会话与群组会话共用。
///
/// 一体化悬浮圆角输入框：上方无边框多行输入（自动增高），下方左侧附件与
/// 权限，右侧模型选择（普通会话）或成员选择（群组）+ 圆形发送按钮。
/// 输入框外部底部是真实运行指标栏（不可用显示 —）。
class ChatComposer extends StatefulWidget {
  const ChatComposer({
    super.key,
    required this.mode,
    this.session,
    this.members = const [],
    this.permissions = const {},
    this.running = false,
    this.modelLabel = '',
    this.metrics,
    this.groupProgress = const {},
    this.onSend,
    this.onStop,
    this.onPermission,
    this.onWorkspace,
    this.onMemoryGrant,
    this.onOpenMemoryCenter,
    this.onMemorySettings,
    this.onSelectMember,
    this.onMention,
    this.attachmentRefs = const [],
    this.onRemoveAttachment,
  });

  /// normal = 普通会话；group = 群组会话（右下角换成成员选择器）
  final ChatComposerMode mode;
  final SessionModel? session;
  final List<GroupMemberModel> members;
  final Map<String, bool> permissions;
  final bool running;
  final String modelLabel;
  final Map<String, dynamic>? metrics;
  final Map<String, dynamic> groupProgress;
  final void Function(String text)? onSend;
  final VoidCallback? onStop;
  final void Function(String permission, bool grant)? onPermission;
  final void Function(String? path)? onWorkspace;
  final void Function(String permission, String mode, int? ttlSeconds)? onMemoryGrant;
  final VoidCallback? onOpenMemoryCenter;
  final VoidCallback? onMemorySettings;
  final void Function(String sessionId)? onSelectMember;
  final void Function(String mention)? onMention;

  final List<AttachmentRef> attachmentRefs;
  final void Function(AttachmentRef ref)? onRemoveAttachment;

  @override
  State<ChatComposer> createState() => _ChatComposerState();
}

enum ChatComposerMode { normal, group }

class _ChatComposerState extends State<ChatComposer> {
  final _controller = TextEditingController();
  final _focus = FocusNode();
  bool _sending = false;
  bool _mentioning = false;
  late final List<AttachmentRef> _attachments = [...widget.attachmentRefs];

  void _addAttachments(List<AttachmentRef> refs) {
    if (refs.isEmpty) return;
    setState(() => _attachments.addAll(refs));
  }

  void _removeAttachment(AttachmentRef ref) {
    setState(() => _attachments.removeWhere((r) => r.id == ref.id));
    widget.onRemoveAttachment?.call(ref);
  }

  @override
  void dispose() {
    _controller.dispose();
    _focus.dispose();
    super.dispose();
  }

  void _submit() {
    final text = _controller.text.trim();
    if (text.isEmpty || widget.onSend == null) return;
    _controller.clear();
    _sending = true;
    widget.onSend!(text);
    Future<void>.delayed(const Duration(milliseconds: 600), () {
      if (mounted) setState(() => _sending = false);
    });
  }

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    final readonly = widget.session == null && widget.mode == ChatComposerMode.normal;
    return Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        // 附件卡片行（选中引用后显示在输入框顶部）
        if (_attachments.isNotEmpty)
          Padding(
            padding: const EdgeInsets.fromLTRB(4, 0, 4, 6),
            child: Wrap(
              spacing: 6,
              runSpacing: 6,
              children: [
                for (final ref in _attachments)
                  AttachmentCard(
                  ref: ref,
                  onRemove: () => _removeAttachment(ref),
                ),
              ],
            ),
          ),
        // 一体化悬浮输入框
        Container(
          margin: const EdgeInsets.symmetric(horizontal: 12),
          padding: const EdgeInsets.fromLTRB(10, 6, 10, 8),
          decoration: BoxDecoration(
            color: colors.surface,
            borderRadius: BorderRadius.circular(22),
            border: Border.all(color: colors.lineSoft),
            boxShadow: [
              BoxShadow(
                color: Colors.black.withValues(alpha: 0.06),
                blurRadius: 10,
                offset: const Offset(0, 2),
              ),
            ],
          ),
          child: Column(
            children: [
              // 无边框多行输入（自动增高；Enter 发送、Shift+Enter 换行）
              Shortcuts(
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
                  child: TextField(
                    controller: _controller,
                    focusNode: _focus,
                    enabled: !readonly,
                    minLines: 1,
                    maxLines: 8,
                    textInputAction: TextInputAction.newline,
                    style: TextStyle(fontSize: 14, color: colors.text, height: 1.45),
                    decoration: InputDecoration(
                      hintText: readonly
                          ? '请选择会话'
                          : (widget.mode == ChatComposerMode.group
                              ? '@成员 可指定发言，Enter 发送，Shift+Enter 换行'
                              : '输入消息 · Enter 发送，Shift+Enter 换行'),
                      border: InputBorder.none,
                      filled: false,
                      isDense: true,
                      contentPadding: const EdgeInsets.symmetric(vertical: 6),
                    ),
                    onChanged: (value) {
                      // @ 触发成员/引用选择器
                      final at = value.contains('@') && !value.endsWith(' ');
                      if (at != _mentioning) setState(() => _mentioning = at);
                    },
                  ),
                ),
              ),
              if (_mentioning && widget.onMention != null)
                MentionPicker(
                  members: widget.members,
                  onPick: (mention) {
                    widget.onMention!(mention);
                    setState(() => _mentioning = false);
                  },
                ),
              const SizedBox(height: 6),
              // 下方操作行：左附件+权限，右模型/成员+发送
              Row(
                children: [
                  _AttachmentMenuButton(
                    onAttachments: _addAttachments,
                  ),
                  const SizedBox(width: 4),
                  _PermissionChip(
                    permissions: widget.permissions,
                    onPermission: widget.onPermission,
                  ),
                  const Spacer(),
                  if (widget.mode == ChatComposerMode.group &&
                      widget.members.isNotEmpty)
                    _MemberSelector(
                      members: widget.members,
                      selected: (widget.groupProgress['current_speaker']
                                  as String?) ??
                          widget.members
                              .firstWhere((m) => m.role != 'user',
                                  orElse: () => widget.members.first)
                              .sessionId,
                      onSelect: widget.onSelectMember,
                    )
                  else if (widget.modelLabel.isNotEmpty)
                    Text(
                      widget.modelLabel,
                      style: TextStyle(fontSize: 12.5, color: colors.text2),
                    ),
                  const SizedBox(width: 6),
                  if (widget.running)
                    _StopButton(onStop: widget.onStop ?? () {})
                  else
                    _SendButton(onSend: _submit, disabled: readonly || _sending),
                ],
              ),
            ],
          ),
        ),
        const SizedBox(height: 6),
        // 输入框外部底部：真实运行指标栏（水平居中）
        if (widget.metrics != null || widget.groupProgress.isNotEmpty)
          RuntimeMetricsBar(
            metrics: widget.metrics,
            groupProgress: widget.groupProgress,
          ),
      ],
    );
  }
}

/// Enter 键发送意图（Shortcuts/Actions 映射，const 可用于 const map）。
class _SendIntent extends Intent {
  const _SendIntent();
}

/// 圆形发送按钮（向上箭头、淡蓝）。
class _SendButton extends StatelessWidget {
  const _SendButton({required this.onSend, required this.disabled});

  final VoidCallback onSend;
  final bool disabled;

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    return Tooltip(
      message: '发送',
      child: GestureDetector(
        onTap: disabled ? null : onSend,
        child: Container(
          width: 32,
          height: 32,
          decoration: BoxDecoration(
            color: disabled ? colors.surface2 : colors.primary,
            shape: BoxShape.circle,
          ),
          child: Icon(Icons.keyboard_arrow_up, size: 18,
              color: disabled ? colors.text3 : Colors.white),
        ),
      ),
    );
  }
}

/// 停止执行（危险色，与发送明显区分，避免误触）。
class _StopButton extends StatelessWidget {
  const _StopButton({required this.onStop});

  final VoidCallback onStop;

  @override
  Widget build(BuildContext context) {
    return Tooltip(
      message: '停止执行',
      child: GestureDetector(
        onTap: onStop,
        child: Container(
          width: 32,
          height: 32,
          decoration: BoxDecoration(
            color: Palette.of(context).danger,
            shape: BoxShape.circle,
          ),
          child: const Icon(Icons.stop, size: 15, color: Colors.white),
        ),
      ),
    );
  }
}

/// 附件与上下文选择菜单（向上弹出、浅色、细边框）。
class _AttachmentMenuButton extends StatelessWidget {
  const _AttachmentMenuButton({required this.onAttachments});

  final void Function(List<AttachmentRef> refs) onAttachments;

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    return PopupMenuButton<_AttachmentAction>(
      tooltip: '附件与上下文',
      onSelected: (action) async {
        final refs = await _AttachmentDialogs.pick(context, action);
        if (refs.isNotEmpty) onAttachments(refs);
      },
      itemBuilder: (context) => [
        const PopupMenuItem(
          value: _AttachmentAction.file,
          child: Text('添加文件'),
        ),
        const PopupMenuItem(
          value: _AttachmentAction.picture,
          child: Text('添加图片'),
        ),
        const PopupMenuItem(
          value: _AttachmentAction.folder,
          child: Text('添加文件夹'),
        ),
        const PopupMenuItem(
          value: _AttachmentAction.clipboard,
          child: Text('从剪贴板添加'),
        ),
        const PopupMenuDivider(),
        const PopupMenuItem(
          value: _AttachmentAction.workspaceFile,
          child: Text('引用工作区文件'),
        ),
        const PopupMenuItem(
          value: _AttachmentAction.historySession,
          child: Text('引用历史会话'),
        ),
        const PopupMenuItem(
          value: _AttachmentAction.agentArtifact,
          child: Text('引用 Agent 成果'),
        ),
        const PopupMenuItem(
          value: _AttachmentAction.url,
          child: Text('添加网页链接'),
        ),
      ],
      child: Container(
        width: 30,
        height: 30,
        decoration: BoxDecoration(
          color: colors.surface2,
          shape: BoxShape.circle,
        ),
        child: const Icon(Icons.add, size: 17, color: Color(0xFF3D5AFE)),
      ),
    );
  }
}

enum _AttachmentAction { file, picture, folder, clipboard, workspaceFile, historySession, agentArtifact, url }

/// 附件选择对话框：真实功能（剪贴板/路径/会话引用真实可用；
/// 未支持的文件选择器不伪造入口，用路径输入代替）。
class _AttachmentDialogs {
  static Future<List<AttachmentRef>> pick(
      BuildContext context, _AttachmentAction action) async {
    final store = AppStoreProvider.of(context);
    switch (action) {
      case _AttachmentAction.clipboard:
        final data = await Clipboard.getData('text/plain');
        final text = data?.text?.trim() ?? '';
        if (text.isEmpty) return const [];
        return [
          AttachmentRef(
            type: AttachmentRefType.clipboard,
            label: text.length > 24 ? '${text.substring(0, 24)}…' : text,
            detail: '${text.length} 字符',
          ),
        ];
      case _AttachmentAction.file:
      case _AttachmentAction.picture:
      case _AttachmentAction.folder:
        final path = await _pathDialog(context, action);
        if (path == null || path.trim().isEmpty) return const [];
        return [
          AttachmentRef(
            type: action == _AttachmentAction.picture
                ? AttachmentRefType.image
                : (action == _AttachmentAction.folder
                    ? AttachmentRefType.folder
                    : AttachmentRefType.file),
            path: path.trim(),
            label: path.trim().split('\\').last,
          ),
        ];
      case _AttachmentAction.workspaceFile:
        final session = store.selectedSession;
        if (session == null) return const [];
        final index = store.indexFor(session.id);
        final paths = index?.keys
            .whereType<String>()
            .where((p) => p.isNotEmpty && p != 'available' && p != 'phase')
            .take(50)
            .toList();
        if (paths == null || paths.isEmpty) return const [];
        final choice = await showDialog<String>(
          context: context,
          builder: (dialogContext) => SimpleDialog(
            title: const Text('引用工作区文件'),
            children: [
              for (final p in paths)
                SimpleDialogOption(
                  onPressed: () => Navigator.pop(dialogContext, p),
                  child: Text(p.split('\\').last,
                      style: const TextStyle(fontSize: 12)),
                ),
            ],
          ),
        );
        if (choice == null) return const [];
        return [
          AttachmentRef(
            type: AttachmentRefType.workspaceFile,
            path: choice,
            label: choice.split('\\').last,
            detail: '工作区引用',
          ),
        ];
      case _AttachmentAction.historySession:
        final sessions = store.sessions;
        if (sessions.isEmpty) return const [];
        final choice = await showDialog<String>(
          context: context,
          builder: (dialogContext) => SimpleDialog(
            title: const Text('引用历史会话'),
            children: [
              for (final s in sessions.take(30))
                SimpleDialogOption(
                  onPressed: () => Navigator.pop(dialogContext, s.id),
                  child: Text('${s.name} · ${s.modelDisplayName}',
                      style: const TextStyle(fontSize: 12)),
                ),
            ],
          ),
        );
        if (choice == null) return const [];
        return [
          AttachmentRef(
            type: AttachmentRefType.sessionRef,
            sessionId: choice,
            label: store.selectedSession?.name ?? '历史会话',
            detail: '会话引用',
          ),
        ];
      case _AttachmentAction.agentArtifact:
        return const [];
      case _AttachmentAction.url:
        final controller = TextEditingController();
        final url = await showDialog<String>(
          context: context,
          builder: (dialogContext) => AlertDialog(
            title: const Text('添加网页链接'),
            content: TextField(
              controller: controller,
              decoration: const InputDecoration(hintText: 'https://…'),
            ),
            actions: [
              TextButton(
                  onPressed: () => Navigator.pop(dialogContext),
                  child: const Text('取消')),
              FilledButton(
                onPressed: () =>
                    Navigator.pop(dialogContext, controller.text.trim()),
                child: const Text('添加'),
              ),
            ],
          ),
        );
        if (url == null || url.trim().isEmpty) return const [];
        return [
          AttachmentRef(
            type: AttachmentRefType.url,
            path: url.trim(),
            label: url.trim(),
          ),
        ];
    }
  }

  static Future<String?> _pathDialog(
      BuildContext context, _AttachmentAction action) async {
    final controller = TextEditingController();
    return showDialog<String>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        title: Text('${action == _AttachmentAction.folder ? "添加文件夹" : "添加文件"}（输入本机路径）'),
        content: TextField(
          controller: controller,
          decoration: const InputDecoration(hintText: r'例如 G:\work\project\file.txt'),
        ),
        actions: [
          TextButton(
              onPressed: () => Navigator.pop(dialogContext),
              child: const Text('取消')),
          FilledButton(
            onPressed: () => Navigator.pop(dialogContext, controller.text.trim()),
            child: const Text('添加'),
          ),
        ],
      ),
    );
  }
}

/// 权限模式片（复用既有权限语义）。
class _PermissionChip extends StatelessWidget {
  const _PermissionChip({required this.permissions, required this.onPermission});

  final Map<String, bool> permissions;
  final void Function(String permission, bool grant)? onPermission;

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    final write = permissions['write'] == true;
    final terminal = permissions['terminal'] == true;
    final label = write || terminal ? '完全权限' : '只读';
    return PopupMenuButton<String>(
      tooltip: '权限',
      onSelected: (value) {
        switch (value) {
          case 'write':
            onPermission?.call('write', !write);
          case 'terminal':
            onPermission?.call('terminal', !terminal);
        }
      },
      itemBuilder: (context) => [
        PopupMenuItem(value: 'write', child: Text(write ? '关闭写入' : '开启写入')),
        PopupMenuItem(value: 'terminal', child: Text(terminal ? '关闭终端' : '开启终端')),
      ],
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
        decoration: BoxDecoration(
          color: colors.surface2,
          borderRadius: BorderRadius.circular(8),
          border: Border.all(color: colors.lineSoft),
        ),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(write || terminal ? Icons.lock_open : Icons.lock_outline,
                size: 12, color: colors.text2),
            const SizedBox(width: 4),
            Text(label, style: TextStyle(fontSize: 12, color: colors.text2)),
          ],
        ),
      ),
    );
  }
}

/// 群组成员选择器（右下角，模型选择器在群组模式的替换物）。
class _MemberSelector extends StatelessWidget {
  const _MemberSelector({
    required this.members,
    required this.selected,
    required this.onSelect,
  });

  final List<GroupMemberModel> members;
  final String selected;
  final void Function(String sessionId)? onSelect;

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    final current = members.firstWhere((m) => m.sessionId == selected,
        orElse: () => members.firstWhere((m) => m.role != 'user',
            orElse: () => members.first));
    return PopupMenuButton<String>(
      tooltip: '选择发言成员',
      onSelected: onSelect,
      itemBuilder: (context) => [
          for (final m in members)
            if (m.role != 'user')
              PopupMenuItem(
                value: m.sessionId,
                child: Text('🤖 ${m.name}（${m.role}）',
                    style: const TextStyle(fontSize: 12)),
              ),
        ],
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
        decoration: BoxDecoration(
          color: colors.surface2,
          borderRadius: BorderRadius.circular(8),
          border: Border.all(color: colors.lineSoft),
        ),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            const Icon(Icons.group_outlined, size: 12, color: Color(0xFF3D5AFE)),
            const SizedBox(width: 4),
            ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 120),
              child: Text(current.name,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(fontSize: 12, color: colors.text2)),
            ),
          ],
        ),
      ),
    );
  }
}
