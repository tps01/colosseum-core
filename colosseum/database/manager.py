from __future__ import annotations

import json
import re
import sqlite3
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from colosseum.context import RuntimeContext
from .schema import SCHEMA_SQL
from .write_queue import DatabaseWriteQueue, WriteJob

_PLUGIN_TABLE_NAME = re.compile(r"^plugin_[A-Za-z0-9_]+$")

_TABLE_SELECT_SQL = {
    "run_metadata": "SELECT * FROM run_metadata",
    "measurements": "SELECT * FROM measurements",
    "verifications": "SELECT * FROM verifications",
    "events": "SELECT * FROM events",
    "commands": "SELECT * FROM commands",
    "provenance": "SELECT * FROM provenance",
    "verification_requirements": "SELECT * FROM verification_requirements",
    "run_result": "SELECT * FROM run_result",
    "suite_slot_results": "SELECT * FROM suite_slot_results",
}
_TABLE_COUNT_SQL = {
    "run_metadata": "SELECT COUNT(*) FROM run_metadata",
    "measurements": "SELECT COUNT(*) FROM measurements",
    "verifications": "SELECT COUNT(*) FROM verifications",
    "events": "SELECT COUNT(*) FROM events",
    "commands": "SELECT COUNT(*) FROM commands",
    "provenance": "SELECT COUNT(*) FROM provenance",
}
_TABLE_COUNT_KEY_SQL = {
    "run_metadata": "SELECT COUNT(*) FROM run_metadata WHERE key = ?",
    "measurements": "SELECT COUNT(*) FROM measurements WHERE key = ?",
    "verifications": "SELECT COUNT(*) FROM verifications WHERE key = ?",
    "events": "SELECT COUNT(*) FROM events WHERE key = ?",
    "commands": "SELECT COUNT(*) FROM commands WHERE key = ?",
}


@dataclass
class MeasurementRow:
    """Measurement write/read row. ``id`` is set when loaded from SQLite."""

    domain: str
    command: str
    key: str
    row_index: int = 0
    value: Any = None
    units: str | None = None
    artifact_path: str | None = None
    status: str = "PASS"
    timestamp: str = ""
    id: int | None = None


@dataclass
class VerificationRow:
    """Verification write/read row. ``id`` is set when loaded from SQLite."""

    domain: str
    command: str
    key: str
    expected: Any = None
    actual: Any = None
    tolerance: float | str | None = None
    compare_op: str | None = None
    status: str = "PASS"
    optional: bool = False
    message: str | None = ""
    description: str | None = None
    timestamp: str = ""
    id: int | None = None
    requirements: list[str] = field(default_factory=list)


@dataclass
class CommandRow:
    domain: str
    command: str
    key: str = ""
    result: Any = None
    status: str = "PASS"
    optional: bool = False
    message: str = ""
    cause: str = ""
    timestamp: str = ""
    id: int | None = None


CommandRecord = CommandRow


@dataclass
class RunMetadataRecord:
    """One run metadata row."""

    key: str
    value: str


MeasurementRecord = MeasurementRow
VerificationRecord = VerificationRow

_ALLOWED_TABLES = frozenset(_TABLE_SELECT_SQL)


def is_allowed_table(name: str) -> bool:
    return name in _ALLOWED_TABLES or bool(_PLUGIN_TABLE_NAME.fullmatch(name))


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _cursor_rowid(cur: sqlite3.Cursor) -> int:
    rowid = cur.lastrowid
    if rowid is None:
        raise RuntimeError("INSERT did not return a row id")
    return int(rowid)


def _dumps_json(value: object) -> str:
    """Encode a user value. Non-JSON types such as ``datetime`` become ``str``."""
    return json.dumps(value, default=str)


def _loads_json(value: object) -> object | None:
    if value is None:
        return None
    if isinstance(value, (str, bytes, bytearray)):
        loaded: object = json.loads(value)
        return loaded
    raise TypeError(f"unexpected JSON column value: {type(value)!r}")


