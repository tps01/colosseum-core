# Developing Colosseum Core

Core is independently buildable and testable. Sibling plugin checkouts are not
required.

This page is **Part 1** (setup and checks). **Part 2** (runtime execution and
plugin authoring) is later on this page and in the Sphinx PDF manual.

## Part 1: Setup

```sh
python -m venv .venv
# Windows: .venv\Scripts\activate
# Linux/macOS: source .venv/bin/activate
python -m pip install -U pip setuptools wheel
python -m pip install -r requirements.txt
```

`requirements.txt` editable-installs the package and adds test, static-analysis,
and docs tooling. A plain wheel install (`pip install .` or a release wheel)
includes only runtime dependencies.

Black formats Python code with a 120-character line length, matching Ruff.
To format production code and maintainer scripts, run
`python -m black colosseum scripts`. To preview formatting changes without
editing files, use `python -m black --check --diff colosseum scripts`.

## Checks

```sh
python scripts/run_tests.py
python scripts/run_static.py
python tests/regression/run_soak_sim.py --count 5
python tests/regression/run_docgen_check.py --skip-pdf
python -m build
```

The PDF is the primary Sphinx manual and needs `latexmk`. CI builds HTML on
every change as a backup; release automation builds the PDF.

## Boundaries

- Keep hardware, transport, host, network, and protocol behavior in plugins.
- Test plugin discovery with test doubles; do not install sibling repositories
  in core CI.
- Keep plugin packages responsible for their own device examples, simulation
  fixtures, and
  integration tests.
- Core may document the plugin specification but must not hard-code first-party
  plugin modules.

## Part 2: Runtime execution and plugins

Sphinx PDF Part 2 (**Developing Colosseum**) is the primary write-up:

- [Runtime execution](sphinx/source/guides/runtime_execution.rst)
- [Plugins and extensions](sphinx/source/guides/plugins.rst)
- [Glossary](sphinx/source/guides/glossary.rst) (PDF appendix)

Build the PDF with `python scripts/docgen/build_all.py` (`latexmk` required).
HTML is the same sources: `python scripts/docgen/build_all.py --skip-pdf`.

## Releases

Release tags use `v<version>` and must match `project.version` in
`pyproject.toml`.
The release workflow publishes the core wheel, sdist, and core documentation.


## Dependency license policy

`python scripts/run_static.py --tool licenses` scans every installed Python
distribution, including transitive and development dependencies. Run it in a
clean project environment. This audit is manual and excluded from the default
static suite and CI while policy findings are reviewed. Evidence is written to
`build/license-report.json`.

`tests/static/license_policy.json` maps the allowlist in the Rules section of `AGENTS.md` to SPDX
identifiers; the check fails if their entries drift. Exact legacy aliases are
supported, but generic BSD labels, unknown licenses, and unrecognized license
text require review. SPDX `OR` permits an approved choice; `AND` requires every
term to be approved. `WITH` exceptions are not stripped or implicitly approved.
LGPL is not automatically approved: the unmodified-artifact condition requires
review, which metadata alone cannot establish. PyInstaller is the specific
exception documented in the Rules section of `AGENTS.md`; its expected license metadata is checked
without approving the same license for other packages. Do not broaden mappings
or ignore packages just to make CI pass.

This checks declared package metadata. It does not scan copied source, verify
license text, or discover native components omitted from that metadata. The
allowlist is project policy, not a general permissive/copyleft classifier.
