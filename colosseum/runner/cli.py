from __future__ import annotations

import argparse
import faulthandler
import os
import signal
import sys
import threading
from importlib import import_module
from pathlib import Path
from typing import TYPE_CHECKING, NoReturn

if TYPE_CHECKING:
    from collections.abc import Callable

    from colosseum.context import RuntimeContext

from colosseum.config import ConfigError
from colosseum.paths import absolute_path
from colosseum.runner.run_options import (
    RunOptions,
    RunOptionsError,
    resolve_execution_mode,
    resolve_input_path,
    validate_run_flags,
)
from colosseum.runner.runtime import OutputNotWritableError

from .session import INTERRUPTION_REASON
from .single_run import _run_single_test
from .suite import run_suite
from .suite_toml import SuiteError

_DESCRIPTION = "Colosseum test automation: run Python test scripts and suites with configuration."
_EPILOG = """examples:
  colosseum run my_test.py -g config.toml
  colosseum run-suite suite.toml -g config.toml -d
  colosseum run my_test.py --dry-run -g config.toml
  colosseum run-suite suite.toml --dry-run -g config.toml
  colosseum run-suite suite.toml -g config.toml --profile
  colosseum run-suite suite.toml -g config.toml --no-sleep
  colosseum --gui
"""


def _add_shared_run_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "-i",
        "--input-dir",
        dest="input_dir",
        metavar="PATH",
        type=Path,
        help="Base directory for the positional test or suite path",
    )
    parser.add_argument(
        "-o",
        "--output-dir",
        dest="output_dir",
        metavar="PATH",
        type=Path,
        help="Directory where timestamped run output folders are created",
    )
    parser.add_argument(
        "-g",
        "--config",
        dest="config_path",
        metavar="PATH",
        help="TOML configuration consumed by installed plugins",
    )
    parser.add_argument(
        "-m",
        "--metadata",
        dest="metadata_path",
        metavar="PATH",
        help="Metadata YAML (test_metadata block)",
    )
    parser.add_argument(
        "--parameters",
        dest="parameters_path",
        metavar="PATH",
        type=Path,
        help="Parameters TOML (limits and per-key kwargs) for this run or suite",
    )
    parser.add_argument(
        "--report",
        dest="reports",
        action="append",
        default=None,
        metavar="NAME",
        help="Enable a report listener (wats, junit); repeatable. Replaces [colosseum.reports]",
    )
    parser.add_argument(
        "-d",
        "--debug",
        action="store_true",
        help="Include DEBUG logs on stdout",
    )
    parser.add_argument(
        "--no-artifacts",
        action="store_true",
        help="Skip outputs/, debug.log, and on-disk execution.sqlite (utility/script mode)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help=(
            "Walk each script, check procedure structure, and log decorated calls "
            "without running them unless their dry_run policy says so"
        ),
    )
    parser.add_argument(
        "--profile",
        action="store_true",
        help=(
            "Profile the run with pyinstrument; write profile.html to the output "
            "directory (text only with --no-artifacts). Requires developer install "
            "(pip install -r requirements.txt)"
        ),
    )
    parser.add_argument(
        "--no-sleep",
        action="store_true",
        help=("Prevent system sleep until the run or suite completes (screen may still blank or lock)"),
    )


def _add_execution_mode_options(
    parser: argparse.ArgumentParser,
    *,
    allow_verify_only: bool,
) -> None:
    mode_choices: tuple[str, ...] = ("full", "procedure", "verify_only") if allow_verify_only else ("full", "procedure")
    parser.add_argument(
        "--mode",
        dest="execution_mode",
        choices=mode_choices,
        default=None,
        help=(
            "Execution mode: full (default), procedure, or verify_only"
            if allow_verify_only
            else "Execution mode: full (default) or procedure"
        ),
    )
    parser.add_argument(
        "-p",
        "--procedure",
        action="store_true",
        help="Alias for --mode procedure (commands/measurements only; skip verifications)",
    )
    if allow_verify_only:
        parser.add_argument(
            "-u",
            "--use-previous-output",
            dest="previous_output_dir",
            metavar="PATH",
            type=Path,
            help="Import prior measurements/commands and re-run verifications (verify_only)",
        )