def _as_optional_tolerance(value: object) -> float | str | None:
    """Load a verification tolerance. Strings keep operator / ``+N`` / ``-N`` forms."""
    if value is None:
        return None
    if isinstance(value, bool):
        raise TypeError("bool is not a numeric tolerance")
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        return value
    raise TypeError(f"expected numeric or string tolerance, got {type(value)!r}")


def _as_int(value: object) -> int:
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    if isinstance(value, str):
        return int(value)
    raise TypeError(f"expected integer column value, got {type(value)!r}")


def _measurement_record(item: tuple[object, ...]) -> MeasurementRecord:
    return MeasurementRecord(
        id=_as_int(item[0]),
        domain=str(item[1]),
        command=str(item[2]),
        key=str(item[3]),
        row_index=_as_int(item[4]),
        value=_loads_json(item[5]),
        units=item[6],  # type: ignore[arg-type]
        artifact_path=item[7],  # type: ignore[arg-type]
        status=str(item[8]),
        timestamp=str(item[9]),
    )


def _verification_record(item: tuple[object, ...]) -> VerificationRecord:
    return VerificationRecord(
        id=_as_int(item[0]),
        domain=str(item[1]),
        command=str(item[2]),
        key=str(item[3]),
        expected=_loads_json(item[4]),
        actual=_loads_json(item[5]),
        tolerance=_as_optional_tolerance(_loads_json(item[6])),
        compare_op=item[7],  # type: ignore[arg-type]
        status=str(item[8]),
        optional=bool(item[9]),
        message=item[10],  # type: ignore[arg-type]
        description=item[11],  # type: ignore[arg-type]
        timestamp=str(item[12]),
    )


def _command_record(item: tuple[object, ...]) -> CommandRecord:
    return CommandRecord(
        id=_as_int(item[0]),
        domain=str(item[1]),
        command=str(item[2]),
        key=str(item[3]),
        result=_loads_json(item[4]),
        status=str(item[5]),
        optional=bool(item[6]),
        message=str(item[7] or ""),
        cause=str(item[8] or ""),
        timestamp=str(item[9]),
    )


def _active_ctx() -> RuntimeContext:
    from colosseum.context import get_context

    return get_context()


def read_measurements() -> list[MeasurementRecord]:
    """Return every measurement the current run or slot recorded, oldest first.

    For inspection only; ``col.endex()`` decides the result.

    :raises RuntimeError: Before the run's database exists.
    """
    ctx = _active_ctx()
    if not ctx.db.is_initialized():
        raise RuntimeError("Database is not initialized for this run")
    return ctx.db.fetch_all_measurements()


def read_verifications() -> list[VerificationRecord]:
    """Return every verification the current run or slot recorded, oldest first.

    For inspection only; ``col.endex()`` decides the result.

    :raises RuntimeError: Before the run's database exists.
    """
    ctx = _active_ctx()
    if not ctx.db.is_initialized():
        raise RuntimeError("Database is not initialized for this run")
    return ctx.db.fetch_all_verifications()


def read_run_metadata() -> list[RunMetadataRecord]:
    """Return the current run's metadata rows.

    :raises RuntimeError: Before the run's database exists.
    """
    ctx = _active_ctx()
    if not ctx.db.is_initialized():
        raise RuntimeError("Database is not initialized for this run")
    return ctx.db.fetch_run_metadata()


def read_table(name: str) -> list[dict[str, object]]:
    """Return all rows of an evidence table in the current run's database.

    :param name: Table name, for example ``events``.
    :raises RuntimeError: Before the run's database exists.
    :raises ValueError: For a table that is not readable this way.
    """
    ctx = _active_ctx()
    if not ctx.db.is_initialized():
        raise RuntimeError("Database is not initialized for this run")
    if is_allowed_table(name):
        return ctx.db.fetch_table_rows(name)
    raise ValueError(f"Unknown or disallowed table: {name}")


