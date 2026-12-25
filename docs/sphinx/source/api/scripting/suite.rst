``col.suite``
=============

.. automodule:: colosseum.suite
   :no-members:

See :doc:`/guides/running_suites` for a teardown example.

.. autoclass:: colosseum.suite.SlotInfo

.. autofunction:: colosseum.suite.name

.. autofunction:: colosseum.suite.output_dir

.. autofunction:: colosseum.suite.slots

.. autofunction:: colosseum.suite.test_slots

.. autofunction:: colosseum.suite.slot_dirs

   Example::

      for folder in col.suite.slot_dirs():
          print(folder / "summary.json")

.. autofunction:: colosseum.suite.current_slot

   Example::

      slot = col.suite.current_slot()
      print(slot.test_index, slot.repeat_index)

.. autofunction:: colosseum.suite.failed_slots

.. autofunction:: colosseum.suite.counts

   Example::

      counts = col.suite.counts()
      print(f"{counts['pass']}/{counts['total']} passed")

.. autofunction:: colosseum.suite.common_failures

.. autofunction:: colosseum.suite.requirements

.. autofunction:: colosseum.suite.started_at

.. autofunction:: colosseum.suite.elapsed
