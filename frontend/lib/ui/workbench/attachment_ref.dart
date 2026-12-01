import 'package:material_ui/material_ui.dart';

import '../theme.dart';

/// 统一附件与引用数据契约：区分文件上传、路径引用、会话引用、
/// Agent 成果引用与 URL 引用（技术区别见 docs 规范，禁止把附件都当文件上传）。
enum AttachmentRefType {
  file, // 本地文件（附件服务管理内容）
  image, // 图片（按模型能力视觉输入）
  folder, // 本地文件夹（授权范围内目录引用）
  workspaceFile, // 工作区文件（路径 + 版本引用）
  sessionRef, // 历史会话（Session ID + 消息范围）
  agentArtifact, // Agent 成果（Agent ID + Turn ID）
  url, // 网页链接（URL 引用，按需读取）
  clipboard, // 剪贴板内容
}

class AttachmentRef {
  const AttachmentRef({
    required this.type,
    required this.label,
    this.path,
    this.sessionId,
    this.detail,
  });

  final AttachmentRefType type;
  final String label;
  final String? path;
  final String? sessionId;
  final String? detail;

  String get id => '$type.name:$label:${path ?? sessionId ?? detail ?? ''}';
}

/// 附件卡片：类型图标、名称、大小/引用类型、移除按钮。
class AttachmentCard extends StatelessWidget {
  const AttachmentCard({super.key, required this.ref, required this.onRemove});

  final AttachmentRef ref;
  final VoidCallback onRemove;

  IconData _icon() => switch (ref.type) {
        AttachmentRefType.image => Icons.image_outlined,
        AttachmentRefType.folder => Icons.folder_outlined,
        AttachmentRefType.workspaceFile => Icons.description_outlined,
        AttachmentRefType.sessionRef => Icons.history,
        AttachmentRefType.agentArtifact => Icons.smart_toy_outlined,
        AttachmentRefType.url => Icons.link,
        AttachmentRefType.clipboard => Icons.content_paste,
        AttachmentRefType.file => Icons.insert_drive_file_outlined,
      };

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 5),
      decoration: BoxDecoration(
        color: colors.surface2,
        borderRadius: BorderRadius.circular(8),
        border: Border.all(color: colors.lineSoft),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(_icon(), size: 13, color: colors.text2),
          const SizedBox(width: 5),
          ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 160),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              mainAxisSize: MainAxisSize.min,
              children: [
                Text(ref.label,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(fontSize: 11.5, color: colors.text)),
                if (ref.detail != null)
                  Text(ref.detail!,
                      style: TextStyle(fontSize: 9.5, color: colors.text3)),
              ],
            ),
          ),
          const SizedBox(width: 4),
          GestureDetector(
            onTap: onRemove,
            child: Icon(Icons.close, size: 13, color: colors.text3),
          ),
        ],
      ),
    );
  }
}
