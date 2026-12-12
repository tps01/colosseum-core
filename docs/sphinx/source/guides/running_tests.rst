Running test cases
==================

Direct Python execution loads configuration and calls ``col.endex()`` from the script.
The CLI initializes and finalizes the runtime around ``main()``::

   colosseum run my_test.py -g config.toml -m metadata.yaml

The CLI does not execute the script's ``if __name__ == "__main__"`` block.

See :doc:`writing_test_scripts` for a complete script with matching config TOML and
metadata YAML.

Choose an execution mode
------------------------

.. list-table::
   :header-rows: 1

   * - I want to
     - Use
   * - Execute normally
     - ``colosseum run SCRIPT -g CONFIG``
   * - Run without saved artifacts
     - ``--no-artifacts``
   * - Walk a procedure without executing decorated operations
     - ``--dry-run``
   * - Collect measurements and skip verification
     - ``--procedure``
   * - Recheck evidence from a previous run
     - ``--use-previous-output PATH``
   * - Keep the PC from sleeping during a long run
     - ``--no-sleep``
   * - Profile with pyinstrument (developer install)
     - ``--profile``

Dry run still executes ordinary Python in ``main()``. It is not a sandbox for
subprocess calls, file writes, or other undecorated code.

Single-run flow
---------------

.. figure:: ../_static/uml/single-run-flow.png
   :alt: Single-run flow from CLI through finalize and optional report listeners
   :align: center

   ``colosseum run`` loads config, resolves reports and parameters, runs
   ``main()``, writes summaries, then calls only enabled report listeners.

Argument priority (summary)
---------------------------

* **Config / metadata:** CLI ``-g`` / ``-m`` pin the store; a later script
  ``load_config`` / ``load_metadata`` is ignored unless ``force=True``. See
  :doc:`configuration`.
* **Reports:** any ``--report NAME`` replaces ``[colosseum.reports]`` for the
  process.
* **Parameters:** ``--parameters`` sets the file for this run (or, under
  ``run-suite``, the suite-level file, overriding a suite TOML ``parameters``
  path). With stacking (the default), that suite-level file merges onto each
  test entry or sibling ``parameters.toml``. See :doc:`using_parameters`.

.. figure:: ../_static/uml/config-priority.png
   :alt: Precedence for config, metadata, reports, and execution mode
   :align: center

Output directories
------------------

Normal runs create ``debug.log``, ``execution.sqlite``, ``summary.txt``, and
``summary.json`` beneath ``outputs/<timestamp>_<name>-pass/`` or
``outputs/<timestamp>_<name>-fail/``. Optional WATS
(``wats_<datetime>_<script>.json``) and JUnit (``junit.xml``) files are written
only when those report listeners are enabled (``--report`` or
``[colosseum.reports]``). See :doc:`output_artifacts`.

During execution, before the final result is known, the active directory is named
``outputs/<timestamp>_<name>/``. After ``col.endex()``, the directory is renamed with
``-pass``, ``-fail``, or ``-incomplete``.

Cancellation
~~~~~~~~~~~~

During ``colosseum run`` and ``colosseum run-suite``, Ctrl+C, POSIX ``SIGTERM``,
and desktop Stop cancel the run with result ``INCOMPLETE`` and exit code ``1``.
Cancellation skips pending suite slots, including scripted teardown. Active
script ``finally`` blocks and Core-managed resource cleanup can still run.
Saved results use the ``-incomplete`` directory suffix where applicable.
Forced termination or another interrupt during cleanup can leave partial
artifacts. See :doc:`exit_codes`.

Use ``--metadata PATH`` (or ``col.config.load_metadata``) with ``--config`` when
both config TOML and metadata YAML are required.

Use ``--no-artifacts``, ``load_config(..., no_artifacts=True)``, or
``COLOSSEUM_NO_ARTIFACTS=1`` for console logging and in-memory SQLite without files.
Use this for procedures that do not save files. Plugin commands that need an
output directory (screenshots, trace/IQ exports, host-profile or telemetry
captures) raise an error in this mode; they do not turn into in-memory captures.
See the utility-scripts section of :doc:`writing_test_scripts`.

Pass ``-d`` or ``--debug`` to include DEBUG messages on stdout. The persisted log always
includes DEBUG messages.

CLI options
-----------

Shared path and config flags for ``colosseum run`` and ``colosseum run-suite``:

- ``-i/--input-dir PATH`` - base directory for the positional script or suite path
  only (joined with the positional argument; pass a basename when using ``-i``)
- ``-o/--output-dir PATH`` - custom output root for timestamped run folders (default:
  ``cwd/outputs``)
