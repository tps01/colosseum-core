``col.run``
===========

.. automodule:: colosseum.run
   :no-members:

Every function works in no-artifacts mode; only :func:`output_dir` changes
(it returns ``None``). Inside a suite, the facts describe the current slot.

.. autofunction:: colosseum.run.name

.. autofunction:: colosseum.run.script_path

.. autofunction:: colosseum.run.output_dir

   Example::

      if (folder := col.run.output_dir()) is not None:
          (folder / "notes.txt").write_text("ok")

.. autofunction:: colosseum.run.kind

.. autofunction:: colosseum.run.phase

   Example::

      if col.run.phase() == "teardown":
          ...

.. autofunction:: colosseum.run.is_dry_run

.. autofunction:: colosseum.run.started_at

.. autofunction:: colosseum.run.elapsed

.. autofunction:: colosseum.run.config_path

.. autofunction:: colosseum.run.parameters_path

.. autofunction:: colosseum.run.metadata_path

.. autofunction:: colosseum.run.outcome_so_far