class DatabaseManager:
    def __init__(self) -> None:
        self._conn: sqlite3.Connection | None = None
        self.defer_commits: bool = False
        self._lock = threading.RLock()
        self._write_queue: DatabaseWriteQueue | None = None
        self._readonly: bool = False
        self._db_path: Path | None = None

    def _maybe_commit(self) -> None:
        if not self.defer_commits:
            self._require_conn().commit()

    def _queue_commit(self) -> None:
        """Commit used by the background writer (always commits the batch)."""
        if self._conn is not None:
            self._conn.commit()

    def flush(self) -> None:
        """Drain the write queue and commit pending writes."""
        self.drain()
        with self._lock:
            if self._conn is not None:
                self._conn.commit()

    def drain(self, *, timeout: float | None = 30.0) -> None:
        """Wait until queued listener writes are durable."""
        if self._write_queue is not None and self._write_queue.started:
            self._write_queue.drain(timeout=timeout)

    def _start_write_queue(self) -> None:
        if self._readonly or self._write_queue is not None:
            return
        self._write_queue = DatabaseWriteQueue(
            lock=self._lock,
            commit=self._queue_commit,
            rollback=self._require_conn().rollback,
        )
        self._write_queue.start()

    def initialize(self, db_path: Path) -> None:
        if self._conn is not None:
            return
        import os

        self.defer_commits = os.environ.get("COLOSSEUM_DEFER_DB_COMMITS") == "1"
        self._readonly = False
        self._db_path = Path(db_path)
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        # One transaction: each autocommitted CREATE is its own disk sync (slow on Windows).
        self._conn.executescript(f"BEGIN;\n{SCHEMA_SQL}\nCOMMIT;")
        self._start_write_queue()

    def open_readonly(self, db_path: Path) -> None:
        if self._conn is not None:
            raise RuntimeError("Database connection already open")
        from colosseum.paths import absolute_path, sqlite_readonly_uri

        resolved = absolute_path(db_path)
        if not resolved.is_file():
            raise FileNotFoundError(f"Database not found: {resolved}")
        self._db_path = resolved
        uri = sqlite_readonly_uri(resolved)
        self._readonly = True
        self._conn = sqlite3.connect(uri, uri=True, check_same_thread=False)
        self._conn.execute("PRAGMA query_only = ON")

    def is_initialized(self) -> bool:
        return self._conn is not None

    def _stop_write_queue(self) -> BaseException | None:
        failure: BaseException | None = None
        try:
            if self._write_queue is not None:
                self._write_queue.stop()
        except BaseException as exc:  # noqa: BLE001 — close after a stopped writer failed
            if self._write_queue is not None and self._write_queue.started:
                raise
            failure = exc
        finally:
            if self._write_queue is not None and not self._write_queue.started:
                self._write_queue = None
        return failure

    def _close_connection(self, failure: BaseException | None) -> None:
        with self._lock:
            if self._conn is not None:
                try:
                    if self.defer_commits and failure is None:
                        self._conn.commit()
                except BaseException as exc:  # noqa: BLE001 - release after commit failure
                    failure = exc
                try:
                    self._conn.close()
                except BaseException as exc:  # noqa: BLE001 - retain a recoverable handle
                    if failure is not None:
                        raise failure from exc
                    raise
                else:
                    self._conn = None
                    self._db_path = None
                    self.defer_commits = False
                    self._readonly = False
        if failure is not None:
            raise failure

    def close(self) -> None:
        failure = self._stop_write_queue()
        self._close_connection(failure)

    def _require_conn(self) -> sqlite3.Connection:
        if self._conn is None:
            raise RuntimeError("Database not initialized")
        return self._conn

    def _execute_insert(self, sql: str, params: tuple[object, ...]) -> int:
        with self._lock:
            cur = self._require_conn().execute(sql, params)
            self._maybe_commit()
            return _cursor_rowid(cur)

    def _insert_measurement_unlocked(self, row: MeasurementRow) -> int:
        ts = row.timestamp or _utc_now()
        cur = self._require_conn().execute(
            """
            INSERT INTO measurements
            (domain, command, key, row_index, value_json, units, artifact_path, status, timestamp)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                row.domain,
                row.command,
                row.key,
                row.row_index,
                _dumps_json(row.value),
                row.units,
                row.artifact_path,
                row.status,
                ts,
            ),
        )
        return _cursor_rowid(cur)

    def insert_measurement(self, row: MeasurementRow) -> int:
        """Insert a measurement synchronously (script / decorator path)."""
        with self._lock:
            rowid = self._insert_measurement_unlocked(row)
            self._maybe_commit()
            return rowid

    def enqueue_measurement(self, row: MeasurementRow) -> None:
        """Queue a measurement from any thread (e.g. GNSS listener).

        Non-blocking. Durability is ensured by :meth:`drain` / :meth:`flush` /
        :meth:`close`. When the write queue is not running (test helpers),
        inserts synchronously under the lock.
        """
        if self._readonly:
            raise RuntimeError("Database is read-only")
        if self._write_queue is None or not self._write_queue.started:
            self.insert_measurement(row)
            return

        def apply() -> None:
            self._insert_measurement_unlocked(row)

        self._write_queue.put(WriteJob(apply=apply))

    def insert_command(self, row: CommandRow) -> int:
        ts = row.timestamp or _utc_now()
        return self._execute_insert(
            """
            INSERT INTO commands
            (domain, command, key, result_json, status, optional, message, cause, timestamp)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                row.domain,
                row.command,
                row.key,
                _dumps_json(row.result),
                row.status,
                1 if row.optional else 0,
                row.message,
                row.cause,
                ts,
            ),
        )

    def insert_verification(self, row: VerificationRow) -> int:
        ts = row.timestamp or _utc_now()
        with self._lock:
            conn = self._require_conn()
            if not conn.in_transaction:
                conn.execute("BEGIN")
            conn.execute("SAVEPOINT verification")
            try:
                cur = conn.execute(
                    """
            INSERT INTO verifications
            (domain, command, key, expected_json, actual_json, tolerance_json, compare_op,
             status, optional, message, description, timestamp)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
                    (
                        row.domain,
                        row.command,
                        row.key,
                        _dumps_json(row.expected),
                        _dumps_json(row.actual),
                        _dumps_json(row.tolerance),
                        row.compare_op,
                        row.status,
                        1 if row.optional else 0,
                        row.message,
                        row.description,
                        ts,
                    ),
                )
                rowid = _cursor_rowid(cur)
                conn.executemany(
                    "INSERT INTO verification_requirements VALUES (?, ?, ?)",
                    [(rowid, requirement, index) for index, requirement in enumerate(row.requirements)],
                )
            except Exception:
                conn.execute("ROLLBACK TO verification")
                raise
            finally:
                conn.execute("RELEASE verification")
            self._maybe_commit()
            return rowid

    def store_result(
        self,
        payload: dict[str, Any] | None,
        *,
        kind: str,
        slots: list[dict[str, Any]] | None = None,
    ) -> None:
        """Persist the finalized result and its status and exit-code metadata together.

        :param payload: Compact completed result, or None when publishing only slots.
        :param kind: Single run, suite slot, or suite container.
        :param slots: Completed suite occurrences to replace by occurrence ID.
        """
        with self._lock:
            conn = self._require_conn()
            with conn:
                if payload is not None:
                    conn.execute(
                        "INSERT OR REPLACE INTO run_result VALUES (1, ?, ?, ?, ?, 1, ?)",
                        (
                            kind,
                            payload["overall_result"],
                            payload["exit_code"],
                            payload["end_time_utc"],
                            _dumps_json(payload),
                        ),
                    )
                    conn.executemany(
                        "INSERT OR REPLACE INTO run_metadata VALUES (?, ?)",
                        [
                            (
                                "overall_status",
                                str(payload.get("stored_status", payload["overall_result"])),
                            ),
                            ("exit_code", str(payload["exit_code"])),
                        ],
                    )
                for slot in slots or []:
                    conn.execute(
                        "INSERT OR REPLACE INTO suite_slot_results VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (
                            slot["slot_id"],
                            slot["phase"],
                            slot["script"],
                            slot["output_directory"],
                            slot["test_index"],
                            slot["repeat_index"],
                            slot["cycle_index"],
                            int(slot["affects_suite_result"]),
                            slot["overall_result"],
                            slot["exit_code"],
                            _dumps_json(slot["result"]),
                        ),
                    )

    @classmethod
    def persist_results(
        cls,
        path: Path,
        payload: dict[str, Any] | None,
        *,
        kind: str,
        slots: list[dict[str, Any]] | None = None,
    ) -> None:
        """Publish completed results after live writers close.

        :param path: Existing evidence database; never create an empty file on failure.
        :param payload: Compact finalized result, or None for slot-only publication.
        :param kind: Result scope.
        :param slots: Suite occurrences to publish in the same transaction.
        """
        from colosseum.paths import absolute_path

        manager = cls()
        manager._conn = sqlite3.connect(absolute_path(path).as_uri() + "?mode=rw", uri=True)
        try:
            manager.store_result(payload, kind=kind, slots=slots)
        finally:
            manager.close()

    def insert_event(self, level: str, source: str, message: str) -> int:
        return self._execute_insert(
            "INSERT INTO events(level, source, message, timestamp) VALUES (?, ?, ?, ?)",
            (level, source, message, _utc_now()),
        )

    def insert_run_metadata(self, key: str, value: str) -> None:
        self._execute_insert(
            "INSERT OR REPLACE INTO run_metadata(key, value) VALUES (?, ?)",
            (key, value),
        )

    def insert_provenance(self, section: str, payload: object) -> None:
        """Store one provenance section. A later write of the same section replaces it."""
        self._execute_insert(
            "INSERT OR REPLACE INTO provenance(section, payload_json) VALUES (?, ?)",
            (section, json.dumps(payload, sort_keys=True)),
        )

    def get_measurement(
        self,
        domain: str,
        command: str,
        key: str,
        row_index: int = 0,
    ) -> MeasurementRow | None:
        with self._lock:
            conn = self._require_conn()
            cur = conn.execute(
                """
                SELECT id, domain, command, key, row_index, value_json, units,
                       artifact_path, status, timestamp
                FROM measurements WHERE domain=? AND command=? AND key=? AND row_index=?
                ORDER BY id DESC LIMIT 1
                """,
                (domain, command, key, row_index),
            )
            item = cur.fetchone()
            if item is None:
                return None
            return _measurement_record(item)

    def list_measurements(self, domain: str, command: str, key: str) -> list[MeasurementRow]:
        with self._lock:
            conn = self._require_conn()
            cur = conn.execute(
                """
                SELECT id, domain, command, key, row_index, value_json, units,
                       artifact_path, status, timestamp
                FROM measurements WHERE domain=? AND command=? AND key=? ORDER BY id ASC
                """,
                (domain, command, key),
            )
            return [_measurement_record(item) for item in cur.fetchall()]

    def fetch_all_measurements(self) -> list[MeasurementRecord]:
        with self._lock:
            conn = self._require_conn()
            cur = conn.execute(
                """
                SELECT id, domain, command, key, row_index, value_json, units,
                       artifact_path, status, timestamp
                FROM measurements ORDER BY id ASC
                """,
            )
            return [_measurement_record(item) for item in cur.fetchall()]

    def fetch_all_verifications(self) -> list[VerificationRecord]:
        with self._lock:
            conn = self._require_conn()
            cur = conn.execute(
                """
                SELECT id, domain, command, key, expected_json, actual_json, tolerance_json,
                       compare_op, status, optional, message, description, timestamp
                FROM verifications ORDER BY id ASC
                """,
            )
            rows = [_verification_record(item) for item in cur.fetchall()]
            # Older supported evidence predates requirement attachments.
            if (
                conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE name='verification_requirements'",
                ).fetchone()
                is None
            ):
                return rows
            by_id = {row.id: row for row in rows}
            for rowid, requirement in conn.execute(
                "SELECT verification_id, requirement_id FROM verification_requirements "
                "ORDER BY verification_id, ordinal",
            ):
                if rowid in by_id:
                    by_id[rowid].requirements.append(requirement)
            return rows

    def fetch_all_commands(self) -> list[CommandRecord]:
        with self._lock:
            conn = self._require_conn()
            cur = conn.execute(
                """
                SELECT id, domain, command, key, result_json, status, optional, message,
                       cause, timestamp
                FROM commands ORDER BY id ASC
                """,
            )
            return [_command_record(item) for item in cur.fetchall()]

    def resolve_artifact_path(self, stored: str | None) -> Path | None:
        """Resolve a stored artifact path against this database's run directory.

        Relative paths are joined to the directory that contains
        ``execution.sqlite``. When the row was imported, ``imported_from`` is
        the next place to look. A missing absolute path can be rebased when its
        former run directory is a sibling of the current run directory and both
        names share the same base after removing the result and collision suffixes.
        The rebased path must point to an existing file.
        """
        if not stored:
            return None
        from colosseum.database.artifact_paths import resolve_stored_artifact

        run_dir = self._db_path.parent if self._db_path is not None else Path.cwd()
        origin: Path | None = None
        if self.is_initialized():
            for item in self.fetch_run_metadata():
                if item.key == "imported_from" and item.value:
                    origin = Path(str(item.value))
                    break
        return resolve_stored_artifact(stored, run_dir=run_dir, import_origin=origin)

    def measurement_keys(self) -> set[str]:
        with self._lock:
            conn = self._require_conn()
            cur = conn.execute("SELECT DISTINCT key FROM measurements")
            return {str(row[0]) for row in cur.fetchall()}

    def fetch_run_metadata(self) -> list[RunMetadataRecord]:
        with self._lock:
            conn = self._require_conn()
            cur = conn.execute("SELECT key, value FROM run_metadata ORDER BY key ASC")
            return [RunMetadataRecord(key=item[0], value=item[1]) for item in cur.fetchall()]

    def fetch_table_rows(self, name: str) -> list[dict[str, object]]:
        query = _TABLE_SELECT_SQL.get(name)
        with self._lock:
            conn = self._require_conn()
            if query is None:
                if not _PLUGIN_TABLE_NAME.fullmatch(name):
                    raise ValueError(f"Invalid table name: {name}")
                exists = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                    (name,),
                ).fetchone()
                if exists is None:
                    raise ValueError(f"Unknown plugin table: {name}")
                # name matched _PLUGIN_TABLE_NAME; quote as identifier only.
                query = f'SELECT * FROM "{name}"'  # nosec B608
            cur = conn.execute(query)
            columns = [desc[0] for desc in cur.description]
            return [dict(zip(columns, row)) for row in cur.fetchall()]

    def count_rows(
        self,
        table: str,
        where: str = "",
        params: tuple[object, ...] = (),
    ) -> int:
        if where:
            if "".join(where.split()) != "key=?":
                raise ValueError("count_rows where must be 'key=?' with one bound parameter")
            if len(params) != 1:
                raise ValueError("count_rows where key=? requires exactly one parameter")
            query = _TABLE_COUNT_KEY_SQL.get(table)
        else:
            if params:
                raise ValueError("count_rows parameters require a where clause")
            query = _TABLE_COUNT_SQL.get(table)
        if query is None:
            raise ValueError(f"Invalid table name: {table}")
        with self._lock:
            conn = self._require_conn()
            cur = conn.execute(query, params)
            row = cur.fetchone()
            if row is None:
                return 0
            return int(row[0])


def initialize_database_if_needed(ctx: RuntimeContext) -> None:
    if not ctx.db.is_initialized():
        if ctx.no_artifacts:
            db_path = Path(":memory:")
        elif ctx.output_dir is None:
            raise RuntimeError("Output directory must be allocated before DB init")
        else:
            db_path = ctx.output_dir / "execution.sqlite"
        ctx.db.initialize(db_path)
        if ctx.logger is not None:
            ctx.logger.debug("Initialized execution database: %s", db_path)
        ctx.db.insert_run_metadata("test_case_name", ctx.test_case_name)
        ctx.db.insert_run_metadata("suite_name", ctx.suite_name or "")
        ctx.db.insert_run_metadata("config_path", str(ctx.config_path) if ctx.config_path else "")