def _add_run_only_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--show-faults",
        action="store_true",
        help="Enable faulthandler crash dumps for this run",
    )
    _add_execution_mode_options(parser, allow_verify_only=True)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="colosseum",
        description=_DESCRIPTION,
        epilog=_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--gui", action="store_true", help="Launch the desktop GUI runner")
    sub = parser.add_subparsers(dest="command", required=False)

    run_parser = sub.add_parser(
        "run",
        help="Run a single Python test file",
        description="Initialize runtime, call the script's main(), and finalize with col.endex().",
    )
    run_parser.add_argument(
        "test_file",
        help="Path to the Python test script",
    )
    _add_shared_run_options(run_parser)
    _add_run_only_options(run_parser)

    suite_parser = sub.add_parser(
        "run-suite",
        help="Run a suite TOML (setup, tests, teardown)",
        description=("Run setup scripts, test scripts, and teardown scripts in one output directory."),
    )
    suite_parser.add_argument("suite_file", help="Path to the suite TOML file")
    _add_shared_run_options(suite_parser)
    _add_execution_mode_options(suite_parser, allow_verify_only=False)

    help_parser = sub.add_parser(
        "help",
        help="Show help for colosseum or a subcommand",
        description="Print usage for colosseum or a specific subcommand.",
    )
    help_parser.add_argument(
        "topic",
        nargs="?",
        choices=("run", "run-suite"),
        help="Subcommand to describe (default: top-level usage)",
    )
    return parser


def _print_help(parser: argparse.ArgumentParser, topic: str | None = None) -> None:
    if topic is None:
        parser.print_help()
        return
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            subparser = action.choices.get(topic)
            if subparser is not None:
                subparser.print_help()
                return
    parser.error(f"unknown help topic: {topic}")


def _shared_run_options(
    args: argparse.Namespace,
    *,
    command: str,
) -> RunOptions:
    """Resolve mode flags before any output-directory allocation."""
    previous_raw = getattr(args, "previous_output_dir", None)
    previous_path = absolute_path(previous_raw) if previous_raw is not None else None
    parameters_raw = getattr(args, "parameters_path", None)
    parameters_path = absolute_path(parameters_raw) if parameters_raw is not None else None
    dry_run = bool(getattr(args, "dry_run", False))
    validate_run_flags(
        dry_run=dry_run,
        mode=getattr(args, "execution_mode", None),
        procedure=bool(getattr(args, "procedure", False)),
        previous_output=previous_path,
        no_artifacts=bool(getattr(args, "no_artifacts", False)),
    )
    execution_mode, previous_output_dir = resolve_execution_mode(
        command=command,  # type: ignore[arg-type]
        mode=getattr(args, "execution_mode", None),
        procedure=bool(getattr(args, "procedure", False)),
        previous_output=previous_path,
    )

    outputs_root = None
    if getattr(args, "output_dir", None) is not None:
        outputs_root = absolute_path(args.output_dir)
    report_cli = getattr(args, "reports", None)
    return RunOptions(
        input_dir=absolute_path(args.input_dir) if getattr(args, "input_dir", None) else None,
        outputs_root=outputs_root,
        execution_mode=execution_mode,
        previous_output_dir=previous_output_dir,
        show_faults=bool(getattr(args, "show_faults", False)),
        parameters_path=parameters_path,
        report_cli=list(report_cli) if report_cli is not None else None,
        dry_run=dry_run,
    )


def _maybe_enable_faulthandler(*, show_faults: bool) -> None:
    if show_faults:
        faulthandler.enable()


def _exit_with_message(message: str) -> NoReturn:
    print(message, file=sys.stderr)
    raise SystemExit(1) from None


