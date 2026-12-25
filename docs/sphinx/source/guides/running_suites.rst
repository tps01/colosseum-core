Running suites
==============

Suites are TOML files whose script paths are relative to the suite file::

   name = "smoke"
   setup = ["setup/prepare.py"]
   tests = ["tests/check_device.py"]
   between_tests = ["scripts/delay.py"]
   teardown = ["teardown/cleanup.py"]
   # fail_fast = "error"   # optional: stop after a test slot errors

Suite pass/fail behavior
------------------------

Suite pass/fail is determined from **test script slots** and from any
session-level ``suite_failed`` mark. Failures in **setup**, ``between_tests``,
or **teardown** always set ``suite_failed`` (the suite overall is FAIL) even
when later work still runs.

The :ref:`suite-fail-fast` setting controls scheduling. Teardown is attempted
after a fail-fast stop. Inspect supporting-slot ``debug.log`` and
``execution.sqlite`` for details.

Scheduling tests
----------------

Each entry in ``tests`` is either a path string (one run) or an inline table with
``path`` and optional repeat settings:

* ``repeat_count = N``: run the script exactly ``N`` times (``N >= 1``).
* ``repeat_for = "24h"``: run until the duration elapses (always at least one run).
  Use suffixes ``s``, ``m``, ``h``, or ``d`` (for example ``30s``, ``90m``, ``24h``).
  ``repeat_count`` and ``repeat_for`` are mutually exclusive.

Optional suite fields repeat the whole ``tests`` list as one cycle (A, B, C, A, B, C):

* ``cycle_count = N``: run that many full passes (``N >= 1``). Omitted means one pass.
* ``cycle_for = "24h"``: keep starting another full pass until the duration elapses.
  The pass that has already started always finishes, including any per-test repeats.
  ``cycle_count`` and ``cycle_for`` are mutually exclusive and use the same duration
  suffixes as ``repeat_for``.

A per-test ``repeat_count`` or ``repeat_for`` still applies inside each pass. A
``cycle_for`` deadline does not cut short a pass or a test entry's own ``repeat_for``.

Optional ``between_tests`` scripts run **between** test executions, including between
repeat iterations of the same test and between the last test of one cycle and the
first test of the next, but not before the first test or after the final iteration
(teardown follows immediately).

Run a suite with::

   colosseum run-suite suites/smoke.toml --config config/config.toml

Pass ``--metadata config/metadata.yaml`` when test slots should include metadata
identity fields in WATS reports **and** enable WATS with ``--report wats`` (or
``[colosseum.reports] wats = true``). Without WATS enabled, no WATS file is
written.

Suite flow
----------

.. figure:: ../_static/uml/suite-flow.png
   :alt: Suite setup, test schedule with parameters, between, teardown, finalize
   :align: center

   Setup and teardown always run (teardown even after fail_fast). Test entries may
   each set ``parameters``. Suite-level ``parameters`` stacks onto those files by
   default; CLI ``--parameters`` overrides the suite TOML path.

.. _suite-parameter-stacking:

Suite parameter stacking
------------------------

Suite-level file plus two per-entry limit files (paths relative to the suite
TOML). Stacking is the default, so each test slot loads the union of
``suite_limits.toml`` and that entry's file. A shared key is replaced as a
whole table by the suite-level section. Set ``parameter_stacking = false`` to
load only the suite-level file (or only the entry file when no suite-level
file is set)::

   name = "receiver_limits"
   parameters = "suite_limits.toml"

   tests = [
     { path = "receiver_test.py", parameters = "limits_low.toml" },
     { path = "receiver_test.py", parameters = "limits_high.toml" },
   ]

Run::

   colosseum run-suite receiver_suite.toml -g config.toml --report junit

For example, a test-level file ``limits_low.toml`` can contain::

   [voltage]
   expected_val = 3.3
   tolerance = 0.1

   [current]
   maximum = 0.5

And the suite-level ``suite_limits.toml`` can contain::

   [voltage]
   expected_val = 3.25

