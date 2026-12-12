from __future__ import annotations

import json
import sys
from types import SimpleNamespace

import pytest
from colosseum.plugins import _frozen, loader
from colosseum.plugins.registry import PluginRegistrationError, PluginRegistry
from colosseum.runner import provenance


def _unexpected(*_args):
    pytest.fail("Unexpected package metadata scan")


@pytest.fixture
def manifest_path(tmp_path, monkeypatch):
    path = tmp_path / "manifest.json"
    monkeypatch.setattr(_frozen, "_MANIFEST_PATH", path)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    _frozen._read_manifest.cache_clear()
    yield path
    _frozen._read_manifest.cache_clear()


@pytest.mark.parametrize("with_plugins", [False, True])
def test_frozen_inventory_replaces_metadata_scans(manifest_path, monkeypatch, with_plugins):
    entries = [["z", "missing_plugin_z:register"], ["a", "missing_plugin_a:register"]] if with_plugins else []
    versions = {"Z-plugin": "2.0", "a-plugin": "1.0"} if with_plugins else {}
    manifest_path.write_text(json.dumps({
        "schema": 1,
        "entry_points": entries + entries,
        "core_version": "3.0",
        "plugin_versions": versions,
    }), encoding="utf-8")
    monkeypatch.setattr(loader, "entry_points", _unexpected)
    monkeypatch.setattr(provenance, "distributions", _unexpected)
    assert [[ep.name, ep.value] for ep in loader.entry_points_for_group(_frozen.PLUGIN_GROUP)] == entries
    manifest_path.unlink()  # Provenance shares the already loaded inventory.
    selected_versions, selected_plugins = provenance.selected_packages()
    assert selected_versions == {"colosseum-core": "3.0", **versions}
    assert list(selected_versions) == sorted(selected_versions, key=str.casefold)
    assert selected_plugins == sorted(versions, key=str.casefold)
    if with_plugins:
        with pytest.raises(PluginRegistrationError, match=r"entry point `z`"):
            loader.ensure_plugins_loaded(PluginRegistry())


@pytest.mark.parametrize(
    "content, frozen", [(None, True), ("invalid", True), ('{"schema": 2}', True), ("invalid", False)],
)
def test_dynamic_discovery_fallback(manifest_path, monkeypatch, content, frozen):
    if content is not None:
        manifest_path.write_text(content, encoding="utf-8")
    monkeypatch.setattr(sys, "frozen", frozen)
    messages = []
    monkeypatch.setattr(_frozen, "get_logger", lambda _name: SimpleNamespace(warning=lambda *args: messages.append(args)))
    entry = SimpleNamespace(name="probe", value="probe:register")
    monkeypatch.setattr(loader, "_discovered_for_group", lambda _group: [entry])
    monkeypatch.setattr(provenance, "distributions", lambda: [])
    monkeypatch.setattr(provenance, "distribution", lambda _name: SimpleNamespace(version="1"))
    assert loader.entry_points_for_group(_frozen.PLUGIN_GROUP) == [entry]
    assert provenance.selected_packages() == ({"colosseum-core": "1"}, [])
    assert len(messages) == int(frozen and content is not None)