- ``-g/--config PATH`` - config TOML (short form ``-g``); resolved from the process
  cwd and not affected by ``-i``
- ``-m/--metadata PATH`` - metadata YAML (short form ``-m``); likewise cwd-relative
- ``-d/--debug`` - include DEBUG logs on stdout
- ``--no-artifacts`` - in-memory SQLite and console logging only
- ``--no-sleep`` - prevent system sleep until the run or suite completes
  (screen may still blank or lock; uses wakepy ``keep.running``)
- ``--profile`` - profile with pyinstrument; write ``profile.html`` under the
  output directory (text only with ``--no-artifacts``). ``pyinstrument`` is a
  developer dependency (``requirements.txt``) and is not installed with a
  runtime-only install; ``--profile`` reports an error until you install the
  developer dependencies.
- ``--dry-run`` - walk each script and log every command, measurement, and
  verification. The default policy logs arguments and does not call the function;
  a decorator can opt in to a substitute (see :doc:`plugins`). Omitted
  measurement keys fail the slot unless the script called ``col.auto_key()``
  (the ERROR text suggests ``key=`` or ``col.auto_key()``). The walk checks
  duplicate measurements, ``multi_row`` row indexes, and call signatures. It does
  not type-check arguments and does not produce tips. ``debug.log``,
  ``summary.txt``, and ``summary.json`` are still written. ``run-suite
  --dry-run`` uses the same walk on every slot.
- ``--parameters PATH`` - parameters TOML (limits and per-key kwargs) for this run
- ``--report NAME`` - enable a report listener (``wats``, ``junit``); repeatable.
  When any ``--report`` is present, that set replaces ``[colosseum.reports]``

``colosseum run`` additionally supports:

- ``-p/--procedure`` - run commands and measurements; skip verifications
- ``-u/--use-previous-output PATH`` - import prior measurements/commands from a completed
  run directory and re-run verifications only (mutually exclusive with ``-p``).
  For Windows quoted paths, see :doc:`troubleshooting`.
- ``--show-faults`` - opt-in ``faulthandler`` crash dumps for this run

``--dry-run`` cannot be combined with ``-p`` / ``--procedure``, ``-u`` /
``--use-previous-output``, or ``--no-artifacts``.

``colosseum -c namespace.function,key=val`` invokes a registered ``@command``
without a script (then finalizes). Commas inside quoted strings or
``[]`` / ``()`` / ``{}`` literals belong to the value. See
:doc:`runtime_execution` for the parse rules.

Examples::

   colosseum run my_test.py -i scripts -g config/config.toml -m config/metadata.yaml
   colosseum run -o D:/test_runs my_test.py -g config/config.toml
   colosseum run scripts/my_test.py -p -g config/config.toml
   colosseum run scripts/my_test.py -u outputs/2026-01-01_120000_my_test-pass -g config/config.toml
   colosseum run scripts/my_test.py -u "D:\runs\prior run" -g config/config.toml
   colosseum run scripts/my_test.py -u "D:/runs/prior run/" -g config/config.toml
   colosseum run scripts/my_test.py --parameters limits.toml --report wats --report junit -g config/config.toml
   colosseum run scripts/my_test.py --dry-run -g config/config.toml
   colosseum run-suite suite.toml --dry-run -g config/config.toml

See :doc:`running_suites` for suite-specific flags (including ``-p`` on test slots).

Offline evidence replay
-----------------------

Verification-only execution imports the previous run's measurements and
commands into a new run, skips decorated acquisitions/actions, and reruns
verifiers. New limits do not refresh the measurement or contact the device.

After the passing run in :doc:`quickstart`, create the ``tight.toml`` from
:doc:`using_parameters`, then substitute the actual completed folder below::

   colosseum run my_test.py -g config.toml --parameters tight.toml --use-previous-output outputs/<timestamp>_my_test-pass

The recorded 3.3 is checked against 3.5 +/- 0.05 and fails. The previous run
stays intact; inspect the newly created run folder. Keep the procedure and keys
compatible with the original acquisition. Verifiers that inspect live UI or
files can still need those resources; a database cannot recreate them.

Desktop runner
--------------

The optional desktop runner is the separate ``colosseum-extensions`` package
(`GitHub <https://github.com/tps01/colosseum-extensions>`__,
`docs <https://tps01.github.io/colosseum-extensions/>`__). Install it into the same
environment as ``colosseum-core``, then launch with ``colosseum --gui`` (or
``colosseum-extensions`` / ``python -m colosseum_extensions.ui``).

Use it to run tests or suites and browse completed runs (log stream, summaries,
and output folders). Detailed evidence remains in ``execution.sqlite`` and the
generated reports; see :doc:`output_artifacts`.
