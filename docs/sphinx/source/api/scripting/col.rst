``col``
=======

Calls a script makes around its own procedure: finishing the run, numbering
keys and reading parameter values.

.. autofunction:: colosseum.endex

   Example::

      import colosseum as col

      def main() -> None:
          col.shared.measure_value(key="voltage", value=3.3)
          col.endex()

.. autofunction:: colosseum.auto_key

.. autofunction:: colosseum.load_parameter

   Example::

      limit = col.load_parameter("rail_v", field="maximum")
