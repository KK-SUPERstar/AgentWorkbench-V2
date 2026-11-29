from __future__ import annotations

from dataclasses import dataclass

from agent_workbench.storage.database import Database

MIGRATIONS: list[tuple[int, str]] = [
    (
        1,
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version INTEGER PRIMARY KEY,
            applied_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS secrets (
            id TEXT PRIMARY KEY,
            ciphertext BLOB NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS model_configs (
            id TEXT PRIMARY KEY,
            display_name TEXT NOT NULL,
            provider TEXT NOT NULL,
            base_url TEXT NOT NULL DEFAULT '',
            model_id TEXT NOT NULL,
            credential_ref TEXT,
            context_limit INTEGER NOT NULL DEFAULT 128000,
            max_output INTEGER NOT NULL DEFAULT 8192,
            timeout_s REAL NOT NULL DEFAULT 180,
            params_json TEXT NOT NULL DEFAULT '{}',
            capabilities_json TEXT NOT NULL DEFAULT '{}',
            enabled INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS sessions (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            model_config_id TEXT NOT NULL REFERENCES model_configs(id) ON DELETE RESTRICT,
            model_snapshot_json TEXT NOT NULL,
            workspace_path TEXT,
            system_prompt TEXT NOT NULL DEFAULT '',
            permissions_json TEXT NOT NULL DEFAULT '{"read":true,"write":false,"terminal":false,"dangerous":false}',
            memory_enabled INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'idle',
            archived INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_sessions_model ON sessions(model_config_id);
        CREATE INDEX IF NOT EXISTS idx_sessions_archived ON sessions(archived, updated_at);

        CREATE TABLE IF NOT EXISTS turns (
            id TEXT PRIMARY KEY,
            session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
            seq INTEGER NOT NULL,
            trigger TEXT NOT NULL,
            collaboration_id TEXT,
            source_delivery_id TEXT,
            status TEXT NOT NULL DEFAULT 'queued',
            error TEXT,
            usage_json TEXT,
            started_at TEXT,
            finished_at TEXT,
            created_at TEXT NOT NULL,
            UNIQUE(session_id, seq)
        );
        CREATE INDEX IF NOT EXISTS idx_turns_session ON turns(session_id, seq);

        CREATE TABLE IF NOT EXISTS messages (
            id TEXT PRIMARY KEY,
            session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
            turn_id TEXT REFERENCES turns(id) ON DELETE SET NULL,
            seq INTEGER NOT NULL,
            role TEXT NOT NULL,
            kind TEXT NOT NULL,
            content TEXT NOT NULL DEFAULT '',
            metadata_json TEXT,
            created_at TEXT NOT NULL,
            UNIQUE(session_id, seq)
        );
        CREATE INDEX IF NOT EXISTS idx_messages_session ON messages(session_id, seq);

        CREATE TABLE IF NOT EXISTS tool_calls (
            id TEXT PRIMARY KEY,
            session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
            turn_id TEXT REFERENCES turns(id) ON DELETE SET NULL,
            call_id TEXT NOT NULL,
            tool_name TEXT NOT NULL,
            args_json TEXT,
            status TEXT NOT NULL DEFAULT 'running',
            stdout TEXT,
            stderr TEXT,
            exit_code INTEGER,
            result_text TEXT,
            error TEXT,
            duration_ms INTEGER,
            attachment_path TEXT,
            created_at TEXT NOT NULL,
            finished_at TEXT,
            UNIQUE(session_id, call_id)
        );
        CREATE INDEX IF NOT EXISTS idx_tool_calls_turn ON tool_calls(turn_id);

        CREATE TABLE IF NOT EXISTS collaborations (
            id TEXT PRIMARY KEY,
            mode TEXT NOT NULL,
            initiator_session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
            partner_session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
            direction TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'running',
            max_deliveries INTEGER NOT NULL DEFAULT 20,
            delivery_count INTEGER NOT NULL DEFAULT 0,
            initial_task TEXT,
            stop_condition TEXT,
            ended_reason TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_collaborations_status ON collaborations(status);

        CREATE TABLE IF NOT EXISTS deliveries (
            id TEXT PRIMARY KEY,
            collaboration_id TEXT NOT NULL REFERENCES collaborations(id) ON DELETE CASCADE,
            sender_session_id TEXT NOT NULL,
            recipient_session_id TEXT NOT NULL,
            source_turn_id TEXT,
            causation_id TEXT,
            body TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'queued',
            attempt_count INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            claimed_at TEXT,
            completed_at TEXT,
            error TEXT,
            UNIQUE(collaboration_id, source_turn_id, recipient_session_id)
        );
        CREATE INDEX IF NOT EXISTS idx_deliveries_recipient ON deliveries(recipient_session_id, status, created_at);

        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
        """,
    ),
    (
        2,
        """
        ALTER TABLE sessions ADD COLUMN adapter_type TEXT NOT NULL DEFAULT 'pydantic_ai';

        CREATE TABLE IF NOT EXISTS collaboration_members (
            collaboration_id TEXT NOT NULL REFERENCES collaborations(id) ON DELETE CASCADE,
            session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
            role TEXT NOT NULL DEFAULT 'member',
            created_at TEXT NOT NULL,
            PRIMARY KEY (collaboration_id, session_id)
        );

        CREATE TABLE IF NOT EXISTS collaboration_edges (
            id TEXT PRIMARY KEY,
            collaboration_id TEXT NOT NULL REFERENCES collaborations(id) ON DELETE CASCADE,
            source_session_id TEXT NOT NULL,
            target_session_id TEXT NOT NULL,
            forward_mode TEXT NOT NULL DEFAULT 'full',
            created_at TEXT NOT NULL,
            UNIQUE(collaboration_id, source_session_id, target_session_id)
        );
        CREATE INDEX IF NOT EXISTS idx_collab_edges_source
            ON collaboration_edges(collaboration_id, source_session_id);

        INSERT OR IGNORE INTO collaboration_members(collaboration_id, session_id, role, created_at)
            SELECT id, initiator_session_id, 'initiator', created_at FROM collaborations;
        INSERT OR IGNORE INTO collaboration_members(collaboration_id, session_id, role, created_at)
            SELECT id, partner_session_id, 'partner', created_at FROM collaborations;

        INSERT OR IGNORE INTO collaboration_edges(
            id, collaboration_id, source_session_id, target_session_id, forward_mode, created_at
        )
            SELECT lower(hex(randomblob(16))), id, initiator_session_id, partner_session_id,
                   'full', created_at FROM collaborations;
        INSERT OR IGNORE INTO collaboration_edges(
            id, collaboration_id, source_session_id, target_session_id, forward_mode, created_at
        )
            SELECT lower(hex(randomblob(16))), id, partner_session_id, initiator_session_id,
                   'full', created_at FROM collaborations WHERE direction='two_way';
        """,
    ),
    (
        3,
        """
        CREATE TABLE IF NOT EXISTS execution_events (
            id TEXT PRIMARY KEY,
            session_id TEXT,
            turn_id TEXT,
            task_id TEXT,
            collaboration_id TEXT,
            kind TEXT NOT NULL,
            tool_name TEXT,
            status TEXT,
            payload_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_exec_session_time
            ON execution_events(session_id, created_at);
        CREATE INDEX IF NOT EXISTS idx_exec_turn
            ON execution_events(turn_id);
        CREATE INDEX IF NOT EXISTS idx_exec_kind_time
            ON execution_events(kind, created_at);
        """,
    ),
]


@dataclass(frozen=True)
class MigrationResult:
    from_version: int
    to_version: int
    applied: list[int]


def current_version(db: Database) -> int:
    row = db.query_one("SELECT name FROM sqlite_master WHERE type='table' AND name='schema_migrations'")
    if row is None:
        return 0
    value = db.scalar("SELECT COALESCE(MAX(version), 0) FROM schema_migrations")
    return int(value or 0)


def apply_migrations(db: Database) -> MigrationResult:
    start = current_version(db)
    applied: list[int] = []
    for version, script in sorted(MIGRATIONS, key=lambda item: item[0]):
        if version <= start:
            continue
        with db.transaction() as conn:
            conn.executescript(script)
            conn.execute(
                "INSERT INTO schema_migrations(version, applied_at) VALUES (?, datetime('now'))",
                (version,),
            )
            applied.append(version)
    return MigrationResult(from_version=start, to_version=current_version(db), applied=applied)
