``col.config``
==============

Load and read the TOML config and metadata YAML. Under ``colosseum run`` the CLI
loads them; direct Python scripts call ``load_config`` themselves. See
:doc:`/guides/configuration`.

.. autofunction:: colosseum.config.load_config

   Example::

      import colosseum as col

      col.config.load_config("config.toml")

.. autofunction:: colosseum.config.load_metadata

.. autofunction:: colosseum.config.get

   Example::

      reports = col.config.get("colosseum.reports", {})

.. autofunction:: colosseum.config.is_loaded

.. autofunction:: colosseum.config.default_test_name
