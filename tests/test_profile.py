from dc import profile


def test_profile_save_load_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(profile, "PROFILE_PATH", tmp_path / "profile.json")
    saved = profile.save_profile({"name": "  Игрок ", "notes": ["любит мрачные истории", "  ", "плут"]})
    assert saved["name"] == "Игрок"
    assert saved["notes"] == ["любит мрачные истории", "плут"]  # пустые отфильтрованы
    assert profile.load_profile() == saved


def test_profile_default_when_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(profile, "PROFILE_PATH", tmp_path / "nope.json")
    assert profile.load_profile() == {"name": "", "notes": []}


def test_profile_truncates_notes(tmp_path, monkeypatch):
    monkeypatch.setattr(profile, "PROFILE_PATH", tmp_path / "p.json")
    saved = profile.save_profile({"name": "x", "notes": [str(i) for i in range(60)]})
    assert len(saved["notes"]) == 50
