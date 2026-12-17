"""Профиль пользователя — глобальные сведения (имя, заметки/предпочтения).

Хранится в `var/profile.json` (gitignored), переживает перезапуск и не привязан к кампании.
Пользователь может посмотреть, исправить и удалить записи через API и вкладку «Профиль» в UI.
"""

from __future__ import annotations

import json
from typing import Any

from .config import VAR

PROFILE_PATH = VAR / "profile.json"
DEFAULT_PROFILE: dict[str, Any] = {"name": "", "notes": []}


def load_profile() -> dict[str, Any]:
    try:
        data = json.loads(PROFILE_PATH.read_text(encoding="utf-8"))
        return {"name": str(data.get("name") or "").strip(),
                "notes": [str(n).strip() for n in data.get("notes", []) if str(n).strip()]}
    except (OSError, ValueError):
        return dict(DEFAULT_PROFILE)


def save_profile(profile: dict[str, Any]) -> dict[str, Any]:
    clean = {"name": str(profile.get("name") or "").strip()[:80],
             "notes": [str(n).strip() for n in profile.get("notes", []) if str(n).strip()][:50]}
    PROFILE_PATH.parent.mkdir(parents=True, exist_ok=True)
    PROFILE_PATH.write_text(json.dumps(clean, ensure_ascii=False, indent=2), encoding="utf-8")
    return clean
