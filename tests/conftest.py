import pytest

from dc import content


@pytest.fixture(autouse=True)
def _isolate_custom_heroes(tmp_path, monkeypatch):
    """Кастомные герои (var/characters) — состояние пользователя и не должны
    ломать тесты на встроенный контент: изолируем каталог и чистим кэш."""
    monkeypatch.setattr(content, "CUSTOM_HEROES_DIR", tmp_path / "custom_heroes")
    content.reload()
    yield
    content.reload()
