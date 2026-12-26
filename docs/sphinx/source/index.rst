Colosseum
=========

**Pitting devices under test against requirements**

Colosseum is a Python test automation framework.

This site is the **documentation hub** for Colosseum core. Install from GitHub
Release wheels. First-party plugins publish their own
GitHub Pages sites (linked below). Copy-out test stubs live in the
`colosseum-library <https://github.com/tps01/colosseum-library>`__ catalog; see
:doc:`guides/testware_library`.

How Colosseum works
-------------------

Colosseum runs Python test scripts that call plugins to control equipment,
communicate with devices, collect measurements, and verify results. A script's
``main()`` contains the procedure. The runner initializes the framework,
executes that procedure, records evidence, and generates a result summary.

``colosseum-shared`` is a separate plugin you install beside core. Through
``col.shared.*`` a procedure can record and check a literal value::

   import colosseum as col

   def main() -> None:
       col.shared.measure_value(key="voltage", value=3.3)
       col.shared.verify.verify_field(key="voltage", expected_val=3.3, tolerance=0.1)

See :doc:`guides/quickstart` for the complete runnable example. Scripts run
individually or in suites. The optional **desktop runner** is the separate
`colosseum-extensions <https://github.com/tps01/colosseum-extensions>`__ package
(``colosseum --gui`` after install). The **GUI automation plugin**
(``colosseum-gui``) instead controls the application under test through
``col.gui.*``.

.. toctree::
   :maxdepth: 1
   :caption: Getting started

   guides/installation
   guides/quickstart
   guides/first_party_plugins
   guides/writing_test_scripts

.. toctree::
   :maxdepth: 2
   :titlesonly:
   :caption: User guide

   guides/measurements_verifications
   guides/running_tests
   guides/configuration
   guides/using_parameters
   guides/running_suites
   guides/output_artifacts
   guides/exit_codes
   guides/testware_library
   guides/freezing
   api/scripting/index

.. toctree::
   :maxdepth: 1
   :caption: Reference and troubleshooting

   guides/glossary
   guides/platform_notes
   guides/troubleshooting

.. toctree::
   :maxdepth: 2
   :titlesonly:
   :caption: Development

   guides/runtime_execution
   guides/plugins
   guides/implementing_evidence
   guides/configuration_schema
   guides/python_imports
   api/plugins/index

First-party plugins
-------------------

Choose APIs by task in :doc:`guides/first_party_plugins`. Each plugin site
contains getting-started guides, workflows, configuration, and API reference.

* `colosseum-equipment <https://tps01.github.io/colosseum-equipment/>`__ —
  instruments and I/O (`col.equipment.*`, `col.io.*`) —
  `GitHub <https://github.com/tps01/colosseum-equipment>`__
* `colosseum-gui <https://tps01.github.io/colosseum-gui/>`__ —
  product UI automation (`col.gui.*`) —
  `GitHub <https://github.com/tps01/colosseum-gui>`__
* `colosseum-extensions <https://tps01.github.io/colosseum-extensions/>`__ —
  optional desktop runner / inspector (`colosseum --gui`) —
  `GitHub <https://github.com/tps01/colosseum-extensions>`__
* `colosseum-host <https://tps01.github.io/colosseum-host/>`__ —
  local host prerequisites and telemetry (`col.host.*`) —
  `GitHub <https://github.com/tps01/colosseum-host>`__
* `colosseum-messaging <https://tps01.github.io/colosseum-messaging/>`__ —
  HTTP, Redis, ZMQ, MQTT, SSH, SCP (`col.messaging.*`) —
  `GitHub <https://github.com/tps01/colosseum-messaging>`__
* `colosseum-shared <https://tps01.github.io/colosseum-shared/>`__ —
  wait, measure, verify, regex, parsing, prompts (`col.shared.*`) —
  `GitHub <https://github.com/tps01/colosseum-shared>`__
