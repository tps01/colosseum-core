"""I-SUITE: run_suite phase behavior."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from colosseum.runner.suite import run_suite
from tests.support.helpers import (
    latest_suite_container,
    query_db,
    slot_dirs_matching,
)


def _run_suite_expect_exit(suite_path, core_config, isolated_cwd, code: int) -> None:
    with pytest.raises(SystemExit) as exc:
        run_suite(suite_path, core_config)
    assert exc.value.code == code


def _container_summary(container) -> dict:
    path = container / "summary.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _slot_with_stem(container, stem: str):
    matches = slot_dirs_matching(container, stem)
    assert matches, f"no slot dir matching {stem!r} under {container}"
    return matches[-1]


def test_suite_config_and_metadata_layers(isolated_cwd):
    root = isolated_cwd
    files = {
        "suite.toml": (
            'name = "layered"\nconfig = "suite-config.toml"\nmetadata = "suite.yaml"\n'
            'setup = ["phase.py"]\nteardown = ["phase.py"]\n'
            'tests = [{path = "checks/case.py", repeat_count = 2}]\n'
        ),
        "suite-config.toml": '[[bench.psu]]\nid = 3\n',
        "suite.yaml": 'test_metadata:\n  uut: suite\n  sub_units: []\n',
        "checks/config.toml": (
            '[[bench.psu]]\nid = 1\n[[bench.psu]]\nid = 2\n'
            '[[bench.relay]]\nid = 4\n[bench.dmm]\naddress = "declared"\n'
        ),
        "checks/metadata.yaml": 'uut: test\nserial_number: declared\n',
        "checks/loaded.toml": '[bench.dmm]\naddress = "script"\n[bench.scope]\nchannel = 1\n',
        "checks/loaded.yaml": 'location: script\nserial_number: script\nsub_units:\n  - pn: old\n',
        "phase.py": (
            'from colosseum.context import get_context\n'
            'def main():\n'
            '    ctx = get_context()\n'
            '    assert ctx.config.get_section("bench") == {"psu": [{"id": 3}]}\n'
            '    assert ctx.metadata_yaml == {"uut": "suite"}\n'
        ),
        "checks/case.py": (
            'import colosseum as col\n'
            'from colosseum.context import get_context\n'
            'def main():\n'
            '    ctx = get_context()\n'
            '    assert ctx.config.get_section("bench.psu") == [{"id": 3}]\n'
            '    assert ctx.config.get_section("bench.relay") == [{"id": 4}]\n'
            '    assert ctx.config.get_section("bench.scope") is None\n'
            '    class Connection:\n'
            '        closed = False\n'
            '        def close(self):\n'
            '            self.closed = True\n'
            '    conn = Connection()\n'
            '    ctx.resource_cache["connection"] = conn\n'
            '    col.config.load_config("loaded.toml", metadata_path="loaded.yaml")\n'
            '    assert conn.closed and not ctx.resource_cache\n'
            '    assert ctx.config.get_section("bench.dmm") == {"address": "declared"}\n'
            '    assert ctx.config.get_section("bench.scope") == {"channel": 1}\n'
            '    assert ctx.metadata_yaml == {"uut": "suite", "serial_number": "declared", "location": "script"}\n'
            '    conn = Connection()\n'
            '    ctx.resource_cache["connection"] = conn\n'
            '    col.config.load_config("loaded.toml", metadata_path="loaded.yaml", force=True)\n'
            '    assert conn.closed\n'
            '    assert ctx.config.get_section("bench.dmm") == {"address": "script"}\n'
            '    assert ctx.metadata_yaml["serial_number"] == "script"\n'
            '    col.config.load_config("loaded.toml", metadata_path="loaded.yaml")\n'
            '    assert ctx.config.get_section("bench.dmm") == {"address": "declared"}\n'
            '    assert ctx.metadata_yaml["serial_number"] == "declared"\n'
        ),
    }
    (root / "checks").mkdir()
    for name, content in files.items():
        (root / name).write_text(content, encoding="utf-8")

    _run_suite_expect_exit(root / "suite.toml", None, root, 0)
    container = latest_suite_container(root)
    summary = _container_summary(container)
    inputs = {(item["role"], Path(item["path"]).name) for item in summary["provenance"]["inputs"]}
    assert {("config", "suite-config.toml"), ("config", "config.toml"),
            ("metadata", "suite.yaml"), ("metadata", "metadata.yaml")} <= inputs
    slot = _slot_with_stem(container, "case")
    recorded = dict(query_db(slot, "SELECT key, value FROM run_metadata"))
    assert Path(recorded["config_path_script"]).name == "loaded.toml"
    assert Path(recorded["metadata_path_script"]).name == "loaded.yaml"


def test_suite_cli_only_files_remain_pinned(isolated_cwd):
    root = isolated_cwd
    (root / "config.toml").write_text('[bench]\nname = "sibling"\n', encoding="utf-8")
    (root / "metadata.yaml").write_text("uut: sibling\n", encoding="utf-8")
    (root / "cli.toml").write_text('[bench]\nname = "cli"\n', encoding="utf-8")
    (root / "cli.yaml").write_text("uut: cli\n", encoding="utf-8")
    (root / "case.py").write_text(
        'import colosseum as col\n'
        'def main():\n'
        '    assert col.config.load_config("missing.toml").get_section("bench") == {"name": "cli"}\n'
        '    assert col.config.load_metadata("missing.yaml") == {"uut": "cli"}\n',
        encoding="utf-8",
    )
    suite = root / "suite.toml"
    suite.write_text('name = "legacy"\ntests = ["case.py"]\n', encoding="utf-8")
    with pytest.raises(SystemExit) as exc:
        run_suite(suite, root / "cli.toml", metadata_path=root / "cli.yaml")
    assert exc.value.code == 0


def test_suite_cli_layers_replace_suite_paths_and_failed_test_still_runs_teardown(isolated_cwd):
    root = isolated_cwd
    (root / "entry.toml").write_text('[bench.psu]\naddress = "entry"\n[bench.dmm]\naddress = "entry"\n')
    (root / "cli.toml").write_text('[bench.psu]\naddress = "cli"\n')
    (root / "cli.yaml").write_text('uut: cli\n')
    (root / "test.yaml").write_text('uut: test\nrevision: test\n')
    (root / "bad.yaml").write_text('broken: [\n')
    (root / "case.py").write_text(
        'from colosseum.context import get_context\n'
        'def main():\n'
        '    ctx = get_context()\n'
        '    assert ctx.config.get_section("bench.psu") == {"address": "cli"}\n'
        '    assert ctx.config.get_section("bench.dmm") == {"address": "entry"}\n'
        '    assert ctx.metadata_yaml == {"uut": "cli", "revision": "test"}\n'
    )
    (root / "cleanup.py").write_text(
        'from pathlib import Path\n'
        'from colosseum.context import get_context\n'
        'def main():\n'
        '    ctx = get_context()\n'
        '    assert ctx.config.get_section("bench.dmm") is None\n'
        '    assert ctx.metadata_yaml == {"uut": "cli"}\n'
        '    Path("cleanup-ran").touch()\n'
    )
    suite = root / "suite.toml"
    suite.write_text(
        'name = "overrides"\nconfig = "unused.toml"\nmetadata = "unused.yaml"\n'
        'fail_fast = true\nteardown = ["cleanup.py"]\n'
        'tests = [{path = "case.py", config = "entry.toml", metadata = "test.yaml"},'
        '{path = "case.py", metadata = "bad.yaml"}]\n'
    )
    with pytest.raises(SystemExit) as exc:
        run_suite(suite, root / "cli.toml", metadata_path=root / "cli.yaml")
    assert exc.value.code == 1
    summary = _container_summary(latest_suite_container(root))
    assert [slot["overall_result"] for slot in summary["test_slots"]] == ["PASS", "FAIL"]
    assert (root / "cleanup-ran").is_file()


def test_suite_slot_summary_lists_passing_and_optional_verifications(isolated_cwd, core_config):
    script = isolated_cwd / "summary_check.py"
    script.write_text(
        "from colosseum.decorators import verification\n"
        "@verification\n"
        "def check(*, key): return key == 'good'\n"
        "def main():\n"
        "    check(key='good')\n"
        "    check(key='optional_bad', optional=True)\n",
        encoding="utf-8",
    )
    suite = isolated_cwd / "suite.toml"
    suite.write_text('name="summary"\ntests=["summary_check.py"]\n', encoding="utf-8")
    _run_suite_expect_exit(suite, core_config, isolated_cwd, 0)
    container = latest_suite_container(isolated_cwd)
    slot = _slot_with_stem(container, "summary_check")
    text = (slot / "summary.txt").read_text(encoding="utf-8")
    assert "[verification] [required]" in text and "key=good: PASS" in text
    assert "[verification] [optional]" in text and "key=optional_bad: FAIL" in text
    assert "Verifications:" not in (container / "summary.txt").read_text(encoding="utf-8")


def test_post_endex_decorator_does_not_leave_sibling_outputs(
    fixtures_dir,
    core_config,
    isolated_cwd,
) -> None:
    """A decorated call after endex() must not mint an unmarked outputs sibling."""
    suite = fixtures_dir / "suites" / "endex_then_verify.toml"
    _run_suite_expect_exit(suite, core_config, isolated_cwd, 1)
    outputs = isolated_cwd / "outputs"
    dirs = sorted(path for path in outputs.iterdir() if path.is_dir())
    assert len(dirs) == 1
    container = dirs[0]
    assert container.name.endswith("-fail")
    assert (container / "debug.log").is_file()
    assert (container / "summary.txt").is_file()
    assert (container / "execution.sqlite").is_file()
    unmarked = [path for path in dirs if not path.name.endswith(("-pass", "-fail"))]
    assert unmarked == []
    slot = _slot_with_stem(container, "endex_then_verify")
    assert json.loads((slot / "summary.json").read_text())["exit_code"] == 1
    metadata = dict(query_db(slot, "SELECT key,value FROM run_metadata"))
    assert metadata["overall_status"] == "FAIL"
    assert metadata["exit_code"] == "1"
    stored = query_db(slot, "SELECT overall_result,exit_code FROM run_result")
    assert stored == [("FAIL", 1)]
    manifest = query_db(container, "SELECT overall_result,exit_code FROM suite_slot_results")
    assert manifest == [("FAIL", 1)]


@pytest.mark.parametrize("no_artifacts", [False, True])
def test_suite_requirements_use_completed_facts_in_both_storage_modes(
    isolated_cwd,
    core_config,
    capsys,
    no_artifacts,
):
    from colosseum.context import get_context

    script = isolated_cwd / "check.py"
    script.write_text(
        "from colosseum.decorators import verification\n"
        "@verification\n"
        "def check(*, key): return False\n"
        "def main(): check(key='v', requirements=['REQ-1'], optional=True)\n",
        encoding="utf-8",
    )
    support = isolated_cwd / "setup.py"
    support.write_text(script.read_text().replace("REQ-1", "SUPPORT-ONLY"), encoding="utf-8")
    suite = isolated_cwd / "suite.toml"
    suite.write_text(
        'name="requirements"\nsetup=["setup.py"]\ntests=[{path="check.py", repeat_count=2}]\n',
        encoding="utf-8",
    )
    with pytest.raises(SystemExit) as exc:
        run_suite(suite, core_config, no_artifacts=no_artifacts)
    assert exc.value.code == 0  # Optional failures retain their existing exit policy.
    ctx = get_context()
    assert len(ctx.suite_slot_results) == 3
    assert len(ctx.suite_test_results) == 2
    assert "REQ-1: FAIL" in capsys.readouterr().out
    if no_artifacts:
        assert not (isolated_cwd / "outputs").exists()
    else:
        container = ctx.suite_output_dir
        summary = _container_summary(container)
        assert [row["id"] for row in summary["requirements"]] == ["REQ-1"]
        assert len(summary["requirements"][0]["failures"]) == 2
        saved = query_db(container, "SELECT payload_json FROM run_result")
        assert json.loads(saved[0][0]) == summary
        slots = query_db(container, "SELECT slot_id,output_directory FROM suite_slot_results ORDER BY slot_id")
        assert [row[0] for row in slots] == [0, 1, 2]
        assert all((container / row[1]).is_dir() for row in slots)


def test_default_continues_after_test_crash(fixtures_dir, core_config, isolated_cwd) -> None:
    suite = fixtures_dir / "suites" / "multi_test_continue.toml"
    _run_suite_expect_exit(suite, core_config, isolated_cwd, 1)
    container = latest_suite_container(isolated_cwd)
    assert len(slot_dirs_matching(container, "crash_test")) == 1
    assert len(slot_dirs_matching(container, "pass_test")) == 1
    assert _slot_with_stem(container, "teardown_ok")
    summary = _container_summary(container)
    assert len(summary["test_slots"]) == 2


def test_suite_finalizes_when_directory_rename_fails(
    fixtures_dir,
    core_config,
    isolated_cwd,
    monkeypatch,
) -> None:
    """Rename failures must not skip suite summary or tear down (#72)."""
    from pathlib import Path

    import colosseum.results.exit_policy as exit_policy
    import colosseum.results.finalize as finalize_mod

    def keep_unrenamed(output_dir: Path, overall: str, **_kwargs: object) -> Path:
        return output_dir

    monkeypatch.setattr(finalize_mod, "rename_run_directory_for_result", keep_unrenamed)
    monkeypatch.setattr(exit_policy, "rename_run_directory_for_result", keep_unrenamed)

    suite = fixtures_dir / "suites" / "happy.toml"
    _run_suite_expect_exit(suite, core_config, isolated_cwd, 0)
    container = latest_suite_container(isolated_cwd)
    assert not container.name.endswith(("-pass", "-fail"))
    assert (container / "summary.txt").is_file()
    assert (container / "summary.json").is_file()
    assert (container / "debug.log").is_file()
    test_slot = _slot_with_stem(container, "pass_test")
    assert not test_slot.name.endswith(("-pass", "-fail"))
    assert (test_slot / "summary.txt").is_file()
    summary = _container_summary(container)
    assert summary["overall_result"] == "PASS"


def test_fail_fast_stops_after_required_verification_fail(fixtures_dir, core_config, isolated_cwd) -> None:
    suite = fixtures_dir / "suites" / "multi_test_fail_fast_verify.toml"
    _run_suite_expect_exit(suite, core_config, isolated_cwd, 1)
    container = latest_suite_container(isolated_cwd)
    assert len(slot_dirs_matching(container, "fail_required_verify")) == 1
    assert slot_dirs_matching(container, "pass_test") == []
    fail_slot = _slot_with_stem(container, "fail_required_verify")
    meta = dict(query_db(fail_slot, "SELECT key, value FROM run_metadata"))
    assert meta.get("fail_fast_stopped") == "1"


@pytest.mark.parametrize(
    ("status", "optional", "stop_reason", "exit_code"),
    [
        ("FAIL", False, None, 1),
        ("BLOCKED", False, None, 1),
        ("ERROR", True, None, 0),
        ("ERROR", False, "required_error", 1),
        (None, False, "script_error", 1),
    ],
)
def test_error_only_fail_fast_outcomes(
    fixtures_dir, core_config, isolated_cwd, status, optional, stop_reason, exit_code,
) -> None:
    scripts = fixtures_dir / "scripts"
    body = (
        "def main(): raise RuntimeError('test crashed')\n"
        if status is None
        else (
            "import colosseum as col\n"
            "@col.verification\n"
            "def check():\n"
            f"    return col.VerificationResult(status={status!r}, optional={optional!r})\n"
            "def main():\n"
            f"    check(key='tracked', optional={optional!r})\n"
            "    col.endex()\n"
        )
    )
    (isolated_cwd / "subject.py").write_text(body, encoding="utf-8")
    suite = isolated_cwd / "suite.toml"
    suite.write_text(
        'name = "error-only"\nfail_fast = "error"\ncycle_count = 2\n'
        f'tests = [{{path = "subject.py", repeat_count = 2}}, "{scripts.as_posix()}/pass_test.py"]\n'
        f'between_tests = ["{scripts.as_posix()}/count_between.py"]\n'
        f'teardown = ["{scripts.as_posix()}/teardown_ok.py"]\n',
        encoding="utf-8",
    )
    _run_suite_expect_exit(suite, core_config, isolated_cwd, exit_code)
    container = latest_suite_container(isolated_cwd)
    subjects = slot_dirs_matching(container, "subject")
    assert len(subjects) == (1 if stop_reason else 4)
    assert len(slot_dirs_matching(container, "pass_test")) == (0 if stop_reason else 2)
    assert len(slot_dirs_matching(container, "count_between")) == (0 if stop_reason else 5)
    assert _slot_with_stem(container, "teardown_ok")
    if status is not None:
        assert query_db(subjects[0], "SELECT status, optional FROM verifications") == [(status, int(optional))]
    summary = _container_summary(container)
    assert summary["fail_fast_stopped"] is (stop_reason is not None)
    assert summary["fail_fast_stop_reason"] == stop_reason
    if stop_reason:
        assert summary["fail_fast_stop_script"] == str(isolated_cwd / "subject.py")


def test_error_only_fail_fast_continues_after_support_errors(fixtures_dir, core_config, isolated_cwd) -> None:
    scripts = (fixtures_dir / "scripts").as_posix()
    suite = isolated_cwd / "suite.toml"
    suite.write_text(
        'name = "support-errors"\nfail_fast = "error"\n'
        f'setup = ["{scripts}/crash_test.py"]\nbetween_tests = ["{scripts}/crash_test.py"]\n'
        f'tests = [{{path = "{scripts}/pass_test.py", repeat_count = 2}}]\n'
        f'teardown = ["{scripts}/crash_test.py", "{scripts}/teardown_ok.py"]\n',
        encoding="utf-8",
    )
    _run_suite_expect_exit(suite, core_config, isolated_cwd, 1)
    container = latest_suite_container(isolated_cwd)
    assert len(slot_dirs_matching(container, "crash_test")) == 3
    assert len(slot_dirs_matching(container, "pass_test")) == 2
    assert _slot_with_stem(container, "teardown_ok")
    summary = _container_summary(container)
    assert summary["suite_failed"] is True
    assert summary["fail_fast_stopped"] is False


@pytest.mark.parametrize(
    ("failure", "stop_reason"),
    [
        ("start", "slot_start"),
        ("finalize", "slot_error"),
        ("endex", "slot_error"),
        ("inputs", "script_error"),
    ],
)
def test_error_only_fail_fast_handles_runner_errors(
    fixtures_dir, core_config, isolated_cwd, monkeypatch, failure, stop_reason,
) -> None:
    from colosseum.results import finalize
    from colosseum.runner import suite as suite_mod

    if failure == "start":
        original = suite_mod.begin_script_slot
        module, method = suite_mod, "begin_script_slot"
    else:
        # Fail inside finalize_run so its own cleanup closes the slot's logger and DB.
        original = finalize._finalize_collect
        module, method = finalize, "_finalize_collect"

    def invoke(ctx, *args, **kwargs):
        phase = kwargs.get("phase", ctx.phase)
        if phase == "test":
            raise OSError(f"induced {failure} failure")
        return original(ctx, *args, **kwargs)

    if failure != "inputs":
        monkeypatch.setattr(module, method, invoke)
    scripts = (fixtures_dir / "scripts").as_posix()
    body = "import colosseum as col\ndef main(): col.endex()\n" if failure == "endex" else "def main(): pass\n"
    (isolated_cwd / "subject.py").write_text(body, encoding="utf-8")
    suite = isolated_cwd / "suite.toml"
    parameters = ', parameters = "missing.toml"' if failure == "inputs" else ""
    suite.write_text(
        'name = "runner-error"\nfail_fast = "error"\n'
        f'tests = [{{path = "subject.py"{parameters}}}, "{scripts}/pass_test.py"]\n'
        f'teardown = ["{scripts}/teardown_ok.py"]\n',
        encoding="utf-8",
    )
    _run_suite_expect_exit(suite, core_config, isolated_cwd, 1)
    container = latest_suite_container(isolated_cwd)
    assert slot_dirs_matching(container, "pass_test") == []
    assert _slot_with_stem(container, "teardown_ok")
    summary = _container_summary(container)
    assert summary["fail_fast_stopped"] is True
    assert summary["fail_fast_stop_reason"] == stop_reason


def test_repeat_for_runs_until_deadline(fixtures_dir, core_config, isolated_cwd) -> None:
    suite = fixtures_dir / "suites" / "repeat_for.toml"
    _run_suite_expect_exit(suite, core_config, isolated_cwd, 0)
    container = latest_suite_container(isolated_cwd)
    assert len(slot_dirs_matching(container, "count_repeat")) >= 2


def test_repeat_failure_continues_when_fail_fast_false(fixtures_dir, core_config, isolated_cwd) -> None:
    suite = fixtures_dir / "suites" / "repeat_fail_continue.toml"
    _run_suite_expect_exit(suite, core_config, isolated_cwd, 1)
    container = latest_suite_container(isolated_cwd)
    assert len(slot_dirs_matching(container, "repeat_fail_first")) == 3


def test_repeat_failure_stops_when_fail_fast_true(fixtures_dir, core_config, isolated_cwd) -> None:
    suite = fixtures_dir / "suites" / "repeat_fail_fast.toml"
    _run_suite_expect_exit(suite, core_config, isolated_cwd, 1)
    container = latest_suite_container(isolated_cwd)
    assert len(slot_dirs_matching(container, "repeat_fail_first")) == 1


def test_between_tests_crash_continues_when_fail_fast_false(fixtures_dir, core_config, isolated_cwd) -> None:
    suite = fixtures_dir / "suites" / "between_crash_continue.toml"
    _run_suite_expect_exit(suite, core_config, isolated_cwd, 1)
    container = latest_suite_container(isolated_cwd)
    assert len(slot_dirs_matching(container, "pass_test")) == 2
    assert _slot_with_stem(container, "crash_test")
    summary = _container_summary(container)
    assert summary["overall_result"] == "FAIL"
    assert summary["suite_failed"] is True
    assert summary["fail_fast_stopped"] is False


def test_suite_shutdown_hook_runs_once(fixtures_dir, core_config, isolated_cwd) -> None:
    """Plugin shutdown hooks run once at suite finalize, not per slot."""
    from colosseum.context import get_context
    from colosseum.plugins.registry import PluginRegistry

    suite = fixtures_dir / "suites" / "happy.toml"
    hooks = {"count": 0}
    original_init = PluginRegistry.__init__

    def _counting_init(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        self.register_shutdown(lambda: hooks.__setitem__("count", hooks["count"] + 1))

    PluginRegistry.__init__ = _counting_init  # type: ignore[method-assign]
    try:
        with pytest.raises(SystemExit) as exc:
            run_suite(suite, core_config)
        assert exc.value.code == 0
    finally:
        PluginRegistry.__init__ = original_init  # type: ignore[method-assign]
    assert hooks["count"] == 1
    # Context still reachable until next init; suite finalized.
    assert get_context().suite_finalized is True


def test_no_artifacts_suite_endex_finalizes_slot_only(
    fixtures_dir,
    core_config,
    isolated_cwd,
) -> None:
    """no-artifacts suite: endex() must not exit the process (session.kind=suite)."""
    suite = fixtures_dir / "suites" / "no_artifacts_endex.toml"
    with pytest.raises(SystemExit) as exc:
        run_suite(suite, core_config, no_artifacts=True)
    assert exc.value.code == 0
    assert not (isolated_cwd / "outputs").exists()


def _verification_outcomes(summary: dict) -> int:
    return sum(1 for row in summary.get("outcomes", []) if row.get("kind") == "verification")


def test_no_artifacts_suite_procedure_skips_test_verifications(
    fixtures_dir,
    core_config,
    isolated_cwd,
) -> None:
    """Procedure mode skips test verifications and still runs them in other phases."""
    from colosseum.context import get_context
    from colosseum.runner.run_options import RunOptions

    suite = fixtures_dir / "suites" / "no_artifacts_procedure.toml"
    with pytest.raises(SystemExit) as exc:
        run_suite(
            suite,
            core_config,
            no_artifacts=True,
            run_options=RunOptions(execution_mode="procedure"),
        )
    assert exc.value.code == 0
    assert not (isolated_cwd / "outputs").exists()
    slots = {slot.phase: slot for slot in get_context().suite_slot_results}
    assert list(slots) == ["setup", "test", "teardown"]
    assert _verification_outcomes(slots["setup"].summary) == 1
    assert _verification_outcomes(slots["test"].summary) == 0
    assert slots["test"].summary["measurement_count"] >= 1
    assert _verification_outcomes(slots["teardown"].summary) == 1


def _sequence(container) -> list[str]:
    return (container / "sequence.txt").read_text(encoding="utf-8").splitlines()


def test_cycle_count_keeps_inner_repeats_together(
    fixtures_dir,
    core_config,
    isolated_cwd,
) -> None:
    suite = fixtures_dir / "suites" / "cycle_nested_repeat.toml"
    _run_suite_expect_exit(suite, core_config, isolated_cwd, 0)
    container = latest_suite_container(isolated_cwd)
    assert _sequence(container) == ["A", "A", "B", "A", "A", "B"]


def test_cycle_fail_fast_stops_rest_of_cycle_and_later_cycles(
    fixtures_dir,
    core_config,
    isolated_cwd,
) -> None:
    suite = fixtures_dir / "suites" / "cycle_fail_fast.toml"
    _run_suite_expect_exit(suite, core_config, isolated_cwd, 1)
    container = latest_suite_container(isolated_cwd)
    assert len(slot_dirs_matching(container, "cycle_a")) == 1
    assert len(slot_dirs_matching(container, "crash_test")) == 1
    assert slot_dirs_matching(container, "cycle_c") == []
    assert _slot_with_stem(container, "teardown_ok")


def test_teardown_continues_when_later_slot_start_fails(
    fixtures_dir,
    core_config,
    isolated_cwd,
    monkeypatch,
) -> None:
    """A teardown that never starts must not skip remaining teardown scripts."""
    import colosseum.runner.suite as suite_mod

    real_begin = suite_mod.begin_script_slot

    def begin(ctx, logical_name, *, phase, affects_suite_result):  # noqa: ANN001
        if phase == "teardown" and logical_name == "teardown_ok_b":
            raise OSError("induced teardown slot start failure")
        return real_begin(
            ctx,
            logical_name,
            phase=phase,
            affects_suite_result=affects_suite_result,
        )

    monkeypatch.setattr(suite_mod, "begin_script_slot", begin)
    suite = fixtures_dir / "suites" / "teardown_triple.toml"
    _run_suite_expect_exit(suite, core_config, isolated_cwd, 1)
    container = latest_suite_container(isolated_cwd)
    assert _slot_with_stem(container, "teardown_ok")
    assert slot_dirs_matching(container, "teardown_ok_b") == []
    assert _slot_with_stem(container, "teardown_ok_c")
    summary = _container_summary(container)
    assert summary["overall_result"] == "FAIL"
    assert summary["suite_failed"] is True


def test_test_slot_start_failure_continues_later_tests(
    fixtures_dir,
    core_config,
    isolated_cwd,
    monkeypatch,
) -> None:
    """fail_fast=false: a test that never starts fails the suite but later work runs."""
    import colosseum.runner.suite as suite_mod

    real_begin = suite_mod.begin_script_slot

    def begin(ctx, logical_name, *, phase, affects_suite_result):  # noqa: ANN001
        if phase == "test" and logical_name == "pass_test_b":
            raise OSError("induced test slot start failure")
        return real_begin(
            ctx,
            logical_name,
            phase=phase,
            affects_suite_result=affects_suite_result,
        )

    monkeypatch.setattr(suite_mod, "begin_script_slot", begin)
    suite = fixtures_dir / "suites" / "three_test_continue.toml"
    _run_suite_expect_exit(suite, core_config, isolated_cwd, 1)
    container = latest_suite_container(isolated_cwd)
    assert _slot_with_stem(container, "pass_test")
    assert slot_dirs_matching(container, "pass_test_b") == []
    assert _slot_with_stem(container, "crash_test")
    assert _slot_with_stem(container, "teardown_ok")
    summary = _container_summary(container)
    assert summary["overall_result"] == "FAIL"
    assert summary["suite_failed"] is True


def test_reattach_console_failure_continues_schedule(
    fixtures_dir,
    core_config,
    isolated_cwd,
    monkeypatch,
) -> None:
    """Console reattach after a slot must not abort the rest of the suite."""
    import colosseum.logging.setup as logging_setup

    original = logging_setup.attach_console_logger
    state = {"n": 0}

    def boom(ctx, *, console_level=20):  # noqa: ANN001
        state["n"] += 1
        if state["n"] == 1:
            raise OSError("induced console reattach failure")
        return original(ctx, console_level=console_level)

    monkeypatch.setattr(logging_setup, "attach_console_logger", boom)
    suite = fixtures_dir / "suites" / "multi_test_continue.toml"
    _run_suite_expect_exit(suite, core_config, isolated_cwd, 1)
    container = latest_suite_container(isolated_cwd)
    assert _slot_with_stem(container, "crash_test")
    assert _slot_with_stem(container, "pass_test")
    assert _slot_with_stem(container, "teardown_ok")
    summary = _container_summary(container)
    assert len(summary["test_slots"]) == 2


def test_fail_fast_metadata_write_failure_still_finalizes_slot(
    fixtures_dir,
    core_config,
    isolated_cwd,
    monkeypatch,
) -> None:
    """fail_fast DB metadata errors must not skip slot finalize or teardown."""
    from colosseum.database.manager import DatabaseManager

    original = DatabaseManager.insert_run_metadata

    def wrapped(self, key, value):  # noqa: ANN001
        if key == "fail_fast_stopped":
            raise OSError("induced fail_fast metadata failure")
        return original(self, key, value)

    monkeypatch.setattr(DatabaseManager, "insert_run_metadata", wrapped)
    suite = fixtures_dir / "suites" / "multi_test_fail_fast_crash.toml"
    _run_suite_expect_exit(suite, core_config, isolated_cwd, 1)
    container = latest_suite_container(isolated_cwd)
    crash_slot = _slot_with_stem(container, "crash_test")
    assert (crash_slot / "summary.json").is_file()
    assert _slot_with_stem(container, "teardown_ok")
    summary = _container_summary(container)
    assert summary["overall_result"] == "FAIL"
    assert summary["fail_fast_stopped"] is True
    assert len(summary["test_slots"]) == 1


def test_suite_summary_write_failure_still_exits_with_code(
    fixtures_dir,
    core_config,
    isolated_cwd,
    monkeypatch,
) -> None:
    from colosseum.context import get_context
    from colosseum.summary.writer import SuiteSummaryWriter

    def boom(self, *args, **kwargs):  # noqa: ANN001
        raise OSError("induced suite summary write failure")

    monkeypatch.setattr(SuiteSummaryWriter, "write", boom)
    suite = fixtures_dir / "suites" / "happy.toml"
    _run_suite_expect_exit(suite, core_config, isolated_cwd, 0)
    assert get_context().suite_finalized is True
    container = latest_suite_container(isolated_cwd)
    assert not (container / "summary.json").is_file()
    assert _slot_with_stem(container, "teardown_ok")


def test_suite_logger_close_failure_still_writes_summary(
    fixtures_dir,
    core_config,
    isolated_cwd,
    monkeypatch,
) -> None:
    import colosseum.results.exit_policy as exit_policy

    def boom(logger):  # noqa: ANN001
        raise OSError("induced suite logger close failure")

    monkeypatch.setattr(exit_policy, "close_logger_handlers", boom)
    # The suite log stays open on purpose, so the container rename retries on Windows; skip the waits.
    monkeypatch.setattr("colosseum.runner.runtime.time.sleep", lambda _seconds: None)
    suite = fixtures_dir / "suites" / "happy.toml"
    _run_suite_expect_exit(suite, core_config, isolated_cwd, 0)
    container = latest_suite_container(isolated_cwd)
    assert (container / "summary.json").is_file()
    assert _container_summary(container)["overall_result"] == "PASS"


def test_endex_then_raise_fails_suite_and_continues(
    fixtures_dir,
    core_config,
    isolated_cwd,
) -> None:
    suite = fixtures_dir / "suites" / "endex_then_raise.toml"
    _run_suite_expect_exit(suite, core_config, isolated_cwd, 1)
    container = latest_suite_container(isolated_cwd)
    first = _slot_with_stem(container, "endex_then_raise")
    # Post-endex failure re-stamps the slot folder to match suite FAIL.
    assert first.name.endswith("-fail")
    second = _slot_with_stem(container, "pass_test")
    assert second.name.endswith("-pass")
    for slot_dir in (first, second):
        slot_summary = _container_summary(slot_dir)
        assert slot_summary["start_time_utc"]
        assert slot_summary["duration_seconds"] >= 0
        assert "Runtime:" in (slot_dir / "summary.txt").read_text(encoding="utf-8")
    assert _slot_with_stem(container, "teardown_ok")
    summary = _container_summary(container)
    assert summary["overall_result"] == "FAIL"
    assert summary["suite_failed"] is True
    assert any(slot["exit_code"] == 1 for slot in summary["test_slots"])
    assert any(
        str(slot["script"]).endswith("endex_then_raise.py") and slot["overall_result"] == "FAIL"
        for slot in summary["test_slots"]
    )


def test_endex_then_systemexit_1_fails_suite(
    fixtures_dir,
    core_config,
    isolated_cwd,
) -> None:
    suite = fixtures_dir / "suites" / "endex_then_systemexit_1.toml"
    _run_suite_expect_exit(suite, core_config, isolated_cwd, 1)
    container = latest_suite_container(isolated_cwd)
    assert _slot_with_stem(container, "pass_test")
    assert _container_summary(container)["overall_result"] == "FAIL"


def test_endex_then_systemexit_0_keeps_suite_pass(
    fixtures_dir,
    core_config,
    isolated_cwd,
) -> None:
    suite = fixtures_dir / "suites" / "endex_then_systemexit_0.toml"
    _run_suite_expect_exit(suite, core_config, isolated_cwd, 0)
    container = latest_suite_container(isolated_cwd)
    assert _container_summary(container)["overall_result"] == "PASS"


@pytest.mark.parametrize("fail_fast", [False, True, "error"])
@pytest.mark.parametrize("phase", ["setup", "between_tests", "teardown"])
def test_support_finalize_error_fails_suite_and_respects_fail_fast(
    fixtures_dir,
    core_config,
    isolated_cwd,
    monkeypatch,
    fail_fast,
    phase,
) -> None:
    """Finalize errors on supporting slots always fail the suite; fail_fast gates the schedule."""
    from colosseum.results import finalize

    # Fail inside finalize_run so its own cleanup closes the slot's logger and DB;
    # replacing finalize_run itself would leak handles that block the folder rename on Windows.
    original = finalize._finalize_collect

    def boom(ctx, *args, **kwargs):
        if ctx.phase == phase:
            raise OSError(f"induced {phase} finalize failure")
        return original(ctx, *args, **kwargs)

    monkeypatch.setattr(finalize, "_finalize_collect", boom)
    scripts = (fixtures_dir / "scripts").as_posix()
    fail_fast_toml = {False: "false", True: "true", "error": '"error"'}[fail_fast]
    suite = isolated_cwd / "suite.toml"
    suite.write_text(
        f'name = "support-finalize"\nfail_fast = {fail_fast_toml}\n'
        f'setup = ["{scripts}/setup_ok.py"]\n'
        f'tests = ["{scripts}/pass_test.py", "{scripts}/pass_test_b.py"]\n'
        f'between_tests = ["{scripts}/count_between.py"]\n'
        f'teardown = ["{scripts}/teardown_ok.py", "{scripts}/teardown_ok_b.py"]\n',
        encoding="utf-8",
    )
    _run_suite_expect_exit(suite, core_config, isolated_cwd, 1)
    container = latest_suite_container(isolated_cwd)
    summary = _container_summary(container)
    assert summary["overall_result"] == "FAIL"
    assert summary["suite_failed"] is True
    assert _slot_with_stem(container, "teardown_ok")
    assert _slot_with_stem(container, "teardown_ok_b")

    if phase == "setup":
        assert _slot_with_stem(container, "setup_ok")
        if fail_fast is True:
            assert slot_dirs_matching(container, "pass_test") == []
            assert slot_dirs_matching(container, "count_between") == []
            assert summary["fail_fast_stopped"] is True
        else:
            assert _slot_with_stem(container, "pass_test")
            assert summary["fail_fast_stopped"] is False
    elif phase == "between_tests":
        assert _slot_with_stem(container, "pass_test")
        assert _slot_with_stem(container, "count_between")
        if fail_fast is True:
            assert slot_dirs_matching(container, "pass_test_b") == []
            assert summary["fail_fast_stopped"] is True
        else:
            assert _slot_with_stem(container, "pass_test_b")
            assert summary["fail_fast_stopped"] is False
    else:
        assert _slot_with_stem(container, "pass_test_b")
        assert summary["fail_fast_stopped"] is False


@pytest.mark.parametrize(
    ("fail_fast", "next_test_ran", "stopped"),
    [
        (True, False, True),
        ("error", True, False),
        (False, True, False),
    ],
)
def test_owed_limit_blocked_at_finalize_respects_fail_fast(
    fixtures_dir,
    core_config,
    isolated_cwd,
    fail_fast,
    next_test_ran,
    stopped,
) -> None:
    """Unmeasured limits become BLOCKED during finalize and drive fail_fast correctly."""
    scripts = (fixtures_dir / "scripts").as_posix()
    limits = isolated_cwd / "limits.toml"
    limits.write_text("[rail]\nexpected_val = 3.3\ntolerance = 0.1\n", encoding="utf-8")
    subject = isolated_cwd / "subject.py"
    subject.write_text("def main():\n    pass\n", encoding="utf-8")
    fail_fast_toml = {False: "false", True: "true", "error": '"error"'}[fail_fast]
    suite = isolated_cwd / "suite.toml"
    suite.write_text(
        f'name = "owed-blocked"\nfail_fast = {fail_fast_toml}\n'
        f'parameters = "limits.toml"\n'
        f'tests = ["subject.py", "{scripts}/pass_test.py"]\n'
        f'teardown = ["{scripts}/teardown_ok.py"]\n',
        encoding="utf-8",
    )
    _run_suite_expect_exit(suite, core_config, isolated_cwd, 1)
    container = latest_suite_container(isolated_cwd)
    subject_slot = _slot_with_stem(container, "subject")
    rows = query_db(
        subject_slot,
        "SELECT status, command FROM verifications WHERE command = 'owed_limit'",
    )
    assert rows == [("BLOCKED", "owed_limit")]
    assert bool(slot_dirs_matching(container, "pass_test")) is next_test_ran
    assert _slot_with_stem(container, "teardown_ok")
    summary = _container_summary(container)
    assert summary["overall_result"] == "FAIL"
    assert summary["fail_fast_stopped"] is stopped


def test_setup_slot_does_not_record_owed_limits(
    fixtures_dir,
    core_config,
    isolated_cwd,
) -> None:
    scripts = (fixtures_dir / "scripts").as_posix()
    limits = isolated_cwd / "limits.toml"
    limits.write_text("[rail]\nexpected_val = 3.3\ntolerance = 0.1\n", encoding="utf-8")
    suite = isolated_cwd / "suite.toml"
    suite.write_text(
        'name = "setup-no-owed"\n'
        'parameters = "limits.toml"\n'
        f'setup = ["{scripts}/setup_ok.py"]\n'
        f'tests = ["{scripts}/pass_test.py"]\n',
        encoding="utf-8",
    )
    # Test slot also loads the limits and never measures them → suite FAIL.
    _run_suite_expect_exit(suite, core_config, isolated_cwd, 1)
    container = latest_suite_container(isolated_cwd)
    setup_slot = _slot_with_stem(container, "setup_ok")
    assert query_db(setup_slot, "SELECT command FROM verifications") == []
    test_slot = _slot_with_stem(container, "pass_test")
    assert query_db(
        test_slot,
        "SELECT status FROM verifications WHERE command = 'owed_limit'",
    ) == [("BLOCKED",)]


def test_fail_fast_setup_missing_parameters_fails_suite(
    fixtures_dir,
    core_config,
    isolated_cwd,
    tmp_path,
) -> None:
    from colosseum.runner.run_options import RunOptions

    missing = tmp_path / "missing-parameters.toml"
    suite_path = tmp_path / "ff_setup_params.toml"
    setup = (fixtures_dir / "scripts" / "setup_ok.py").resolve().as_posix()
    test = (fixtures_dir / "scripts" / "pass_test.py").resolve().as_posix()
    teardown = (fixtures_dir / "scripts" / "teardown_ok.py").resolve().as_posix()
    suite_path.write_text(
        "\n".join(
            [
                'name = "ff_setup_params"',
                "fail_fast = true",
                f'setup = ["{setup}"]',
                f'tests = ["{test}"]',
                f'teardown = ["{teardown}"]',
                "",
            ],
        ),
        encoding="utf-8",
    )
    with pytest.raises(SystemExit) as exc:
        run_suite(
            suite_path,
            core_config,
            run_options=RunOptions(parameters_path=missing),
        )
    assert exc.value.code == 1
    container = latest_suite_container(isolated_cwd)
    assert _slot_with_stem(container, "setup_ok")
    assert slot_dirs_matching(container, "pass_test") == []
    assert _slot_with_stem(container, "teardown_ok")
    summary = _container_summary(container)
    assert summary["overall_result"] == "FAIL"
    assert summary["fail_fast_stopped"] is True


def test_keyboard_interrupt_in_teardown_propagates(
    fixtures_dir,
    core_config,
    isolated_cwd,
) -> None:
    """KeyboardInterrupt from teardown must not be turned into SystemExit."""
    suite = fixtures_dir / "suites" / "teardown_kb_interrupt.toml"
    with pytest.raises(KeyboardInterrupt, match="induced in teardown"):
        run_suite(suite, core_config)
    container = latest_suite_container(isolated_cwd)
    assert _slot_with_stem(container, "pass_test")
    assert _slot_with_stem(container, "teardown_keyboard_interrupt")
    assert slot_dirs_matching(container, "teardown_ok") == []
    assert _container_summary(container)["overall_result"] == "INCOMPLETE"


def _write_parameter_probe(tmp_path) -> tuple:
    script = tmp_path / "param_probe.py"
    script.write_text(
        "\n".join(
            [
                "from colosseum.config.parameters import load_parameter",
                "from colosseum.context import get_context",
                "",
                "",
                "def main() -> None:",
                "    ctx = get_context()",
                "    payload = {",
                '        "voltage": load_parameter("voltage", field="limit"),',
                '        "current": load_parameter("current", field="limit"),',
                '        "missing": load_parameter("missing", field="limit"),',
                "    }",
                '    (ctx.output_dir / "params.json").write_text(',
                "        __import__('json').dumps(payload),",
                "        encoding='utf-8',",
                "    )",
                "",
            ],
        ),
        encoding="utf-8",
    )
    suite_limits = tmp_path / "suite_limits.toml"
    suite_limits.write_text('[current]\nlimit = "3A"\n', encoding="utf-8")
    test_limits = tmp_path / "test_limits.toml"
    test_limits.write_text(
        '[voltage]\nlimit = "5V"\n\n[current]\nlimit = "5A"\n',
        encoding="utf-8",
    )
    cli_limits = tmp_path / "cli_limits.toml"
    cli_limits.write_text('[current]\nlimit = "1A"\n', encoding="utf-8")
    return script, suite_limits, test_limits, cli_limits


def test_suite_parameter_stacking_default_merges(
    core_config,
    isolated_cwd,
    tmp_path,
) -> None:
    script, suite_limits, test_limits, _cli = _write_parameter_probe(tmp_path)
    suite_path = tmp_path / "stack_default.toml"
    suite_path.write_text(
        "\n".join(
            [
                'name = "stack_default"',
                f'parameters = "{suite_limits.name}"',
                "tests = [",
                f'  {{ path = "{script.name}", parameters = "{test_limits.name}" }},',
                "]",
                "",
            ],
        ),
        encoding="utf-8",
    )
    with pytest.raises(SystemExit) as exc:
        run_suite(suite_path, core_config)
    assert exc.value.code == 0
    slot = _slot_with_stem(latest_suite_container(isolated_cwd), "param_probe")
    payload = json.loads((slot / "params.json").read_text(encoding="utf-8"))
    assert payload == {"voltage": "5V", "current": "3A", "missing": None}


def test_suite_parameter_cli_overrides_suite_toml_path(
    core_config,
    isolated_cwd,
    tmp_path,
) -> None:
    from colosseum.runner.run_options import RunOptions

    script, suite_limits, test_limits, cli_limits = _write_parameter_probe(tmp_path)
    suite_path = tmp_path / "stack_cli.toml"
    suite_path.write_text(
        "\n".join(
            [
                'name = "stack_cli"',
                f'parameters = "{suite_limits.name}"',
                "tests = [",
                f'  {{ path = "{script.name}", parameters = "{test_limits.name}" }},',
                "]",
                "",
            ],
        ),
        encoding="utf-8",
    )
    with pytest.raises(SystemExit) as exc:
        run_suite(
            suite_path,
            core_config,
            run_options=RunOptions(parameters_path=cli_limits),
        )
    assert exc.value.code == 0
    slot = _slot_with_stem(latest_suite_container(isolated_cwd), "param_probe")
    payload = json.loads((slot / "params.json").read_text(encoding="utf-8"))
    assert payload == {"voltage": "5V", "current": "1A", "missing": None}


def test_suite_parameter_stacking_false_excludes_test_file(
    core_config,
    isolated_cwd,
    tmp_path,
) -> None:
    script, suite_limits, test_limits, _cli = _write_parameter_probe(tmp_path)
    suite_path = tmp_path / "stack_off.toml"
    suite_path.write_text(
        "\n".join(
            [
                'name = "stack_off"',
                f'parameters = "{suite_limits.name}"',
                "parameter_stacking = false",
                "tests = [",
                f'  {{ path = "{script.name}", parameters = "{test_limits.name}" }},',
                "]",
                "",
            ],
        ),
        encoding="utf-8",
    )
    with pytest.raises(SystemExit) as exc:
        run_suite(suite_path, core_config)
    assert exc.value.code == 0
    slot = _slot_with_stem(latest_suite_container(isolated_cwd), "param_probe")
    payload = json.loads((slot / "params.json").read_text(encoding="utf-8"))
    assert payload == {"voltage": None, "current": "3A", "missing": None}


def test_teardown_reads_finished_slots_through_col_suite(isolated_cwd):
    root = isolated_cwd
    (root / "case.py").write_text(
        "import colosseum as col\n"
        "def main():\n"
        "    slot = col.suite.current_slot()\n"
        "    assert (col.run.kind(), col.run.phase()) == ('suite', 'test')\n"
        "    assert slot.output_dir == col.run.output_dir() and slot.repeat_index is not None\n",
        encoding="utf-8",
    )
    (root / "teardown.py").write_text(
        "import json\n"
        "import colosseum as col\n"
        "def main():\n"
        "    assert col.run.phase() == 'teardown'\n"
        "    payload = {'dirs': [p.name for p in col.suite.slot_dirs()], 'counts': col.suite.counts(),\n"
        "               'phases': [s.phase for s in col.suite.slots()]}\n"
        "    (col.suite.output_dir() / 'probe.json').write_text(json.dumps(payload))\n",
        encoding="utf-8",
    )
    suite = root / "suite.toml"
    suite.write_text(
        'name = "probe"\ntests = [{path = "case.py", repeat_count = 2}]\nteardown = ["teardown.py"]\n',
        encoding="utf-8",
    )
    _run_suite_expect_exit(suite, None, root, 0)
    payload = json.loads((latest_suite_container(root) / "probe.json").read_text(encoding="utf-8"))
    assert payload["phases"] == ["test", "test"]
    assert len(payload["dirs"]) == 2 and all("_case-pass" in name for name in payload["dirs"])
    assert payload["counts"] == {"total": 2, "pass": 2, "fail": 0, "pass_percent": 100.0, "fail_percent": 0.0}