``colosseum.config.sections``
=============================

Declare the TOML tables a plugin owns. See :doc:`/guides/configuration_schema`.

.. autoclass:: colosseum.config.sections.ConfigSectionSpec

   Example::

      ConfigSectionSpec("acme.device", "device_id", required_keys=("host",))

.. autoexception:: colosseum.config.ConfigError
