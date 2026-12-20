"""Unit tests for freeze packaging helpers (no PyInstaller run)."""

from __future__ import annotations

import json
import runpy
import stat
import sys
import tarfile
import zipfile
from importlib import resources
from types import SimpleNamespace
from typing import TYPE_CHECKING

import pytest
from colosseum.tools import build_executable as build_executable_mod
from colosseum.tools.build_executable import (
    _launcher_name,
    _plugin_package_path_roots,
    archive_app,
)

if TYPE_CHECKING:
    from pathlib import Path


def test_hook_is_packaged_as_resource() -> None:
    hook = resources.files("colosseum").joinpath("hooks", "hook-colosseum.py")
    assert hook.is_file()


@pytest.mark.parametrize("with_messaging", [False, True])
def test_hook_collects_netaddr_registry_data_for_messaging(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, *, with_messaging: bool,
) -> None:
    import importlib.metadata
    import importlib.util

    import PyInstaller.utils.hooks as hooks
    from PyInstaller.config import CONF

    plugin = SimpleNamespace(name="messaging", value="colosseum_messaging:register")
    entries = SimpleNamespace(select=lambda **_kwargs: [plugin] if with_messaging else [])
    monkeypatch.setattr(importlib.metadata, "entry_points", lambda: entries)
    legacy_ep = SimpleNamespace(group="colosseum.plugins", name=plugin.name, value=plugin.value)
    dist = SimpleNamespace(entry_points=[legacy_ep], metadata={"Name": "colosseum-messaging"}, version="1.2")
    monkeypatch.setattr(importlib.metadata, "distributions", lambda: [dist])
    monkeypatch.setattr(importlib.metadata, "version", lambda _name: "3.0")
    monkeypatch.setitem(CONF, "workpath", str(tmp_path))
    monkeypatch.setattr(importlib.util, "find_spec", lambda name: object() if name == "netaddr" else None)
    monkeypatch.setattr(hooks, "collect_submodules", lambda _name: [])
    monkeypatch.setattr(hooks, "collect_dynamic_libs", lambda _name: [])
    monkeypatch.setattr(hooks, "copy_metadata", lambda _name: [])
    calls = []

    def collect(name: str, **kwargs: object) -> list[tuple[str, str]]:
        calls.append((name, kwargs))
        return []

    monkeypatch.setattr(hooks, "collect_data_files", collect)
    hook = resources.files("colosseum").joinpath("hooks", "hook-colosseum.py")
    manifest_data = []
    with resources.as_file(hook) as path:
        namespace = runpy.run_path(str(path))
        namespace["hook"](SimpleNamespace(add_datas=manifest_data.extend))
    registry_calls = [kwargs for name, kwargs in calls if name == "netaddr"]
    assert registry_calls == ([{"includes": ["eui/*.idx", "eui/*.txt"]}] if with_messaging else [])
    manifest = tmp_path / "_frozen_plugins.json"
    assert manifest_data == [(str(manifest), "colosseum/plugins")]
    assert json.loads(manifest.read_text(encoding="utf-8")) == {
        "schema": 1,
        "entry_points": [[plugin.name, plugin.value]] if with_messaging else [],
        "core_version": "3.0",
        "plugin_versions": {"colosseum-messaging": "1.2"} if with_messaging else {},
    }


