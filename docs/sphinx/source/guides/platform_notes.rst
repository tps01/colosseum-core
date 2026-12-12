Platform notes
==============

Core uses platform-neutral Python APIs. Output is written beneath ``outputs/`` in the
process working directory unless ``--no-artifacts`` is used. For virtual-environment
setup, see :doc:`installation`.

Windows
-------

Core itself needs no GUI toolkit. The optional desktop runner is
``colosseum-extensions`` (Qt / PySide6); see that package's docs for host prerequisites
(`GitHub <https://github.com/tps01/colosseum-extensions>`__).

Linux
-----

Core CLI and offline wheelhouses are headless. For the desktop runner, install
``colosseum-extensions`` and follow its platform notes for Qt libraries and display
requirements.

Hardware permissions, native libraries, and driver runtimes are plugin concerns.
Host, GUI, and Equipment document their own platform limits on those sites.
