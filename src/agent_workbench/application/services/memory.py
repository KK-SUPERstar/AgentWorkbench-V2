"""Memory domain facade (application layer).

Named ``MemoryDomainService`` to avoid confusion with
``runtime.memory.MemoryService``, which is the storage/retrieval engine. R4 will
converge the two into one read/write path; until then this class only fronts the
application-level operations.
"""

from __future__ import annotations

from agent_workbench.application.service_base import ServiceBase


class MemoryDomainService(ServiceBase):
    """Owns memory records, spaces, grants, members and settings operations."""

    domain = "memory"