def _dispatch_run(args: argparse.Namespace) -> int:
    try:
        run_options = _shared_run_options(args, command="run")
    except RunOptionsError as exc:
        _exit_with_message(str(exc))
    _maybe_enable_faulthandler(show_faults=run_options.show_faults)
    test_path = resolve_input_path(run_options.input_dir, args.test_file)
    if not test_path.exists():
        _exit_with_message(f"Test file not found: {test_path}")
    try:
        _run_single_test(
            test_path,
            args.config_path,
            getattr(args, "metadata_path", None),
            debug=bool(args.debug),
            no_artifacts=bool(getattr(args, "no_artifacts", False)),
            run_options=run_options,
        )
    except (ConfigError, OutputNotWritableError) as exc:
        _exit_with_message(str(exc))
    return 0


def _dispatch_run_suite(args: argparse.Namespace) -> int:
    try:
        run_options = _shared_run_options(args, command="run-suite")
    except RunOptionsError as exc:
        _exit_with_message(str(exc))
    suite_path = resolve_input_path(run_options.input_dir, args.suite_file)
    if not suite_path.exists():
        _exit_with_message(f"Suite file not found: {suite_path}")
    try:
        config = absolute_path(args.config_path) if args.config_path else None
        run_suite(
            suite_path,
            config,
            metadata_path=absolute_path(args.metadata_path) if args.metadata_path else None,
            debug=bool(args.debug),
            no_artifacts=bool(getattr(args, "no_artifacts", False)),
            run_options=run_options,
        )
    except (ConfigError, SuiteError, OutputNotWritableError) as exc:
        _exit_with_message(str(exc))
    return 0


def _wrap_dispatch(
    action: Callable[[], int],
    *,
    profile: bool,
    no_sleep: bool,
    no_artifacts: bool,
) -> int:
    """Apply optional ``--profile`` / ``--no-sleep`` wraps around a dispatch call."""
    wrapped = action
    if profile:
        from colosseum.runner.profiling import run_with_profile

        profile_action = wrapped

        def wrapped() -> int:
            return run_with_profile(profile_action, no_artifacts=no_artifacts)

    if no_sleep:
        from colosseum.runner.keep_awake import run_with_no_sleep

        awake_action = wrapped

        def wrapped() -> int:
            return run_with_no_sleep(awake_action)

    return _run_interruptibly(wrapped)


def _active_context() -> RuntimeContext | None:
    from colosseum.context import get_context

    try:
        return get_context()
    except RuntimeError:
        return None


def _watch_stop_marker(path: Path, finished: threading.Event, main_thread_id: int) -> None:
    while not finished.is_set():
        if path.exists():
            if sys.platform == "win32":
                signal.raise_signal(signal.SIGINT)
            else:
                signal.pthread_kill(main_thread_id, signal.SIGINT)
            return
        finished.wait(0.1)


def _interrupt_exit_code(previous: RuntimeContext | None) -> int:
    ctx = _active_context()
    if ctx is not None and ctx is not previous and ctx.finalized and ctx.final_exit_code is not None:
        return ctx.final_exit_code
    print(f"Overall result: INCOMPLETE (exit 1) - {INTERRUPTION_REASON}", file=sys.stderr)
    return 1


def _run_interruptibly(action: Callable[[], int]) -> int:
    if threading.current_thread() is not threading.main_thread():
        return action()
    previous = _active_context()
    try:
        return _run_with_interrupt_handlers(action, previous)
    except KeyboardInterrupt:
        return _interrupt_exit_code(previous)


