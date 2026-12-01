import 'package:material_ui/material_ui.dart';

import '../../core/models.dart';
import '../theme.dart';

/// @ 触发选择器：搜索文件、会话、Agent（群组模式）。
///
/// 输入 @ 触发；选中后在光标处插入 @成员/@会话 标记，由调用方决定语义。
class MentionPicker extends StatelessWidget {
  const MentionPicker({
    super.key,
    required this.members,
    required this.onPick,
  });

  final List<GroupMemberModel> members;
  final void Function(String mention)? onPick;

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    final agents = members.where((m) => m.role != 'user').toList();
    return Container(
      margin: const EdgeInsets.only(top: 4),
      padding: const EdgeInsets.symmetric(vertical: 4),
      decoration: BoxDecoration(
        color: colors.surface2,
        borderRadius: BorderRadius.circular(10),
        border: Border.all(color: colors.lineSoft),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(10, 4, 10, 2),
            child: Text('@ 提及成员',
                style: TextStyle(fontSize: 10, color: colors.text3)),
          ),
          for (final agent in agents)
            ListTile(
              dense: true,
              contentPadding: const EdgeInsets.symmetric(horizontal: 10),
              visualDensity: VisualDensity.compact,
              leading: const Icon(Icons.smart_toy_outlined, size: 15),
              title: Text(agent.name, style: const TextStyle(fontSize: 12.5)),
              onTap: () => onPick?.call('@${agent.name}'),
            ),
        ],
      ),
    );
  }
}