The resulting parameter tables for that test slot are::

   [voltage]
   expected_val = 3.25

   [current]
   maximum = 0.5

The suite replaces the **entire** ``[voltage]`` table: ``tolerance`` is not
inherited from the test file. Include every field that the suite-level table
must supply. If a field is absent from the resulting table, any argument passed
in the test call remains in effect; an argument omitted there uses the called
function's default, if it has one. Unshared tables such as ``[current]`` remain.

Selection and precedence:

* Suite and test-entry paths in the suite TOML are relative to the suite file.
  If a test entry has no ``parameters`` field, Colosseum looks for
  ``parameters.toml`` beside that test script.
* ``--parameters other.toml`` selects a suite-level file **instead of** the
  suite TOML's ``parameters`` path. CLI relative paths resolve from the current
  working directory. By default, this file still stacks over each test file.
* ``parameter_stacking = false`` in the suite TOML selects just the suite-level
  file when one is provided (including through the CLI). Without a suite-level
  file, it selects the test-entry file or the test script's sibling file.
* Setup, ``between_tests``, and teardown scripts receive only the suite-level
  file, if present; they do not load test-entry or sibling parameter files.
  They can read suite parameters and fail through explicit checks or execution
  errors. Automatic owed-limit ``BLOCKED`` rows are generated only for test
  slots and for standalone ``colosseum run`` / direct-Python tests.
* Explicitly selected missing or invalid parameter files fail the slot. An
  absent optional sibling file is simply not loaded. Tables with limit fields
  can create owed verifications on test slots, so only configure checks the
  test should run.

For the parameter-file format and lookup by evidence key, see
:doc:`using_parameters`. See ``examples/parameters/`` in the core repository
and :doc:`testware_library` for copy-out examples.

Suite configuration and metadata
--------------------------------

Declare ``config`` (TOML) and ``metadata`` (YAML) at the suite level, in a test
entry, or both. Relative declared paths are resolved next to the suite TOML.

.. code-block:: toml

   name = "bench_checks"
   config = "bench.toml"
   metadata = "run.yaml"
   tests = [
       {path = "checks/power.py", config = "power.toml", metadata = "power.yaml"},
       "checks/receiver.py",
   ]

Declaring either file type opts that type into stacking. The order from
lowest to highest precedence is:

1. The file the current script loads with ``col.config.load_config()`` or
   ``col.config.load_metadata()``. An ordinary load replaces this layer.
2. The test entry's file, or the script's sibling ``config.toml`` or ``metadata.yaml`` if present.
3. The suite's file. ``--config`` and ``--metadata`` replace the corresponding suite paths.

The higher config replaces overlapping sections as whole tables or arrays
of tables. For example, a suite's ``[equipment.psu]`` replaces every lower PSU
row, and a lower ``[equipment.dmm]`` survives. Nested namespace tables keep
unrelated child sections. At a namespace path, the higher file's direct
values replace lower direct values together. Metadata replaces overlapping
keys inside ``test_metadata`` (or in the flat YAML mapping). An empty list can
clear a lower ``sub_units`` or ``misc_infos`` list.

Setup, between-test, and teardown slots use the suite files and their own
script loads. Each slot starts fresh. ``force=True`` replaces the effective
file for the current slot, and a later ordinary load reapplies the stack.
Config changes during a slot close cached connections. Explicit suite file
errors stop the suite before scripts run, and test file errors fail their
slot under the usual fail-fast and teardown rules.

For each file type without a declaration in the suite TOML, CLI pinning and
script reloads keep their existing behavior.

Suite CLI options
-----------------

Suites accept the shared path and config flags documented in :doc:`running_tests`
(``-i``, ``-o``, ``-g``, ``-m``, ``-d``, ``--no-artifacts``, ``--dry-run``).
``--dry-run`` walks every slot with the same procedure checks as a single run.
It cannot be combined with ``--mode``, ``-p/--procedure``, or ``--no-artifacts``.
Suites also accept ``-p/--procedure`` or ``--mode procedure``, which run **test**
slots in procedure mode (commands and measurements only; verifications are skipped).
Setup, ``between_tests``, and teardown slots always use full mode. Suites reject
``--mode verify_only`` and ``--use-previous-output`` (those remain single-run only).

