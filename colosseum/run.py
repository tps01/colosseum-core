"""Read-only facts about the running script or suite slot (``col.run``).

These describe the run; they never decide it. Use ``col.endex()`` for the verdict.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from .context import get_context
from .paths import absolute_path

if TYPE_CHECKING:
    from datetime import datetime


def name() -> str:
    """Return the test case name of the current script.

    :returns: Script stem, or the name the runner assigned to the slot.
    :rtype: str
    """
    return get_context().test_case_name


def script_path() -> Path | None:
    """Return the script being run.

    :returns: Absolute script path, or ``None`` when no script file is known
        (for example an interactive session).
    :rtype: Path | None
    """
    script = get_context().active_script_path
    if script is not None:
        return script
    main_file = getattr(sys.modules.get("__main__"), "__file__", None)
    return absolute_path(main_file) if main_file else None


def output_dir() -> Path | None:
    """Return the output folder of the current run, or of the current slot in a suite.

    The folder is renamed with ``-pass`` or ``-fail`` when the run finalizes, so do
    not keep this path for use after ``col.endex()``.

    :returns: The folder, or ``None`` in no-artifacts mode.
    :rtype: Path | None
    """
    from .runner.runtime import ensure_output_dir

    ctx = get_context()
    return None if ctx.no_artifacts else ensure_output_dir(ctx)


def kind() -> Literal["single", "suite"]:
    """Return ``single`` for a standalone run and ``suite`` inside a suite.

    :rtype: str
    """
    return get_context().session.kind


def phase() -> str:
    """Return the phase of the current script.

    :returns: ``setup``, ``test``, ``between_tests`` or ``teardown``. Always
        ``test`` outside a suite.
    :rtype: str
    """
    return get_context().phase


def is_dry_run() -> bool:
    """Return ``True`` when the run was started with ``--dry-run``.

    :rtype: bool
    """
    return get_context().run_options.dry_run


def started_at() -> datetime | None:
    """Return the local, timezone-aware start time of the current run or slot.

    :rtype: datetime | None
    """
    return get_context().started_at


def elapsed() -> float | None:
    """Return seconds since the current run or slot started, on a monotonic clock.

    :rtype: float | None
    """
    started = get_context().started_monotonic
    return None if started is None else time.monotonic() - started


def config_path() -> Path | None:
    """Return the config file in effect, or ``None`` when none is loaded.

    :rtype: Path | None
    """
    path = get_context().config_path
    return Path(path) if path else None


def parameters_path() -> Path | None:
    """Return the parameters file in effect, or ``None``.

    In a suite this is the last file of the slot's stack.

    :rtype: Path | None
    """
    return get_context().parameters_path


def metadata_path() -> Path | None:
    """Return the metadata YAML in effect, or ``None``.

    :rtype: Path | None
    """
    path = get_context().metadata_path
    return Path(path) if path else None


def outcome_so_far() -> Literal["PASS", "FAIL"]:
    """Return the provisional result of the evidence recorded so far.

    For logging and progress display only. Owed limits that are never measured
    are not counted yet, so the verdict can still change; only ``col.endex()``
    decides it. In a suite this covers the current slot.

    :rtype: str
    """
    return "PASS" if get_context().result_aggregator.overall_pass() else "FAIL"
