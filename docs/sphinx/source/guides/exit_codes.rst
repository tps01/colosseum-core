Exit codes
==========

Colosseum exits ``0`` or ``1``:

.. list-table::
   :header-rows: 1

   * - Code
     - Meaning
   * - ``0``
     - All required verifications, commands, and measurements passed. For suites,
       all **test** slots passed and session ``suite_failed`` is unset. Supporting
       slot failures (setup, ``between_tests``, teardown) always set
       ``suite_failed``.
   * - ``1``
     - Otherwise: a required FAIL, ERROR, or BLOCKED outcome; a required command
       or measurement ERROR; a cancelled run (result ``INCOMPLETE``); or another
       failure that marks the run or suite unsuccessful.

Cancellation (Ctrl+C, POSIX ``SIGTERM``, desktop Stop) stores overall result
``INCOMPLETE`` and still exits ``1``. Pending suite slots, including scripted
teardown, are skipped. See :doc:`running_tests`.

Optional verifications and optional commands (``optional=True``) are recorded and
appear in ``summary.txt`` but do not change the exit code. An optional measurement
error is recorded with a null value and does not abort the script; it does not
change the exit code by itself. A **required** measurement ERROR fails the run
even if the script catches the exception. A required verification of a missing
value still fails the run.

Call ``col.endex()`` at the end of direct-Python tests to flush artifacts and exit
with the correct code. The CLI finalizes the slot when ``main()`` returns even if
the script never calls ``endex()``.
