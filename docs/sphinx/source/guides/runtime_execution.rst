.. _runtime-execution:

Runtime execution
=================

A **standard run** is one process, one :term:`RuntimeContext`, one timestamped
output folder, and a ``main()`` that issues decorated plugin calls. Core never
talks to devices, services, or UIs itself—plugins do. It records
:term:`evidence`, aggregates outcomes, and exits 0 or 1.

The canonical command is::

   colosseum run my_test.py -g config.toml

Direct ``python my_test.py`` and ``colosseum run-suite`` share the same evidence
machinery with a different bootstrap. Operator-facing CLI flags are in
:doc:`running_tests` and :doc:`running_suites`. This chapter is the runtime
spine: context, plugins, decorators, SQLite, finalize, and exit policy.

Process entry
-------------

``colosseum`` is a console script into ``colosseum.runner.cli:main``. The CLI
parses arguments, builds ``RunOptions`` (input/output dirs,
:term:`execution mode`, optional ``-c`` commands), then runs a single test
or a suite.

A test script is a module with ``main()``. The CLI does **not** execute the
script's ``if __name__ == "__main__"`` block. It loads the file with ``runpy``
under the name ``colosseum.test_run`` and calls ``main()`` only.
``col.endex()`` in the script is optional for CLI; the runner always
finalizes. See :doc:`writing_test_scripts`.

Typical ``main()``: load config when running under plain Python, then a
sequence of ``col.<namespace>.*`` commands, measurements, and verifications
tied together by an :term:`evidence key`.

.. figure:: ../_static/uml/run-sequence.png
   :alt: Sequence of a standard colosseum run from CLI to SystemExit
   :width: 100%

   Single-run sequence: CLI initializes context, loads plugins, runs
   ``main()``, then ``endex()``.

Context: the process singleton
------------------------------

Before any work, the CLI calls ``init_context``. That builds a
:term:`RuntimeContext` and stores it as the process-wide active context.
Everything later - decorators, plugins, the database, summaries - reads
``get_context()``.

.. list-table::
   :header-rows: 1
   :widths: 28 72

   * - Field
     - Role
   * - ``plugin_registry``
     - Discovered plugins, namespaces, config specs, shutdown hooks
   * - ``config``
     - Loaded TOML (:term:`ConfigStore`)
   * - ``db``
     - SQLite evidence (``execution.sqlite`` or in-memory)
   * - ``result_aggregator``
     - Required/optional PASS/FAIL/ERROR to exit code
   * - ``output_dir``
     - Timestamped run folder (unset until bootstrap)
   * - ``resource_cache``
     - Plugin-owned live objects (connections, sessions)
   * - ``active_execution_mode``
     - ``full``, ``procedure``, or ``verify_only``
   * - ``run_options``
     - CLI ``-i`` / ``-o`` / ``-p`` / ``-u``

CLI sets ``auto_finalize=False``. Direct ``python script.py`` that calls
``load_config`` sets ``auto_finalize=True`` and registers ``atexit`` /
``excepthook`` so a forgotten :term:`endex` still writes :term:`artifacts`.

.. figure:: ../_static/uml/runtime-context.png
   :alt: RuntimeContext composed of config, database, plugins, and aggregator
   :width: 90%

   ``RuntimeContext`` collaborators.

Config and plugin discovery
---------------------------

``load_config`` applies TOML to the existing context (CLI already created one).
When the CLI/suite supplied ``-g``, that config is **pinned**: a later script
``load_config`` without ``force=True`` is a no-op (warn once) so operators'
``-g`` wins over hardcoded paths. The same pin applies to ``-m`` /
``load_metadata``. Intentional reloads (placeholder ``-g`` then a generated
GUI config in setup) must use ``force=True``; the new TOML still replaces the
entire :term:`ConfigStore` (omitted sections disappear—keep every section you
still need).

``apply_raw_config`` then:

1. **Discovers plugins** via setuptools entry points ``colosseum.plugins``.
   Each plugin's ``register(registry)`` runs once.
2. **Registers** a :term:`namespace` (``col.template``, ``col.<name>``, ...),
   optional :term:`ConfigSectionSpec` rows (dotted TOML path plus integer id
   field), and optional shutdown hooks.
3. **Normalizes TOML**: each registered section becomes ``{id: row}``.
   Duplicate, missing, or non-integer ids are ``ConfigError`` (process exits 1,
   no run folder). Missing required keys fail later when the plugin calls
   ``require_item``.
