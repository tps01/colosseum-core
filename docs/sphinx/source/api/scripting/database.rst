``col.database``
================

Read the current run's evidence. For inspection only: do not use these to decide
pass or fail (use ``col.endex()``). In a suite they read the current slot; in
no-artifacts mode they read the in-memory database. See
:doc:`/guides/output_artifacts` for querying a finished run's
``execution.sqlite``.

.. autofunction:: colosseum.database.read_measurements

   Example::

      for m in col.database.read_measurements():
          print(m.key, m.value, m.units)

.. autofunction:: colosseum.database.read_verifications

.. autofunction:: colosseum.database.read_run_metadata

.. autofunction:: colosseum.database.read_table

.. autoclass:: colosseum.database.MeasurementRecord

.. autoclass:: colosseum.database.VerificationRecord

.. autoclass:: colosseum.database.RunMetadataRecord