def _run_with_interrupt_handlers(action: Callable[[], int], previous: RuntimeContext | None) -> int:
    def interrupt(_signum: int, _frame: object) -> NoReturn:
        ctx = _active_context()
        if ctx is not None and ctx is not previous and not ctx.finalized:
            ctx.session.cancel_requested = True
        raise KeyboardInterrupt

    finished = threading.Event()
    handlers = {}
    watcher = None

    try:
        for sig in (signal.SIGINT, signal.SIGTERM, getattr(signal, "SIGBREAK", None)):
            if sig is not None:
                handlers[sig] = signal.signal(sig, interrupt)
        if stop_path := os.environ.get("COLOSSEUM_GUI_STOP_FILE"):
            marker = Path(stop_path)
            if marker.exists():
                raise KeyboardInterrupt
            watcher = threading.Thread(
                target=_watch_stop_marker, args=(marker, finished, threading.get_ident()), daemon=True,
            )
            watcher.start()
        return action()
    finally:
        finished.set()
        try:
            if watcher is not None and watcher.ident is not None:
                watcher.join()
        finally:
            for sig, handler in handlers.items():
                signal.signal(sig, handler)


def _hide_owned_windows_console() -> None:
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        kernel = ctypes.WinDLL("kernel32")
        user = ctypes.WinDLL("user32")
        kernel.GetConsoleProcessList.argtypes = [ctypes.POINTER(wintypes.DWORD), wintypes.DWORD]
        kernel.GetConsoleProcessList.restype = wintypes.DWORD
        kernel.GetConsoleWindow.restype = wintypes.HWND
        user.IsWindowVisible.argtypes = [wintypes.HWND]
        user.IsWindowVisible.restype = wintypes.BOOL
        user.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        user.ShowWindow.restype = wintypes.BOOL

        process_id = wintypes.DWORD()
        count = kernel.GetConsoleProcessList(ctypes.byref(process_id), 1)
        if count != 1 or process_id.value != os.getpid():
            return
        window = kernel.GetConsoleWindow()
        if window and user.IsWindowVisible(window):
            user.ShowWindow(window, 0)  # SW_HIDE


def _frozen_gui() -> int | None:
    try:
        gui_main = import_module("colosseum_extensions.ui.app").main
    except ModuleNotFoundError as exc:
        if exc.name not in {"colosseum_extensions", "colosseum_extensions.ui", "colosseum_extensions.ui.app"}:
            raise
        return None
    _hide_owned_windows_console()
    return int(gui_main())


def run_cli(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.gui:
        try:
            gui_main = import_module("colosseum_extensions.ui.app").main
        except ModuleNotFoundError as exc:
            if exc.name not in {"colosseum_extensions", "colosseum_extensions.ui", "colosseum_extensions.ui.app"}:
                raise
            print("The desktop UI is not installed. Install colosseum-extensions to use --gui.", file=sys.stderr)
            return 1
        return int(gui_main())

    if args.command is None:
        if getattr(sys, "frozen", False) and not (argv if argv is not None else sys.argv[1:]):
            result = _frozen_gui()
            if result is not None:
                return result
        _print_help(parser)
        return 0

    if args.command == "help":
        _print_help(parser, getattr(args, "topic", None))
        return 0

    profile = bool(getattr(args, "profile", False))
    no_sleep = bool(getattr(args, "no_sleep", False))
    no_artifacts = bool(getattr(args, "no_artifacts", False))

    if args.command == "run":
        return _wrap_dispatch(
            lambda: _dispatch_run(args),
            profile=profile,
            no_sleep=no_sleep,
            no_artifacts=no_artifacts,
        )

    if args.command == "run-suite":
        return _wrap_dispatch(
            lambda: _dispatch_run_suite(args),
            profile=profile,
            no_sleep=no_sleep,
            no_artifacts=no_artifacts,
        )

    parser.error(f"Unknown command: {args.command}")
    raise SystemExit(2)


def main(argv: list[str] | None = None) -> None:
    if getattr(sys, "frozen", False):
        for stream in (sys.stdout, sys.stderr):
            if hasattr(stream, "reconfigure"):
                stream.reconfigure(line_buffering=True, write_through=True)
    try:
        sys.exit(run_cli(argv))
    except SystemExit as exc:
        raise exc


if __name__ == "__main__":
    main()