4. Stores the :term:`ConfigStore` on the context.

After this, ``col.template.measure_widget_count`` works because
``import colosseum as col`` uses ``__getattr__`` to resolve a lazy namespace
proxy from the registry. Plugins also load on first ``col.<namespace>.*``
access if you skipped ``-g``, and when invoking ``-c`` commands.

Authoring a plugin is :doc:`plugins`. This chapter only covers how a run
loads whatever is already installed.

Runtime bootstrap
-----------------

``ensure_runtime_ready`` runs **before** ``main()`` on the CLI path. It is also
called from every decorator, so a direct-Python script that only
``load_config``\ s still bootstraps on the first ``@command`` /
``@measurement`` / ``@verification``.

With artifacts on (the default):

1. Allocate ``cwd/outputs/<YYYY-MM-DD_HHMMSS>_<script_stem>/`` (or the
   ``-o`` root). No ``-pass`` / ``-fail`` suffix yet.
2. Attach the ``colosseum`` logger: INFO (or DEBUG with ``-d``) to stdout,
   DEBUG to ``debug.log``.
3. Print the run header: version, Python, platform, test name, config path,
   output dir.
4. Create ``execution.sqlite`` with tables ``run_metadata``,
   ``measurements``, ``verifications``, ``commands``, ``events``, ``provenance``,
   and the completed-result tables described in :doc:`output_artifacts`.
5. Stamp ``test_case_name``, ``suite_name``, ``config_path``.
6. Log which config sections and ids loaded.

``--no-artifacts`` skips the folder and file log; SQLite is in-memory. See
:doc:`running_tests`.

``main()``: the evidence loop
-----------------------------

This is the actual test. Core does not interpret procedure logic. The script
calls plugin functions; decorators wrap every call.

Three decorator kinds, same pattern:

1. Ensure context and runtime ready.
2. Maybe skip (:term:`execution mode`).
3. Call the real function.
4. Write a SQLite row.
5. Feed :term:`ResultAggregator` (commands, verifications, and measurement ERROR).
6. Log.

.. list-table::
   :header-rows: 1
   :widths: 22 78

   * - Decorator
     - Role
   * - ``@command``
     - Stimulus or setup. Success is a ``commands`` row with ``status=PASS``.
       Returning ``CommandResult`` lets the plugin set FAIL/ERROR. An exception
       becomes ERROR: recorded, then re-raised unless ``optional=True``.
       Required command ERROR fails the run.
   * - ``@measurement``
     - Capture a value under ``(domain, command, key)``. :term:`domain` comes
       from the plugin package (``__colosseum_domain__``). Command id is derived
       from the API module path. ``key=`` is the operator-facing
       :term:`evidence key` that verifications look up. Duplicate keys are an
       error unless ``multi_row=True``. The return value is JSON-serialized.
       Exceptions become ``status=ERROR`` with a null value and re-raise unless
       ``optional=True``, which returns ``None`` and continues the script. A
       **required** measurement ERROR fails the aggregate verdict (catching the
       exception does not clear it). An optional measurement error does not
       itself change the exit code. A required verification of that missing
       value still fails the run.
   * - ``@verification``
     - Pass/fail against a prior measurement (usually the same ``key=``). The
       plugin body typically looks up the measurement and returns the actual
       value; the decorator compares it to ``expected_val`` /
       ``expected_result`` / ``tolerance`` (or ``minimum`` / ``maximum`` /
       ``exact`` / ``expected``). It may also return ``VerificationResult`` or
       a ``bool``. An omitted ``key=`` is auto-assigned (never stored empty). A
       thrown exception becomes ERROR without crashing the wrapper.
       ``optional=True`` (framework-injected like commands/measurements)
       records FAIL/ERROR but does not change the exit code.

See :doc:`measurements_verifications` for script-author rules and
:doc:`exit_codes` for the single-bit policy.

.. figure:: ../_static/uml/measurement-wrapper.png
   :alt: Measurement decorator wrapping a plugin function
   :width: 85%

   One decorated measurement call. Command and verification wrappers follow
   the same shape.

Execution modes gate the wrappers:

