import pytest


@pytest.fixture(autouse=True)
def _own_character_library(monkeypatch, tmp_path):
    """Every test gets an empty character library, so tests never touch backend/characters/."""
    from rehearsal import library
    monkeypatch.setattr(library, "DIR", tmp_path / "characters")


@pytest.fixture(autouse=True)
def _own_leak_log(monkeypatch, tmp_path):
    """Tests write caught leaks to a temporary folder, never backend/leaks/."""
    from rehearsal import scenes
    monkeypatch.setattr(scenes, "LEAKS_DIR", tmp_path / "leaks")


@pytest.fixture(autouse=True)
def _own_gap_log(monkeypatch, tmp_path):
    """Tests write builder gap reports to a temporary folder, never backend/gaps/."""
    from rehearsal import draft
    monkeypatch.setattr(draft, "GAPS_DIR", tmp_path / "gaps")
    from rehearsal import catalog
    monkeypatch.setattr(catalog, "MINE", tmp_path / "catalog_mine")
    monkeypatch.setattr(catalog, "PLAYED", tmp_path / "played.json")  # nor uses written during play
    catalog.reload()  # never your own entries
    yield
    catalog.reload()  # forget entries a test made
