"""Analysis hook: bundle every colosseum plugin installed in the build env.

PyInstaller only traces static imports. Plugin registration goes through
importlib.metadata entry points, and several plugins then import more modules
by string (lazy_module) or by pkgutil.iter_modules (instrument packages).
Those names have to be listed here or they are absent from the exe.
"""

from __future__ import annotations

import json
from importlib.metadata import PackageNotFoundError, distributions, entry_points, version
from importlib.util import find_spec
from pathlib import Path

from PyInstaller.config import CONF
from PyInstaller.utils.hooks import (
    collect_data_files,
    collect_dynamic_libs,
    collect_submodules,
    copy_metadata,
)


def _plugin_entry_points():
    discovered = entry_points()
    select = getattr(discovered, "select", None)
    if select is not None:
        return list(select(group="colosseum.plugins"))
    return list(discovered.get("colosseum.plugins", []))


def _distribution(entry_point):
    dist = getattr(entry_point, "dist", None)
    if dist is not None:
        return dist
    # Python 3.9 entry points may not expose their owning distribution.
    for candidate in distributions():
        if any(
            ep.group == "colosseum.plugins" and ep.name == entry_point.name and ep.value == entry_point.value
            for ep in candidate.entry_points
        ):
            return candidate
    return None


hiddenimports = []
datas = []
binaries = []

# colosseum/__init__.py calls metadata.version("colosseum-core") on import.
datas += copy_metadata("colosseum-core")
datas += collect_data_files("colosseum")
if find_spec("colosseum_extensions") is not None:
    hiddenimports += collect_submodules("colosseum_extensions")
    datas += collect_data_files("colosseum_extensions")
    datas += copy_metadata("colosseum-extensions")

plugin_entries = _plugin_entry_points()
plugin_versions = {}
complete_inventory = True
seen_dists = set()
for entry_point in plugin_entries:
    module_name = entry_point.value.split(":", 1)[0].strip()
    package_name = module_name.split(".", 1)[0]
    # Whole package, not just the register module. This is what puts
    # colosseum_equipment.instruments.* into the archive so
    # pkgutil.iter_modules can see them, and what pulls in lazy targets
    # such as colosseum_messaging.api.
    print(f"hook-colosseum: collecting {entry_point.name} -> {package_name}")
    hiddenimports += collect_submodules(package_name)
    datas += collect_data_files(package_name)
    binaries += collect_dynamic_libs(package_name)
    if package_name == "colosseum_equipment":
        # PyVISA imports its selected backend by name at runtime.
        for backend in ("pyvisa_py", "pyvisa_sim"):
            if find_spec(backend) is not None:
                hiddenimports.append(backend)
                datas += collect_data_files(backend)
    if package_name == "colosseum_messaging" and find_spec("netaddr") is not None:
        # Vendor matching reads these registry files through package resources.
        datas += collect_data_files("netaddr", includes=["eui/*.idx", "eui/*.txt"])

    dist = _distribution(entry_point)
    dist_name = dist.metadata.get("Name") if dist is not None else None
    if dist_name and dist.version:
        plugin_versions[dist_name] = dist.version
    else:
        complete_inventory = False
    if dist_name and dist_name not in seen_dists:
        seen_dists.add(dist_name)
        # Keep metadata available to plugins, scripts, and runtime fallback.
        datas += copy_metadata(dist_name)


def hook(hook_api):
    try:
        core_version = version("colosseum-core")
    except PackageNotFoundError:
        core_version = None
    if not complete_inventory or not core_version:
        print("WARNING: hook-colosseum: incomplete plugin metadata, using runtime discovery")
        return
    manifest = Path(CONF["workpath"]) / "_frozen_plugins.json"
    manifest.write_text(
        json.dumps({
            "schema": 1,
            "entry_points": [[ep.name, ep.value] for ep in plugin_entries],
            "core_version": core_version,
            "plugin_versions": plugin_versions,
        }),
        encoding="utf-8",
    )
    hook_api.add_datas([(str(manifest), "colosseum/plugins")])
