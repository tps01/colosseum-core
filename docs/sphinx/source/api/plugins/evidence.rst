``col`` (evidence decorators)
=============================

Wrap plugin functions so calls are recorded as evidence. See
:doc:`/guides/implementing_evidence` for how a decorated call flows through core.

.. autofunction:: colosseum.command

   Example::

      @col.command
      def power_on(*, channel: int) -> None:
          ...

.. autofunction:: colosseum.measurement

   Example::

      @col.measurement
      def read_voltage(*, key: str) -> float:
          return 3.3

.. autofunction:: colosseum.verification

.. autoclass:: colosseum.CommandResult

.. autoclass:: colosseum.VerificationResult

.. autoexception:: colosseum.ProceduralFault

   Example::

      raise col.ProceduralFault("fixture did not open")
