"""Tests for slicer profile loading."""
from __future__ import annotations
from src.slicer.base import load_profiles, list_profiles, get_profile
from src.slicer.registry import list_slicers

def test_load_profiles_returns_dict():
    profiles = load_profiles()
    assert isinstance(profiles, dict)
    assert len(profiles) > 0

def test_voron_profile_exists():
    load_profiles()
    profile = get_profile("voron-2.4-300")
    assert profile is not None
    assert profile.open_source is True
    assert profile.design_files_url is not None
    assert profile.build_volume_mm == [300, 300, 300]

def test_open_source_printers_have_design_urls():
    load_profiles()
    open_source = [p for p in list_profiles() if p.open_source]
    assert len(open_source) > 0
    for p in open_source:
        assert p.design_files_url, f"{p.id} is open_source but has no design_files_url"

def test_all_profiles_have_required_fields():
    load_profiles()
    for p in list_profiles():
        assert p.id
        assert p.name
        assert p.slicer in ("prusa", "cura")
        assert len(p.build_volume_mm) == 3

def test_list_slicers():
    slicers = list_slicers()
    names = [s["name"] for s in slicers]
    assert "prusa" in names
    assert "cura" in names
