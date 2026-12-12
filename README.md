# Colosseum Core

[![CI](https://github.com/tps01/colosseum-core/actions/workflows/ci.yml/badge.svg?branch=develop&event=pull_request)](https://github.com/tps01/colosseum-core/actions/workflows/ci.yml?query=branch%3Adevelop)

Core of the Colosseum test automation framework. It provides:

- command, measurement, and verification decorators
- TOML configuration and plugin registration
- test and test suite runners
- SQLite database, logs, summaries, and artifacts

Bench APIs live in separate plugin packages you install into the same virtual
environment. The [`colosseum-shared`](https://github.com/tps01/colosseum-shared)
plugin records and checks values through `col.shared.*`. Choose plugins by task
in the [feature directory](https://tps01.github.io/colosseum-core/guides/first_party_plugins.html).

The optional desktop runner is the separate
[`colosseum-extensions`](https://github.com/tps01/colosseum-extensions) package
(`colosseum --gui` after install). The GUI automation plugin (`colosseum-gui`)
controls applications under test through `col.gui.*`.

## Documentation

HTML hub (GitHub Pages): <https://tps01.github.io/colosseum-core/>

First-party plugins publish their own Pages sites; they are linked from that
hub. See [docs/README.md](docs/README.md) for the Sphinx build and contributor
map. Cancellation, exit codes, and path and bundle rules are in the hub guides
(Running tests, Running suites, Exit codes, Output artifacts).

## Install

Download the wheel from [GitHub Releases](https://github.com/tps01/colosseum-core/releases)
and install it in a virtual environment. Replace `<version>` with the version
number in the downloaded filename. For development, use
`python -m pip install -r requirements.txt`.

```sh
python -m pip install "./colosseum_core-<version>-py3-none-any.whl"
```

## Develop

```sh
python -m venv .venv
python -m pip install -r requirements.txt
python scripts/run_tests.py
python scripts/run_static.py
python tests/regression/run_docgen_check.py --skip-pdf
```

See [docs/DEVELOPING.md](docs/DEVELOPING.md) for details.

For core-only parser fuzzing, see [the fuzz instructions](tests/fuzz/README.md).