Worked example: between two tests
---------------------------------

The suite below runs ``test_a.py``, then ``between.py``, then ``test_b.py``.
``between.py`` does **not** run before the first test or after the last.

**suites/between_two_tests.toml**::

   name = "demo_between_two_tests"

   tests = ["../scripts/test_a.py", "../scripts/test_b.py"]
   between_tests = ["../scripts/between.py"]

A suite may set top-level ``parameters`` to a TOML path (relative to the suite
file). A test entry may set its own ``parameters`` the same way. The same script
can appear twice with different files. Stacking merges the suite-level file
onto each test file by default. Setup, between, and teardown slots load only
the suite-level file. CLI ``--parameters`` overrides the suite TOML path for the
whole process.

Each test script can be minimal. ``col.run.output_dir()`` returns the active slot
folder under the suite container:

**scripts/test_a.py**::

   import colosseum as col

   def main() -> None:
       path = col.run.output_dir() / "invocations.txt"
       with path.open("a", encoding="utf-8") as handle:
           handle.write("test_a\n")

**scripts/between.py**::

   import colosseum as col

   def main() -> None:
       path = col.run.output_dir() / "invocations.txt"
       with path.open("a", encoding="utf-8") as handle:
           handle.write("between\n")

Execution order: ``test_a`` slot, ``between`` slot, ``test_b`` slot. With
``repeat_count = 3`` on a single test, ``between_tests`` runs between each
iteration. All slots share one Python process; see **State between slots**
below for what persists across them.

Output layout
-------------

Each suite run creates a **container** directory under ``outputs/``::

   outputs/2026-08-24_180000_boot_soak-pass/
     summary.txt          # roll-up across test slots
     summary.json         # includes provenance once
     debug.log            # provenance block once; not a slot log
     execution.sqlite     # provenance and completed suite/slot results
     2026-08-24_180000_prepare/          # setup slot (no -pass/-fail suffix)
     2026-08-24_180001_boot_verify-pass/ # test slot (full artifacts + result suffix)
     2026-08-24_180030_sleep_30s/        # between_tests slot
     2026-08-24_180045_cleanup/          # teardown slot

Every script execution (setup, ``between_tests``, each test iteration, teardown) gets its
own child folder under the container. **Test** slots receive the same artifacts as a
standalone ``colosseum run`` (``debug.log``, ``execution.sqlite``, ``summary.txt``,
``summary.json``, a ``-pass`` / ``-fail`` directory rename, and optional WATS/JUnit
when those listeners are enabled). Supporting slots (setup, ``between_tests``,
teardown) keep a timestamped folder without a result suffix. They write
``debug.log`` and ``execution.sqlite`` only. They do not write ``summary.txt``,
``summary.json``, or report listeners.

The container summary records the suite start time and wall-clock runtime.
Pass/fail counts and percentages cover executed test slots only; setup,
``between_tests``, and teardown stay in the slot list and do not enter those
percentages. When the same test case runs more than once, required verification
failures from those repeats are ranked by count, and the summary keeps the top 10.
Verification ``requirements=`` identifiers roll up across test slots: a requirement
passes on the suite only when every test slot that reported it passed.

During a suite run, ``col.endex()`` finalizes the **current script slot** and returns
control to the runner (it does not exit the process). The runner finalizes each slot
automatically when a script returns without calling ``endex()``.

Reading the suite from a script
-------------------------------

``col.suite`` reports the running suite and its finished slots, and ``col.run``
reports the current slot. A teardown script can collect every test-slot folder
and the pass/fail counts so far::

   import colosseum as col

   def main() -> None:
       counts = col.suite.counts()
       print(f"{counts['pass']}/{counts['total']} test slots passed")
       for folder in col.suite.slot_dirs(result="FAIL"):
           print("failed:", folder)