def test_plugin_package_path_roots_dedupes_and_skips_missing(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    root_a = tmp_path / "plugin_a"
    root_b = tmp_path / "plugin_b"
    extensions_root = tmp_path / "editable_extensions"
    root_a.mkdir()
    root_b.mkdir()

    eps = [
        SimpleNamespace(value="plugin_a:register"),
        SimpleNamespace(value="plugin_a.api:register"),
        SimpleNamespace(value="plugin_b:register"),
        SimpleNamespace(value="missing_plugin:register"),
    ]
    monkeypatch.setattr(
        build_executable_mod,
        "_discovered_for_group",
        lambda _group: eps,
    )

    def fake_get_package_paths(name: str) -> tuple[str, str]:
        mapping = {
            "plugin_a": (str(root_a), str(root_a / "plugin_a")),
            "plugin_b": (str(root_b), str(root_b / "plugin_b")),
            "colosseum_extensions": (str(extensions_root), str(extensions_root / "colosseum_extensions")),
        }
        if name not in mapping:
            raise ValueError(name)
        return mapping[name]

    import PyInstaller.utils.hooks as hooks_mod

    monkeypatch.setattr(hooks_mod, "get_package_paths", fake_get_package_paths)

    assert _plugin_package_path_roots() == [str(root_a), str(root_b), str(extensions_root)]


def test_plugin_package_path_roots_skips_roots_on_sys_path(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    import PyInstaller.utils.hooks as hooks_mod

    site_packages = tmp_path / "site-packages"
    editable_root = tmp_path / "plugin_src"
    site_packages.mkdir()
    editable_root.mkdir()
    listed = str(site_packages).upper() if sys.platform == "win32" else str(site_packages)
    monkeypatch.setattr(sys, "path", [listed])
    monkeypatch.setattr(
        build_executable_mod,
        "_discovered_for_group",
        lambda _group: [
            SimpleNamespace(value="installed_plugin:register"),
            SimpleNamespace(value="editable_plugin:register"),
        ],
    )
    mapping = {
        "installed_plugin": (str(site_packages), str(site_packages / "installed_plugin")),
        "editable_plugin": (str(editable_root), str(editable_root / "editable_plugin")),
    }

    def fake_get_package_paths(name: str) -> tuple[str, str]:
        if name not in mapping:
            raise ValueError(name)
        return mapping[name]

    monkeypatch.setattr(hooks_mod, "get_package_paths", fake_get_package_paths)

    assert _plugin_package_path_roots() == [str(editable_root)]


def _fake_app_dir(tmp_path: Path) -> Path:
    app_dir = tmp_path / "colosseum"
    app_dir.mkdir()
    launcher = app_dir / _launcher_name()
    launcher.write_text("launcher", encoding="utf-8")
    internal = app_dir / "_internal"
    internal.mkdir()
    (internal / "payload.txt").write_text("payload", encoding="utf-8")
    return app_dir


def test_archive_app_zip(tmp_path: Path) -> None:
    app_dir = _fake_app_dir(tmp_path)
    archive = archive_app(app_dir, kind="zip")
    assert archive.name == "colosseum.zip"
    assert archive.is_file()
    with zipfile.ZipFile(archive) as zf:
        names = set(zf.namelist())
    assert f"colosseum/{_launcher_name()}" in names
    assert "colosseum/_internal/payload.txt" in names


def test_archive_app_gztar(tmp_path: Path) -> None:
    app_dir = _fake_app_dir(tmp_path)
    launcher = app_dir / _launcher_name()
    mode = launcher.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH
    launcher.chmod(mode)

    archive = archive_app(app_dir, kind="gztar")
    assert archive.name == "colosseum.tar.gz"
    assert archive.is_file()
    with tarfile.open(archive, "r:gz") as tf:
        names = set(tf.getnames())
        member = tf.getmember(f"colosseum/{_launcher_name()}")
    assert f"colosseum/{_launcher_name()}" in names
    assert "colosseum/_internal/payload.txt" in names
    assert member.mode & stat.S_IXUSR


def test_archive_app_missing_launcher(tmp_path: Path) -> None:
    app_dir = tmp_path / "colosseum"
    app_dir.mkdir()
    (app_dir / "_internal").mkdir()
    with pytest.raises(SystemExit, match="_internal"):
        archive_app(app_dir, kind="zip")


def test_archive_app_missing_internal(tmp_path: Path) -> None:
    app_dir = tmp_path / "colosseum"
    app_dir.mkdir()
    (app_dir / _launcher_name()).write_text("launcher", encoding="utf-8")
    with pytest.raises(SystemExit, match="_internal"):
        archive_app(app_dir, kind="zip")


def test_default_archive_kind_matches_platform(tmp_path: Path) -> None:
    app_dir = _fake_app_dir(tmp_path)
    archive = archive_app(app_dir)
    if sys.platform == "win32":
        assert archive.suffix == ".zip"
    else:
        assert archive.name.endswith(".tar.gz")
