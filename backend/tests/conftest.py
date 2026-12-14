import pytest


@pytest.fixture(autouse=True)
def _own_character_library(monkeypatch, tmp_path):
    """Every test gets an empty character library, so tests never touch backend/characters/."""
    from rehearsal import library
    monkeypatch.setattr(library, "DIR", tmp_path / "characters")
