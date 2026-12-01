"""Task domain: tasks, budgets, deliveries, recovery and verification."""

from __future__ import annotations

from agent_workbench.application.service_base import ServiceBase


class TaskService(ServiceBase):
    """Owns task lifecycle, budget aggregation and uncertain-delivery handling.

    Skeleton in R2.1; bodies move here in the R2.2 batch without edits.
    """

    domain = "task"

