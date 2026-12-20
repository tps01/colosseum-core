Packaging a standalone executable
=================================

The intended way to run Colosseum is still ``colosseum run`` and
``colosseum run-suite`` from a Python virtual environment with core and the
plugins you need installed. See :doc:`installation` and :doc:`running_tests`.

This page describes an **optional** packaging path for people who want a
standalone onedir bundle (a launcher plus an ``_internal`` folder) that they
can ship without asking operators to create a venv. It is not required for
normal use of the framework.

What gets frozen
----------------

``python -m colosseum.tools.build_executable`` freezes the **active**
environment. Every distribution that exposes a ``colosseum.plugins`` entry
point in that environment is collected into the bundle, along with colosseum
core. Install only the plugins you want to ship before you build.
The bundle records its plugin entry points and distribution versions at build
time. The frozen runner uses this record for plugin registration and run
provenance, and falls back to metadata discovery if the record is unavailable
or invalid. Standard Python installs discover plugins from installed packages.
If ``colosseum-extensions`` is installed, its desktop UI is also bundled and
opening the launcher without arguments starts the UI. Rebuild existing bundles
after installing the extension.

On Windows, double-clicking the launcher (or starting it with ``--gui``) closes
the console it owns when the UI starts, including a Windows Terminal window
that Windows opened for it. The console can appear briefly. Invoking the
launcher from an existing terminal keeps that terminal available.

Test scripts, suite TOML files, and config files stay **outside** the archive.
Operators run the frozen launcher the same way they would the CLI::

   colosseum.exe run my_test.py -g config.toml
   colosseum.exe run-suite suite.toml -g config.toml

On Linux and macOS the launcher is named ``colosseum`` (no ``.exe``).

Build steps
-----------

1. Create and activate a virtual environment, then install core and the plugin
   wheels you need (see :doc:`installation`). A normal core install already
   pulls in PyInstaller. Prefer wheel (non-editable) plugin installs in the
   freeze environment so the bundle matches what operators ship.

2. From the project directory that holds your scripts and configs, run::

      python -m colosseum.tools.build_executable

Outputs
-------

PyInstaller writes an onedir layout under ``dist/colosseum/``:

* Windows: ``colosseum.exe`` next to ``_internal/``
* Linux / macOS: ``colosseum`` next to ``_internal/``

The same command then packs that folder into an archive next to it:

* Windows: ``dist/colosseum.zip``
* Linux / macOS: ``dist/colosseum.tar.gz``

Members use a ``colosseum/`` prefix, so extracting the archive recreates a
runnable directory.

Paths and bundle members
------------------------

Test scripts, suite TOML, and config stay outside the archive. Linked scripts
follow the platform's Python behavior for sibling imports. Relative suite
entries start beside the suite TOML. Executable ZIP bundles require regular
files and directories. Tar bundles can include relative symlinks whose targets
are inside the bundle. See :doc:`output_artifacts` for artifact path rules.

Limits
------

* Equipment bundles collect the installed PyVISA-py and PyVISA-sim backends,
  including the default simulator definition. Keep custom simulator YAML with
  the bench configuration that references it.
* System instrument libraries such as NI-VISA are not copied into the bundle.
  Install them on the target machine when your config uses VISA instruments.
* Playwright browsers are a separate download; freezing ``colosseum-gui`` does
  not ship browser binaries.
* Adding or removing a plugin means rebuilding the executable.