.. list-table::
   :header-rows: 1

   * - Mode
     - Flag
     - Commands
     - Measurements
     - Verifications
   * - ``full``
     - default
     - run
     - run
     - run
   * - ``procedure``
     - ``-p``
     - run
     - run
     - skipped (no rows)
   * - ``verify_only``
     - ``-u <prior run>``
     - skipped
     - skipped
     - run (data requirements depend on the verifier)

``--dry-run`` visits every command, measurement, and verification in call order,
including each setup, between, test, and teardown slot of ``run-suite``. Omitted
measurement keys are an error unless the procedure called ``col.auto_key()``.
Omitted verification keys are auto-assigned with a warning. On the default
``"log"`` policy the body is not called; the walk checks structure a real run
enforces (duplicate measurement keys, ``multi_row`` without ``row_index``,
signature mismatches after parameters fill-in) and logs each call. It does not
type-check arguments or emit tips. ``dry_run="call"`` runs the **real** body
(side effects happen). A callable substitute runs instead of the body and
honors ``optional=`` the same way as live mode.

``-u`` copies ``measurements`` and ``commands`` from the prior
``execution.sqlite`` and sets ``imported_from`` in metadata, then re-runs only
verifications. This controls decorator execution; it does not make every
plugin verifier an offline reader. Plain Python in ``main()`` still runs.

.. list-table:: Verification-only requirements
   :header-rows: 1

   * - Verifier family
     - Required input / limitation
   * - Numeric/text verifiers reading recorded measurements
     - Imported rows and matching keys; no live acquisition
   * - Shared field/regex and measurement timestamp deltas
     - Imported rows; timestamp deltas compare stored timestamps
   * - Shared file checks and GUI visual comparison
     - The actual files and explicit accessible paths; the DB is insufficient
   * - GUI visible/text/enabled checks
     - A live backend and target state; imported UI rows are not replayed
   * - Shared ``verify_elapsed``
     - A mark in the current timing session; old performance-counter values
       are not portable replay evidence
   * - Equipment trace/mask checks
     - Trace files plus usable artifact paths and masks; persisted path
       portability across renamed/imported runs needs a separate fix

The plugin-free ``examples/evidence_replay.py`` demonstrates a complete
numeric/text replay. Run from the core repository root::

   colosseum run examples/evidence_replay.py
   colosseum run examples/evidence_replay.py -u outputs/<completed-run>-pass

The second run skips both measurements, imports their rows, and records two
new PASS verifications. It needs no config, hardware, auxiliary files, or plugins.
The same script supports ``--no-artifacts`` for a measurement-only input
flow with console output and in-memory evidence.

CLI ``-c namespace.function,key=val`` is the same ``@command`` path without a
script: parse the spec, resolve the registered namespace, invoke, then
finalize. Commas inside quoted strings or ``[]`` / ``()`` / ``{}`` literals
belong to the value and are not treated as argument separators.

While ``main()`` runs, plugins may stash live handles in
:term:`resource cache`. Core does not know the types; at shutdown it calls
``.close()`` on anything that has it, and plugins may also register explicit
``close_all`` hooks.

If ``main()`` raises or ``sys.exit``\ s before the runner's ``endex()``, the
script runner wraps that as ``ScriptRunError``, the CLI marks a suite error
(``"test script failed"``), and ``finally: endex()`` still finalizes.

Finalize: ``endex()``
---------------------

For a single run, :term:`endex` is process-terminating: it scores the
aggregator, writes artifacts, and raises ``SystemExit`` with 0 or 1.

``finalize_run(ctx, policy=policy_for_single(run_shutdown=True))`` then:

1. Run the existing single-run plugin shutdown hooks, then close cached
   resources. Suite slots close resources but leave plugin shutdown to the suite.
2. Drain accepted listener writes, synthesize missing owed-limit checks, and
   score the aggregator. Required FAIL/ERROR/BLOCKED or an uncaught script
   error fails the run; optional failures do not.
3. Read settled evidence for report callbacks and build one compact finalized
   summary. Log the verdict, close log handlers, and stop/join the database
   writer before closing its connection.
4. Rename the result folder with ``-pass``, ``-fail``, or ``-incomplete``.
   Commit the finalized SQLite snapshot and result metadata together, then render
   ``summary.txt`` and ``summary.json`` from that conclusion and call enabled
   report listeners once. See :doc:`output_artifacts` for the stored format.
   Ctrl+C, ``SIGTERM``, and desktop Stop raise ``KeyboardInterrupt``; the CLI
   maps that to exit code ``1`` and result ``INCOMPLETE``.