Lists contain only finished slots, so the teardown slot itself is not included.
Slot folders already carry their ``-pass`` / ``-fail`` suffix. The container
folder is renamed after teardown, so do not keep its path beyond the suite. These
calls never change the verdict. See :doc:`/api/scripting/suite` and
:doc:`/api/scripting/run`.

Each slot finalize closes ``resource_cache`` (calling ``.close()`` on cached
handles). Plugin ``register_shutdown`` hooks run once in ``finalize_suite`` after
all slots, not on per-slot ``endex()``. Scripts that stash live connections in the
cache must reopen them after each slot (or after a mid-suite ``load_config``).

.. _suite-fail-fast:

``fail_fast``
-------------

``fail_fast`` controls whether the suite **stops** remaining setup / between /
test work after a failure. It does not change whether supporting-slot failures
count: setup, ``between_tests``, and teardown failures always set
``suite_failed``.

By default (``fail_fast = false``), a failed test or supporting slot does not
prevent later test iterations or teardown; the suite still ends FAIL if any
supporting slot or test slot failed.

Set ``fail_fast = true`` to abort remaining **setup / between / test** work after
any of those slots fail (script exception, non-zero exit, parameters load
failure, slot-start / bookkeeping failure, or required FAIL, ERROR, or BLOCKED
outcome).

Set ``fail_fast = "error"`` to skip pending test iterations, cycles, and
``between_tests`` work after an execution error or required ERROR in a slot
from ``tests``. Execution errors include script errors, input-load errors, and
errors starting, running, or finalizing the slot. A required FAIL or BLOCKED
still fails the suite and allows later slots to run. Optional outcomes and
errors in setup or ``between_tests`` also allow later slots to run. The runner
still attempts every teardown script after a fail-fast stop.

Soak-style suites accumulate failures across repeat iterations; the suite container
summary and exit code reflect whether any test slot failed or ``suite_failed`` was set.

Cancellation (Ctrl+C, POSIX ``SIGTERM``, desktop Stop) ends the suite with
result ``INCOMPLETE`` and exit code ``1``. Pending slots, including scripted
teardown, are skipped. Active ``finally`` blocks and Core-managed resource
cleanup can still run; the container uses the ``-incomplete`` suffix where
applicable. See :doc:`exit_codes` and :doc:`running_tests`. The suite runner
re-raises ``KeyboardInterrupt`` rather than converting it to ``SystemExit``;
the CLI maps that interrupt to the exit code and result above
(:doc:`runtime_execution`).

State between slots
-------------------

All slots execute in one Python process. The runtime context persists.
Config and metadata stacks are rebuilt for each opted-in slot. For other file
types, the active values persist and CLI pins continue to apply. Imported
helper modules and their globals also persist;
see :doc:`python_imports`. Each script module is loaded for its execution.

Each slot starts fresh evidence, result aggregation, parameter selection, and
automatic-key state. Finalization closes cached connection handles. Reopen
connections through plugin APIs in later slots; do not keep a cached handle in
a helper global. Shutdown hooks run once after the whole suite.

::

   shared Python process + configuration + helper module globals
       setup slot -> close cached resources
       test slot  -> close cached resources
       between    -> close cached resources
       test slot  -> close cached resources
       teardown   -> close cached resources -> suite shutdown hooks

Use ``try/finally`` inside the test that enables a hardware output. A later
suite teardown is a separate slot; it cannot guarantee immediate cleanup when
that test's measurement raises. Closing a connection does not prove an output
was switched off.

Duration example
----------------

If A takes 40 seconds and B takes 40 seconds, ``cycle_for = "60s"`` starts
one full A/B cycle and finishes it at roughly 80 seconds. It does not interrupt
B at 60 seconds. A single 80-second test with ``repeat_for = "60s"`` also runs
once and finishes at roughly 80 seconds. Durations control whether to start
more work, not a hard interruption deadline.
