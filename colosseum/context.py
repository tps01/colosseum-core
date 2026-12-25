from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Any

from .database import DatabaseManager
from .results.aggregation import ResultAggregator
from .runner.run_options import ExecutionMode, RunOptions
from .runner.session import RunKind, RunSession

if TYPE_CHECKING:
    import logging
    from pathlib import Path

    from .config.loader import ConfigStore
    from .plugins.registry import PluginRegistry
else:
    SuiteSlotResult = object  # noqa: A001 — runtime placeholder for forward ref

_ACTIVE_CONTEXT: RuntimeContext | None = None


@dataclass
class RuntimeContext:
    config: ConfigStore | None
    output_dir: Path | None
    db: DatabaseManager
    logger: logging.Logger | None
    plugin_registry: PluginRegistry
    result_aggregator: ResultAggregator
    test_case_name: str
    suite_name: str | None
    config_path: Path | str | None
    framework_version: str
    phase: str = "test"
    finalized: bool = False
    final_exit_code: int | None = None
    debug_logging: bool = False
    no_artifacts: bool = False
    auto_finalize: bool = False
    runtime_ready: bool = False
    resource_cache: dict[str, Any] = field(default_factory=dict)
    config_warnings: list[str] = field(default_factory=list)
    suite_output_dir: Path | None = None
    suite_slot_results: list[Any] = field(default_factory=list)
    slot_finalized: bool = False
    interrupted: bool = False
    slot_affects_suite_result: bool = False
    suite_finalized: bool = False
    slot_script_path: Path | None = None
    active_script_path: Path | None = None
    slot_test_index: int | None = None
    slot_repeat_index: int | None = None
    slot_cycle_index: int | None = None
    metadata_yaml: dict[str, Any] = field(default_factory=dict)
    metadata_path: str | None = None
    started_at: datetime | None = None
    suite_started_at: datetime | None = None
    started_monotonic: float | None = None
    suite_started_monotonic: float | None = None
    run_options: RunOptions = field(default_factory=RunOptions)
    active_execution_mode: ExecutionMode = "full"
    session: RunSession = field(default_factory=RunSession)
    parameters_path: Path | None = None
    parameters_map: dict[str, dict[str, Any]] | None = None
    enabled_reports: frozenset[str] = field(default_factory=frozenset)
    auto_key_enabled: bool = False
    next_measurement_key: int = 0
    next_verification_key: int = 0
    auto_key_warned: bool = False
    # Measurements a dry-run log walk has already visited: domain, command, key, row_index.
    dry_run_measurements: set[tuple[str, str, str, int]] = field(default_factory=set)
    # Keys referenced by dry-run decorated calls or load_parameter.
    dry_run_keys_seen: set[str] = field(default_factory=set)
    # Platform, selected package versions, and input hashes for this run or suite.
    provenance: dict[str, object] | None = None

    def note_parameter_use(self, key: str) -> None:
        """Track explicit and decorated access through one dry-run usage boundary.

        :param key: Parameter section used by the current call.
        """
        if self.run_options.dry_run:
            self.dry_run_keys_seen.add(key)

    @property
    def suite_test_results(self) -> list[Any]:
        """The scored subset of the single slot-occurrence collection."""
        return [slot for slot in self.suite_slot_results if slot.affects_suite_result]

    @suite_test_results.setter
    def suite_test_results(self, slots: list[Any]) -> None:
        self.suite_slot_results = [slot for slot in self.suite_slot_results if not slot.affects_suite_result] + slots


def get_context() -> RuntimeContext:
    """Return the active runtime context.

    Plugins may rely on ``config``, ``output_dir``, ``db``, ``resource_cache`` and
    ``no_artifacts``; other fields are internal. Scripts should use ``col.run`` and
    ``col.suite`` instead.

    :raises RuntimeError: Before ``col.config.load_config()`` or ``colosseum run``
        starts the runtime.
    """
    if _ACTIVE_CONTEXT is None:
        raise RuntimeError(
            "Runtime is not initialized. Call col.config.load_config() or use `colosseum run`.",
        )
    return _ACTIVE_CONTEXT


def auto_key() -> None:
    """Number omitted measurement and verification keys for this procedure.

    Call near the top of ``main()``. Under ``colosseum run`` the runtime already
    exists. A direct script calls this after ``col.config.load_config()``. A
    second call does not restart the counters.

    The first omitted measurement key is ``"1"``, then ``"2"``, and so on.
    Verifications use a separate counter. The first assignment logs a warning
    that later verifications must use the same numeric keys or an explicit
    ``key=``.
    """
    ctx = get_context()
    if ctx.auto_key_enabled:
        return
    ctx.auto_key_enabled = True


def set_context(ctx: RuntimeContext) -> RuntimeContext:
    global _ACTIVE_CONTEXT
    _ACTIVE_CONTEXT = ctx
    return ctx


def _env_no_artifacts() -> bool:
    return os.environ.get("COLOSSEUM_NO_ARTIFACTS") == "1"


def apply_no_artifacts(ctx: RuntimeContext, *, no_artifacts: bool) -> None:
    """Enable no-artifacts mode before runtime bootstrap."""
    if not no_artifacts:
        return
    if ctx.runtime_ready or ctx.output_dir is not None:
        raise RuntimeError(
            "no_artifacts must be set before the runtime is bootstrapped "
            "(before the first col.* call or colosseum run output allocation).",
        )
    ctx.no_artifacts = True


def init_context(
    *,
    test_case_name: str,
    suite_name: str | None = None,
    config_path: Path | str | None = None,
    metadata_path: Path | str | None = None,
    no_artifacts: bool = False,
    auto_finalize: bool = False,
    run_options: RunOptions | None = None,
) -> RuntimeContext:
    from datetime import timezone

    from . import __version__
    from .paths import absolute_path
    from .plugins.registry import PluginRegistry, register_builtin_listeners

    options = run_options if run_options is not None else RunOptions()
    kind: RunKind = "suite" if suite_name is not None else "single"
    registry = PluginRegistry()
    register_builtin_listeners(registry)
    ctx = RuntimeContext(
        config=None,
        output_dir=None,
        db=DatabaseManager(),
        logger=None,
        plugin_registry=registry,
        result_aggregator=ResultAggregator(),
        test_case_name=test_case_name,
        suite_name=suite_name,
        config_path=config_path,
        framework_version=__version__,
        no_artifacts=no_artifacts or _env_no_artifacts(),
        auto_finalize=auto_finalize,
        metadata_path=str(absolute_path(metadata_path)) if metadata_path else None,
        started_at=datetime.now(timezone.utc).astimezone(),
        started_monotonic=time.monotonic(),
        run_options=options,
        active_execution_mode=options.execution_mode,
        session=RunSession(
            kind=kind,
            requested_execution_mode=options.execution_mode,
        ),
    )
    if auto_finalize:
        from .results.exit_policy import register_auto_finalize_hooks

        register_auto_finalize_hooks()
    return set_context(ctx)