Exit is only 0 or 1. Optional verification failures stay 0. A required
verification against a missing measurement is ERROR (or BLOCKED after a unit
command abort) and exits 1. See :doc:`exit_codes` and :doc:`output_artifacts`.

.. figure:: ../_static/uml/single-run-flow.png
   :alt: Single-run flow including optional report listeners
   :width: 70%

   Operator single-run path (same finalize as above).

What a finished run looks like
------------------------------

::

   outputs/2026-08-30_190512_my_test-pass/
     debug.log
     execution.sqlite
     summary.txt
     summary.json
     wats_20260830T230512_my_test.json   # only if wats listener enabled
     junit.xml                           # only if junit listener enabled

SQLite is the source of truth: every command, measurement, verification, and
runner event (``script_start``, ``script_done``, errors). Summaries and
optional :term:`WATS` / JUnit files are projections of that plus the aggregator.

Suite variant
-------------

``colosseum run-suite suite.toml`` uses the same decorators and per-script
``main()``, with a container around :term:`slot` folders.

1. Parse suite TOML: ``name``, ``setup[]``, ``tests[]`` (optional
   ``repeat_count`` / ``repeat_for``), optional ``cycle_count`` / ``cycle_for``
   (repeat the whole test list), ``between_tests[]``, ``teardown[]``,
   ``fail_fast``. The removed ``rip_cord`` key raises at load time if present.
2. Allocate a :term:`suite container` directory. Write provenance once to the
   container ``debug.log`` and ``execution.sqlite``. Console logging at this
   level does not include that snapshot.
3. For each script, ``begin_script_slot``: new aggregator, new SQLite, nested
   folder under the container.
4. Run ``main()``. ``endex()`` inside a suite **does not exit the process** -
   it finalizes that slot and returns.
5. **Test** slots affect the suite result and get full artifacts (summary plus
   enabled report listeners). Setup, between, and teardown do not; they get
   ``debug.log`` and ``execution.sqlite`` only.
6. ``fail_fast=true``: after a failing setup, between, or test slot, skip
   remaining non-teardown work and always run every teardown script. Supporting
   slot failures always set session ``suite_failed``, with or without
   ``fail_fast``. A teardown failure under fail_fast also sets
   ``suite_failed`` but does not stop later teardown scripts. The suite runner
   re-raises ``KeyboardInterrupt``; the CLI maps it to exit ``1`` /
   ``INCOMPLETE``.
7. After all slots: ``finalize_suite`` - plugin shutdown once, write container
   summaries, rename the container ``-pass`` / ``-fail`` / ``-incomplete``.
   Suite exit is 1 if any test slot failed or ``suite_failed`` is set. Each
   earlier slot finalize already closed ``resource_cache``; only shutdown hooks
   wait until this step.

See :doc:`running_suites` for TOML shape and operator flags.

.. figure:: ../_static/uml/suite-flow.png
   :alt: Suite setup, test schedule, teardown, and finalize flow
   :width: 70%

   Suite slot schedule.

Direct Python
-------------

``python my_test.py`` is the same evidence path with a different bootstrap:

1. ``load_config`` creates the context (``auto_finalize=True``) if none exists.
2. The first decorator (or ``endex()``) calls ``ensure_runtime_ready``.
3. ``main()`` then ``col.endex()``. If ``endex()`` is omitted, the atexit hook
   still finalizes.

CLI always finalizes in ``finally``, even when the script has no ``endex()``.

End-to-end picture
------------------

::

   colosseum run my_test.py -g config.toml
           |
           v
     init_context (process singleton)
           |
           v
     load_config --> colosseum.plugins entry points
           |
           v
     ensure_runtime_ready
        outputs/<stamp>_my_test/   debug.log   execution.sqlite
           |
           v
     runpy --> main()
        col.template.arm_device(...)              @command
        col.template.measure_widget_count(key=)   @measurement
        col.template.verify_widget_count(key=)    @verification
        + ResultAggregator
           |
           v
     endex() --> score --> shutdown --> rename -pass/-fail/-incomplete
              --> summaries --> SystemExit(0|1)

Core's job is that vertical spine. Instrument I/O, transports, and host checks
live in plugins behind ``col.<namespace>.*``.
