Glossary
========

Terms used in the runtime and in the user guides. See
:doc:`runtime_execution` for the execution walkthrough.

.. glossary::

   artifacts
      Files written for a completed run: ``debug.log``, ``execution.sqlite``,
      and summaries. Optional report listeners (WATS, JUnit) may add files when
      enabled. Disabled with ``--no-artifacts``.

   auto_key
      ``col.auto_key()``. Opts the current procedure into numbering omitted
      measurement and verification keys (``"1"``, ``"2"``, …) independently.
      Verifications always receive a numeric key when ``key=`` is omitted, even
      without this call (with a warning). Measurements raise unless
      ``auto_key`` was called. The first assignment logs a warning that later
      verifications may fail if they expect a specific key.

   BLOCKED
      Verification status for an owed limit key that was never measured,
      usually after a required command aborted. Counts like ``FAIL`` for the
      aggregate result.

   command
      A decorated plugin call that records a stimulus or setup step in the
      ``commands`` table. Distinct from a CLI subcommand such as
      ``colosseum run``.

   ConfigSectionSpec
      (Plugin authors.) Plugin-owned declaration of one TOML table: dotted path,
      integer id field, and required/optional keys.

   ConfigStore
      (Plugin authors.) Loaded config TOML on the :term:`RuntimeContext`: raw
      nested dict plus ID-indexed plugin sections.

   domain
      Evidence namespace string stored on each SQLite row (for example
      ``template`` or ``core``). Resolved from ``__colosseum_domain__`` or
      the registered plugin namespace.

   dry run
      ``--dry-run``. Walks each decorated command, measurement, and verification
      without calling the body (default policy). Plain Python in ``main()`` still
      runs. See :doc:`running_tests`.

   DUT
      Device under test. The unit the procedure exercises.

   endex
      ``col.endex()``. Finalizes the active run or suite slot: scores
      outcomes, writes artifacts, and (for a single run) exits the process.

   evidence
      Persisted command, measurement, verification, and event rows for one
      run or slot. SQLite is the source of truth; summaries are projections.

   evidence key
      The ``key=`` argument that ties a measurement to later verifications
      (and often to a command). Unique per ``(domain, command, key, row_index)``
      unless ``multi_row=True``.

   execution mode
      ``full`` (default), ``procedure`` (``-p``, skip verifications), or
      ``verify_only`` (``-u``, import prior measurements/commands and re-run
      verifications).

   extensions
      The ``colosseum-extensions`` package: optional desktop runner
      (``colosseum --gui``). Distinct from the ``colosseum-gui`` automation
      plugin and from the copy-out :term:`testware library`.

   fail_fast
      Suite TOML setting. Use ``false`` to continue after slot failures,
      ``true`` to stop after a setup, between, or test slot failure, or
      ``"error"`` to stop after an error in a test slot. Teardown follows
      a fail-fast stop. See :ref:`suite-fail-fast`.

   INCOMPLETE
      Overall result when a run or suite is cancelled (Ctrl+C, ``SIGTERM``,
      desktop Stop). Exit code is still ``1``. Output folders use the
      ``-incomplete`` suffix where applicable.

   load_parameter
      ``col.load_parameter(key, field=...)``. Returns one field from the loaded
      :term:`parameters file`. A missing key returns ``None``. Values are returned
      as ``tomllib`` loaded them (real arrays and tables). See :doc:`using_parameters`.

   measurement
      A decorated plugin call that stores a captured value under
      ``(domain, command, key)`` in the ``measurements`` table.

   namespace
      The string passed to ``register_namespace``. Scripts call
      ``col.<namespace>.*`` (for example ``col.template``).

   optional
      ``optional=True`` on a command, measurement, or verification. Command and
      verification FAIL/ERROR/BLOCKED is recorded but does not change the
      aggregate exit code. An optional measurement ERROR is recorded with a
      null value and does not abort the script or change the exit code by
      itself. A required verification of that missing value still fails the run.

   parameters file
      Optional TOML whose tables are evidence keys and values are kwargs for
      ``key=`` calls. Suite runs resolve a suite-level file from ``--parameters``
      or suite TOML ``parameters``, and a test-level file from a suite entry or
      sibling ``parameters.toml``. Stacking merges them by default. See
      :doc:`using_parameters`.

   plugin
      A separate Python distribution with a ``colosseum.plugins`` entry
      point. ``register(registry)`` exposes a namespace and optional config
      sections. See :doc:`plugins`.

   ProceduralFault
      Exception meaning the procedure could not be carried out (for example a
      resource that never opened, or an unreadable parameters file). Command
      rows record ``cause=procedural``. A silent DUT stays ``cause=unit``.

   resource cache
      ``RuntimeContext.resource_cache``. Plugin-owned live objects
      (connections, sessions). Core calls ``.close()`` at shutdown when
      present; plugins may also register shutdown hooks.

   ResultAggregator
      (Plugin authors.) In-memory list of command and verification outcomes.
      Required FAIL, ERROR, or BLOCKED (or a marked script error) produces exit
      code 1.

   RuntimeContext
      Process-wide singleton for one run or suite: config, plugins, SQLite,
      aggregator, output path, and execution mode. Retrieved with
      ``get_context()``.

   slot
      One script execution inside a suite (setup, test, between_tests, or
      teardown). Each slot has its own SQLite file and nested output folder.

   suite container
      Timestamped directory that holds slot folders, the suite roll-up
      ``summary.txt`` / ``summary.json``, and one provenance snapshot in
      ``debug.log`` and ``execution.sqlite``. Renamed ``-pass``, ``-fail``, or
      ``-incomplete`` after finalize.

   testware library
      The ``colosseum-library`` catalog of copy-out example test stubs. Not a
      plugin and not installed with pip. See :doc:`testware_library`.

   verification
      A decorated plugin call that records PASS, FAIL, ERROR, or BLOCKED
      against prior evidence, usually by :term:`evidence key`.

   WATS
      Opt-in JSON test report (WSJF format) written as
      ``wats_<UTC>_<script>.json`` when the ``wats`` report listener is
      enabled (``[colosseum.reports]`` or ``--report wats``). Metadata YAML
      enriches identity fields when provided.
