"""多 Agent 群组会话控制器（GroupOpsMixin）。

群组 = 协作之上的薄控制器：复用 Collaboration（relay）/ DurableMessageBus /
SessionWorker / Task 预算 / EventBus，不重建 Runtime、工具执行器、Turn 状态机。

第一版发言策略为确定性轮转（round_robin），不引入大模型主持人，不依赖 Task Planner。

关键保证：

- 只有确认完成（completed）的轮次触发自动接力；失败/取消/中断/uncertain 不接力。
- 同一完成事件不会重复启动下一轮（finalizer 幂等 + 投递去重）。
- Agent 不会收到自己的输出后自触发（目标恒不等于当前发言者）。
- 用户消息优先：在下一安全执行边界（该成员当前轮次结束）优先处理。
- 暂停自动接力 ≠ 取消当前执行：pause 只停新投递，stop 才取消轮次。
"""

from __future__ import annotations

from typing import Any

from agent_workbench.domain.entities import AgentGroup
from agent_workbench.domain.enums import (
    CollaborationDirection,
    CollaborationMode,
    CollaborationStatus,
    TurnStatus,
)
from agent_workbench.messaging.conversations import ConversationMessage, ConversationStore
from agent_workbench.utils.ids import new_id


class GroupOpsMixin:
    """群组生命周期、确定性接力推进与用户消息调度。"""

    # ---- 查询 ------------------------------------------------------------
    def _group_for_collaboration(self, collaboration_id: str | None) -> AgentGroup | None:
        if not collaboration_id:
            return None
        cached = getattr(self, "_group_by_collab", None)
        if cached is None:
            cached = {}
            for group in self.repo.groups.list():
                if group.collaboration_id:
                    cached[group.collaboration_id] = group
            self._group_by_collab = cached
        return cached.get(collaboration_id)

    def list_groups(self, *, status: str | None = None) -> list[AgentGroup]:
        return self.repo.groups.list(status=status)

    def get_group(self, group_id: str) -> AgentGroup | None:
        return self.repo.groups.get(group_id)

    def group_detail(self, group_id: str) -> dict[str, Any] | None:
        group = self.repo.groups.get(group_id)
        if group is None:
            return None
        members = []
        for member in self.repo.groups.members(group_id):
            session = self.repo.sessions.get(member.session_id)
            members.append({
                "session_id": member.session_id,
                "role": member.role,
                "speak_order": member.speak_order,
                "name": session.name if session else "（会话已删除）",
                "status": session.status if session else "deleted",
                "model_display_name": session.model_display_name if session else "",
                "workspace_path": session.workspace_path if session else None,
            })
        progress = self.group_progress(group_id)
        return {
            **group.snapshot(),
            "members": members,
            "progress": progress,
        }

    def group_progress(self, group_id: str) -> dict[str, Any]:
        group = self.repo.groups.get(group_id)
        if group is None:
            return {"status": "error", "error": "群组不存在"}
        collab = self.repo.collaborations.get(group.collaboration_id) if group.collaboration_id else None
        delivery_count = collab.delivery_count if collab else 0
        turns = 0
        if collab is not None:
            rows = self.repo.db.query(
                "SELECT COUNT(*) AS n FROM turns WHERE collaboration_id=?", (collab.id,)
            )
            turns = int(rows[0]["n"]) if rows else 0
        current_speaker = None
        for member in self.repo.groups.members(group_id):
            if member.role != "user":
                current_speaker = member.session_id
                break
        budget = None
        if group.task_id:
            task = self.repo.tasks.get(group.task_id)
            if task is not None:
                budget = {
                    "status": task.status,
                    "budget": dict(task.budget),
                    "budget_blocked": bool(task.progress.get("budget_blocked")),
                    "recovery_required": bool(task.progress.get("recovery_required")),
                }
        return {
            "group_id": group_id,
            "status": group.status,
            "collaboration_status": collab.status if collab else None,
            "delivery_count": delivery_count,
            "turn_count": turns,
            "max_rounds": group.max_rounds,
            "auto_relay": bool(group.auto_relay),
            "current_speaker": current_speaker,
            "ended_reason": group.ended_reason,
            "budget": budget,
        }

    def group_messages(self, group_id: str, *, limit: int = 500) -> list[dict[str, Any]]:
        """群组共享时间线：优先读统一消息表；无记录时回退旧的成员会话聚合。

        统一表是群组消息的事实来源，不依赖成员 Session 的生命周期；回退分支只用于
        Migration 14 之前创建的历史群组，避免升级后旧群组突然“清空”。
        """
        group = self.repo.groups.get(group_id)
        if group is None:
            return []
        conversation_id = self._conversations.ensure_conversation(
            "group", group_id, title=group.name
        )
        self._backfill_if_needed(group)
        items = self._conversations.latest(conversation_id, limit=max(1, min(5000, int(limit))))
        return [self._legacy_message_row(item) for item in items]

    def _backfill_if_needed(self, group: AgentGroup, *, exclude_turn_id: str | None = None) -> None:
        """旧群组（Migration 14 前）懒迁移：把成员会话聚合出的历史一次性搬进统一表。

        只在新表为空时执行；``exclude_turn_id`` 用于接力写入前排除当前轮次，
        避免当前输出既被回填又被 append 一次。
        """
        conversation_id = self._conversations.ensure_conversation(
            "group", group.id, title=group.name
        )
        if self._conversations.count(conversation_id) > 0:
            return
        migrated = getattr(self, "_backfilled_groups", None)
        if migrated is None:
            migrated = set()
            self._backfilled_groups = migrated
        if group.id in migrated:
            return
        legacy = self._aggregate_legacy_messages(group, limit=5000)
        for row in legacy:
            if exclude_turn_id and row.get("turn_id") == exclude_turn_id:
                continue
            sender_type = "user" if row["role"] == "user" else "agent"
            self._conversations.append(
                conversation_id,
                sender_id=row.get("session_id") or "user",
                sender_type=sender_type,
                content=row["content"],
                source_session_id=row.get("session_id"),
                source_turn_id=row.get("turn_id"),
                status="completed",
                metadata={"backfilled": True},
                created_at=row.get("created_at"),
            )
        migrated.add(group.id)

    def _aggregate_legacy_messages(self, group: AgentGroup, *, limit: int) -> list[dict[str, Any]]:
        """Migration 14 之前的群组：聚合成员会话里属于该协作的轮次消息（只读回退）。"""
        if not group.collaboration_id:
            return []
        session_ids = self.repo.groups.member_session_ids(group.id)
        rows: list[dict[str, Any]] = []
        for session_id in session_ids:
            session = self.repo.sessions.get(session_id)
            sender_name = session.name if session else "未知会话"
            messages = self.repo.messages.list(session_id, limit=limit)
            for message in messages:
                turn = self.repo.turns.get(message.turn_id) if message.turn_id else None
                if turn is None or turn.collaboration_id != group.collaboration_id:
                    continue
                if message.kind == "collaboration":
                    sender = (message.metadata or {}).get("from_session_name") or sender_name
                    role = "agent"
                elif message.role == "user":
                    sender = "用户"
                    role = "user"
                elif message.role == "system":
                    continue
                else:
                    sender = sender_name
                    role = "agent"
                rows.append({
                    "id": message.id,
                    "session_id": session_id,
                    "sender": sender,
                    "role": role,
                    "kind": message.kind,
                    "content": message.content,
                    "turn_id": message.turn_id,
                    "created_at": message.created_at,
                })
        rows.sort(key=lambda item: item["created_at"])
        return rows[-limit:]

    def _legacy_message_row(self, message: ConversationMessage) -> dict[str, Any]:
        """把统一 Message 映射成旧接口形态，前端零改动即可读到新数据。"""
        if message.sender_type == "user":
            sender = "用户"
            role = "user"
            session_id = message.source_session_id
        elif message.sender_type == "system":
            sender = "系统"
            role = "agent"
            session_id = None
        else:
            session = self.repo.sessions.get(message.sender_id)
            sender = session.name if session else message.sender_id
            role = "agent"
            session_id = message.source_session_id or message.sender_id
        return {
            "id": message.id,
            "message_id": message.id,
            "conversation_id": message.conversation_id,
            "sequence": message.sequence,
            "session_id": session_id,
            "sender": sender,
            "role": role,
            "kind": "group",
            "content": message.content,
            "turn_id": message.source_turn_id,
            "created_at": message.created_at,
            "status": message.status,
        }

    @property
    def _conversations(self) -> ConversationStore:
        store = getattr(self, "_conversation_store", None)
        if store is None:
            store = ConversationStore(self.repo.db)
            self._conversation_store = store
        return store

    # ---- 创建 / 编辑 / 归档 / 删除 ----------------------------------------
    async def create_group(
        self,
        *,
        name: str,
        objective: str,
        member_session_ids: list[str],
        roles: dict[str, str] | None = None,
        workspace_path: str | None = None,
        max_rounds: int = 0,
        budget: dict[str, Any] | None = None,
    ) -> AgentGroup:
        members = list(dict.fromkeys(member_session_ids))
        if len(members) < 2:
            raise ValueError("群组至少需要两个成员（含用户）")
        if not name.strip():
            raise ValueError("群组名称不能为空")
        sessions: dict[str, Any] = {}
        for session_id in members:
            session = self.repo.sessions.get(session_id)
            if session is None:
                raise KeyError(f"成员会话不存在：{session_id}")
            if session.archived:
                raise ValueError("归档会话不能加入群组")
            sessions[session_id] = session
        if self.deleting_sessions.intersection(members):
            raise ValueError("成员会话正在删除")
        role_map = dict(roles or {})

        # 载体协作：relay 模式，一个方向，链边按发言顺序建立（首棒到次棒…）。
        # 初始任务投给第一个发言成员（非 user）；全 user 时回退成员[0]。
        speakers = [sid for sid in members if role_map.get(sid) != "user"]
        initiator = speakers[0] if speakers else members[0]
        partner = next(m for m in members if m != initiator)
        collab = await self.start_collaboration(
            initiator_session_id=initiator,
            partner_session_id=partner,
            mode=CollaborationMode.RELAY.value,
            direction=CollaborationDirection.ONE_WAY.value,
            initial_task=objective,
            member_session_ids=members,
            budget=budget,
        )
        group = AgentGroup(
            id=new_id("grp"),
            name=name.strip(),
            objective=objective.strip(),
            status="active",
            workspace_path=workspace_path,
            speak_policy="round_robin",
            max_rounds=max(0, int(max_rounds)),
            auto_relay=True,
            collaboration_id=collab.id,
            task_id=collab.task_id,
        )
        self.repo.groups.create(group)
        self._conversations.ensure_conversation("group", group.id, title=group.name)
        role_map = dict(roles or {})
        for index, session_id in enumerate(members):
            role = role_map.get(session_id) or ("user" if self._is_user_role(session_id, role_map) else "speaker")
            self.repo.groups.add_member(group.id, session_id, role, index)
        # 建链：A→B→…（最后一棒由控制器按游标推进，不建回环边，避免自触发）。
        ordered = self.repo.groups.members(group.id)
        for index, member in enumerate(ordered):
            if index + 1 < len(ordered):
                self.repo.collab_edges.add(collab.id, member.session_id, ordered[index + 1].session_id)
        if workspace_path:
            for session_id in members:
                session = self.repo.sessions.get(session_id)
                if session is not None and not session.workspace_path:
                    session.workspace_path = workspace_path
                    self.repo.sessions.update(session)
        self._group_by_collab = {**(getattr(self, "_group_by_collab", None) or {}), collab.id: group}
        # 初始任务由 start_collaboration 投递给发起会话（成员[0]），这里不重复入队。
        self.event_bus.emit(
            "group", None, status="created", group_id=group.id, name=group.name,
            collaboration_id=collab.id, members=members,
        )
        return group

    def _is_user_role(self, session_id: str, role_map: dict[str, str]) -> bool:
        return role_map.get(session_id) == "user"

    def update_group(self, group_id: str, *, name: str | None = None, objective: str | None = None,
                     speak_policy: str | None = None, max_rounds: int | None = None,
                     auto_relay: bool | None = None) -> AgentGroup:
        group = self.repo.groups.get(group_id)
        if group is None:
            raise KeyError("群组不存在")
        if group.status == "archived":
            raise ValueError("已归档群组不能编辑，请先取消归档")
        collab = self.repo.collaborations.get(group.collaboration_id) if group.collaboration_id else None
        busy = collab is not None and collab.status == CollaborationStatus.RUNNING.value
        if busy:
            # 运行中最多允许调整目标文案；结构性变更要求空闲。
            if objective is not None:
                group.objective = objective.strip()
        else:
            if name is not None:
                group.name = name.strip()
            if objective is not None:
                group.objective = objective.strip()
            if speak_policy is not None:
                if speak_policy not in ("round_robin", "by_member"):
                    raise ValueError("发言策略必须是 round_robin 或 by_member")
                group.speak_policy = speak_policy
            if max_rounds is not None:
                group.max_rounds = max(0, int(max_rounds))
            if auto_relay is not None:
                group.auto_relay = bool(auto_relay)
        self.repo.groups.update(group)
        self.event_bus.emit("group", None, status="updated", group_id=group.id)
        return group

    def archive_group(self, group_id: str, reason: str = "用户归档群组") -> None:
        group = self.repo.groups.get(group_id)
        if group is None:
            raise KeyError("群组不存在")
        if group.collaboration_id:
            self.stop_collaboration(group.collaboration_id, reason=reason)
        group.status = "archived"
        group.ended_reason = reason
        self.repo.groups.update(group)
        self.event_bus.emit("group", None, status="archived", group_id=group_id, reason=reason)

    def delete_group(self, group_id: str) -> None:
        group = self.repo.groups.get(group_id)
        if group is None:
            raise KeyError("群组不存在")
        if group.collaboration_id:
            self.stop_collaboration(group.collaboration_id, reason="群组删除")
        self.repo.groups.delete(group_id)
        self.event_bus.emit("group", None, status="deleted", group_id=group_id)

    # ---- 成员管理 --------------------------------------------------------
    def add_member(self, group_id: str, session_id: str, role: str = "speaker") -> None:
        group = self.repo.groups.get(group_id)
        if group is None:
            raise KeyError("群组不存在")
        if group.status == "archived":
            raise ValueError("已归档群组不能添加成员")
        session = self.repo.sessions.get(session_id)
        if session is None:
            raise KeyError("成员会话不存在")
        if session.archived:
            raise ValueError("归档会话不能加入群组")
        if session_id in self.repo.groups.member_session_ids(group_id):
            raise ValueError("该会话已在群组中")
        members = self.repo.groups.members(group_id)
        speak_order = max((m.speak_order for m in members), default=-1) + 1
        self.repo.groups.add_member(group_id, session_id, role, speak_order)
        if group.workspace_path and not session.workspace_path:
            session.workspace_path = group.workspace_path
            self.repo.sessions.update(session)
        self.ensure_worker(session_id)
        collab = self.repo.collaborations.get(group.collaboration_id) if group.collaboration_id else None
        if collab is not None:
            last = members[-1].session_id if members else None
            if last is not None:
                self.repo.collab_edges.add(collab.id, last, session_id)
            self.event_bus.emit(
                "collaboration", session_id, status="member_added", collaboration_id=collab.id,
            )
        self.event_bus.emit("group", None, status="member_added", group_id=group_id,
                            member_session_id=session_id, role=role)

    def remove_member(self, group_id: str, session_id: str) -> None:
        group = self.repo.groups.get(group_id)
        if group is None:
            raise KeyError("群组不存在")
        worker = self.workers.get(session_id)
        if worker is not None and worker.current_turn_id:
            turn = self.repo.turns.get(worker.current_turn_id)
            if turn is not None and (turn.collaboration_id == group.collaboration_id):
                raise ValueError("该成员正在执行群组轮次，不能移除")
        self.repo.groups.remove_member(group_id, session_id)
        pending = self.repo.deliveries.cancel_pending_for_recipients(
            [session_id], "成员已移出群组，待执行投递取消"
        )
        cancelled = len(pending)
        collab = self.repo.collaborations.get(group.collaboration_id) if group.collaboration_id else None
        if collab is not None:
            self.repo.collab_edges.clear(collab.id)
            members = [m for m in self.repo.groups.members(group_id) if m.role != "user"]
            for index, member in enumerate(members):
                if index + 1 < len(members):
                    self.repo.collab_edges.add(collab.id, member.session_id, members[index + 1].session_id)
        self.event_bus.emit("group", None, status="member_removed", group_id=group_id,
                            member_session_id=session_id, cancelled_deliveries=cancelled)
        for item in pending:
            # 前端按 message_id 定位消息；没有它就只能整条丢弃这张取消帧。
            message_id = item.get("message_id")
            conversation_id = None
            if message_id:
                message = self._conversations.get(message_id)
                if message is not None:
                    conversation_id = message.conversation_id
                self._conversations.update_status(message_id, "cancelled")
            self.event_bus.emit(
                "message.cancelled", None, group_id=group_id,
                member_session_id=session_id, delivery_id=item.get("delivery_id"),
                message_id=message_id, conversation_id=conversation_id,
                cancelled=cancelled, reason="成员移除",
            )

    def reorder_members(self, group_id: str, ordered_session_ids: list[str]) -> None:
        group = self.repo.groups.get(group_id)
        if group is None:
            raise KeyError("群组不存在")
        current = self.repo.groups.member_session_ids(group_id)
        if sorted(ordered_session_ids) != sorted(current):
            raise ValueError("发言顺序必须包含全部现有成员，且不能重复")
        self.repo.groups.reorder(group_id, ordered_session_ids)
        collab = self.repo.collaborations.get(group.collaboration_id) if group.collaboration_id else None
        if collab is not None:
            self.repo.collab_edges.clear(collab.id)
            members = self.repo.groups.members(group_id)
            for index, member in enumerate(members):
                if index + 1 < len(members):
                    self.repo.collab_edges.add(collab.id, member.session_id, members[index + 1].session_id)
        self.event_bus.emit("group", None, status="reordered", group_id=group_id)

    def set_group_workspace(self, group_id: str, workspace_path: str | None) -> AgentGroup:
        group = self.repo.groups.get(group_id)
        if group is None:
            raise KeyError("群组不存在")
        group.workspace_path = workspace_path
        self.repo.groups.update(group)
        self.event_bus.emit("group", None, status="workspace_changed", group_id=group_id,
                            workspace_path=workspace_path)
        return group

    # ---- 用户消息与 @指定成员 ---------------------------------------------
    async def send_group_message(
        self,
        group_id: str,
        sender_session_id: str,
        text: str,
        mention_session_ids: list[str] | None = None,
        client_message_id: str | None = None,
    ) -> dict[str, Any]:
        group = self.repo.groups.get(group_id)
        if group is None:
            return {"status": "error", "error": "群组不存在"}
        if group.status != "active":
            return {"status": "denied", "error": f"群组状态为 {group.status}，不能发言"}
        members = set(self.repo.groups.member_session_ids(group_id))
        if sender_session_id not in members:
            return {"status": "denied", "error": "发送者不在群组中"}
        if not text.strip():
            return {"status": "denied", "error": "消息不能为空"}
        if sender_session_id in self.deleting_sessions:
            return {"status": "denied", "error": "会话正在删除"}

        mentions = list(dict.fromkeys(mention_session_ids or []))
        if mentions:
            targets = [m for m in mentions if m in members and m != sender_session_id]
            if not targets:
                return {"status": "denied", "error": "@ 的目标必须是群组内其他成员"}
        else:
            targets = [self._next_speaker(group_id, sender_session_id)]

        # 统一消息内核：先补齐旧群组历史，再落库用户消息（source_turn_id 恒为 null）。
        conversation_id = self._conversations.ensure_conversation(
            "group", group_id, title=group.name
        )
        self._backfill_if_needed(group)
        message, created = self._conversations.append(
            conversation_id,
            sender_id=sender_session_id,
            sender_type="user",
            content=text,
            source_session_id=sender_session_id,
            client_message_id=client_message_id,
            status="created",
            metadata={"mentions": targets} if targets else None,
        )
        if not created:
            # 客户端重试：同一条消息不重复投递，直接返回既有结果。
            return {
                "status": "duplicate",
                "message_id": message.id,
                "sequence": message.sequence,
                "delivered": 0,
                "targets": [],
            }

        self.event_bus.emit(
            "message.created", None, conversation_id=conversation_id,
            message_id=message.id, sequence=message.sequence, sender_type="user",
        )

        # 用户消息优先：在发送者会话的下一安全执行边界优先处理。
        self.ensure_worker(sender_session_id).enqueue_user(text, collaboration_id=group.collaboration_id)

        delivered = 0
        delivery_ids: list[str] = []
        for target in targets:
            if target is None:
                continue
            delivery, reason = await self.bus.enqueue(
                collaboration_id=group.collaboration_id,
                sender_session_id=sender_session_id,
                recipient_session_id=target,
                body=self._group_context_header(group, sender_session_id) + text,
                source_turn_id=None,
                causation_id=None,
                task_id=group.task_id,
                chain_depth=1,
                trace_id=f"group:{group.id}:user",
                correlation_id=f"group:{group.id}",
                message_id=message.id,
            )
            if delivery is not None:
                delivered += 1
                delivery_ids.append(delivery.id)
                self._conversations.attach_delivery(
                    message.id, delivery.id, target_session_id=target
                )
        if delivered:
            self._conversations.update_status(message.id, "delivered")
            self.event_bus.emit(
                "message.delivered", None, conversation_id=conversation_id,
                message_id=message.id, sequence=message.sequence, delivered=delivered,
            )
        self.event_bus.emit(
            "group", None, status="message", group_id=group.id, sender_session_id=sender_session_id,
            mentions=targets, delivered=delivered, message_id=message.id,
            sequence=message.sequence,
        )
        return {
            "status": "queued",
            "delivered": delivered,
            "targets": targets,
            "message_id": message.id,
            "sequence": message.sequence,
            "delivery_ids": delivery_ids,
        }

    def _group_context_header(self, group: AgentGroup, sender_session_id: str) -> str:
        sender = self.repo.sessions.get(sender_session_id)
        sender_name = sender.name if sender else "用户"
        lines = [
            f"【群组 {group.name} · 用户消息】",
            f"群组目标：{group.objective or '（无）'}",
            f"发送者：{sender_name}（用户）",
            "",
        ]
        return "\n".join(lines)

    # ---- 接力推进 --------------------------------------------------------
    async def _advance_group_relay(self, group: AgentGroup, turn: Any, output: str) -> None:
        """确定性轮转：A 轮次完成后把公开输出交给下一发言者。

        由 `RuntimeManager.on_turn_completed` 在协作属于群组时调用。
        """
        if not group.auto_relay or group.status != "active":
            return
        collab = self.repo.collaborations.get(group.collaboration_id) if group.collaboration_id else None
        if collab is None or collab.status != CollaborationStatus.RUNNING.value:
            return
        # The in-memory turn object still says "running"; the DB row is the
        # source of truth (the pipeline calls us only after a successful run,
        # but failed/cancelled turns must never relay either).
        row = self.repo.turns.get(turn.id)
        if row is None or row.status != TurnStatus.COMPLETED.value:
            return
        if not output.strip():
            return
        if turn.session_id not in self.repo.groups.member_session_ids(group.id):
            return

        delivered = getattr(self, "_group_delivered_turns", None)
        if delivered is None:
            delivered = set()
            self._group_delivered_turns = delivered
        key = (group.id, turn.id)
        if key in delivered:
            # 同一完成事件重复触发不重复启动下一轮。
            return
        delivered.add(key)

        target = self._next_speaker(group.id, turn.session_id)
        if target is None:
            self._finish_group(group, "single_speaker")
            return

        if group.max_rounds > 0 and collab.delivery_count >= group.max_rounds:
            self._finish_group(group, "max_rounds")
            return

        # Agent 的公开输出先进入群组共享时间线，再派给下一棒。
        conversation_id = self._conversations.ensure_conversation(
            "group", group.id, title=group.name
        )
        self._backfill_if_needed(group, exclude_turn_id=turn.id)
        message, _ = self._conversations.append(
            conversation_id,
            sender_id=turn.session_id,
            sender_type="agent",
            content=output,
            source_session_id=turn.session_id,
            source_turn_id=turn.id,
            target_session_id=target,
            status="created",
            metadata={"relay": True},
        )
        self.event_bus.emit(
            "message.created", None, conversation_id=conversation_id,
            message_id=message.id, sequence=message.sequence, sender_type="agent",
            turn_id=turn.id,
        )

        delivery, reason = await self.bus.enqueue(
            collaboration_id=collab.id,
            sender_session_id=turn.session_id,
            recipient_session_id=target,
            body=self._relay_context_header(group, turn, output),
            source_turn_id=turn.id,
            causation_id=turn.id,
            task_id=turn.task_id,
            chain_depth=turn.chain_depth + 1,
            trace_id=turn.trace_id or turn.id,
            correlation_id=turn.correlation_id or turn.trace_id or turn.id,
            message_id=message.id,
        )
        if delivery is None:
            self.event_bus.emit(
                "group", None, status="relay_skipped", group_id=group.id,
                reason=reason, target_session_id=target, message_id=message.id,
            )
            return
        self._conversations.attach_delivery(message.id, delivery.id, target_session_id=target)
        self._conversations.update_status(message.id, "delivered")
        self.event_bus.emit(
            "message.delivered", None, conversation_id=conversation_id,
            message_id=message.id, sequence=message.sequence,
            delivery_id=delivery.id, target_session_id=target,
        )
        if collab.task_id:
            task = self.repo.tasks.get(collab.task_id)
            if task is not None:
                progress = dict(task.progress)
                progress["delivery_count"] = int(progress.get("delivery_count", 0)) + 1
                self.repo.tasks.update_progress(collab.task_id, progress)
        self.event_bus.emit(
            "group", None, status="relay", group_id=group.id,
            from_session_id=turn.session_id, to_session_id=target,
            turn_id=turn.id, delivery_id=delivery.id,
        )

    def _relay_context_header(self, group: AgentGroup, turn: Any, output: str) -> str:
        sender = self.repo.sessions.get(turn.session_id)
        sender_name = sender.name if sender else turn.session_id
        lines = [
            f"【群组接力】群组：{group.name}",
            f"群组目标：{group.objective or '（无）'}",
            f"上一发言者：{sender_name}（轮次 {turn.id[:8]}）",
            "",
            "以下是上一发言者的公开输出，请在此基础上继续执行、分析、审查或回复：",
            "",
        ]
        return "\n".join(lines) + output

    def _next_speaker(self, group_id: str, current_session_id: str | None) -> str | None:
        """确定性轮转：发言顺序中当前发言者的下一个非 user 成员；回绕；单发言者返回 None。"""
        members = [m for m in self.repo.groups.members(group_id) if m.role != "user"]
        if not members:
            return None
        speakers = [m.session_id for m in members]
        if current_session_id in speakers:
            index = speakers.index(current_session_id)
            nxt = speakers[(index + 1) % len(speakers)]
            if nxt == current_session_id:
                return None
            return nxt
        # 当前发言者不在列表（用户消息触发）：交给第一个发言者。
        return speakers[0]

    # ---- 控制 ------------------------------------------------------------

    def _finish_group(self, group: AgentGroup, reason: str, *, status: str = "ended") -> None:
        """统一收尾（三条结束路径共用）：写 status + ended_reason、关协作
        signal、emit 一次。只有这一处写终态，避免单发言者/达上限/用户停止
        三处各写一遍、漏改 status（契约 §5.2.1 的终态条款）。

        signals.close 收的是 collaboration_id（不是 group.id）。
        """
        if group.status in ("stopped", "ended"):
            # 幂等：已是终态直接返回，避免重复 stop 重复写库/重复 emit。
            return
        group.status = status
        group.ended_reason = reason
        group.auto_relay = False  # 终态群组不再自动接力
        self.repo.groups.update(group)
        if group.collaboration_id:
            self.signals.close(group.collaboration_id)
        self.event_bus.emit("group", None, status=status, group_id=group.id, reason=reason)

    async def start_group(self, group_id: str) -> dict[str, Any]:
        group = self.repo.groups.get(group_id)
        if group is None:
            return {"status": "error", "error": "群组不存在"}
        if group.status == "archived":
            return {"status": "denied", "error": "群组已归档"}
        if group.status in ("ended", "stopped"):
            return {"status": "denied", "error": "群组已结束，无法重新开始"}
        collab = self.repo.collaborations.get(group.collaboration_id) if group.collaboration_id else None
        if collab is None:
            return {"status": "error", "error": "群组载体协作不存在"}
        if collab.status == CollaborationStatus.PAUSED.value:
            await self.resume_collaboration(collab.id)
        if group.status == "paused":
            # 开始 = 恢复：群组状态回到 active，与 resume_group 语义一致。
            group.status = "active"
            self.repo.groups.update(group)
        self.event_bus.emit("group", None, status="started", group_id=group_id)
        return {"status": "ok", "collaboration_status": self.repo.collaborations.get(collab.id).status}

    def pause_group(self, group_id: str) -> None:
        """暂停自动接力：当前轮次跑完后不再启动下一轮（≠ 取消当前执行）。"""
        group = self.repo.groups.get(group_id)
        if group is None:
            raise KeyError("群组不存在")
        group.auto_relay = False
        group.status = "paused"
        self.repo.groups.update(group)
        if group.collaboration_id:
            self.pause_collaboration(group.collaboration_id)
        self.event_bus.emit("group", None, status="paused", group_id=group_id)

    async def resume_group(self, group_id: str) -> None:
        group = self.repo.groups.get(group_id)
        if group is None:
            raise KeyError("群组不存在")
        if group.collaboration_id:
            await self.resume_collaboration(group.collaboration_id)
        group.auto_relay = True
        group.status = "active"
        self.repo.groups.update(group)
        self.event_bus.emit("group", None, status="resumed", group_id=group_id)

    def stop_group(self, group_id: str, reason: str = "用户停止群组") -> None:
        group = self.repo.groups.get(group_id)
        if group is None:
            raise KeyError("群组不存在")
        if group.collaboration_id:
            self.stop_collaboration(group.collaboration_id, reason=reason)
        self._finish_group(group, reason, status="stopped")
