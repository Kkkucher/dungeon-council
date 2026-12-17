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
        return {"name": "", "notes": []}  # новый список: копия DEFAULT_PROFILE делила бы его между вызовами


def save_profile(profile: dict[str, Any]) -> dict[str, Any]:
    clean = {"name": str(profile.get("name") or "").strip()[:80],
             "notes": [str(n).strip() for n in profile.get("notes", []) if str(n).strip()][:50]}
    PROFILE_PATH.parent.mkdir(parents=True, exist_ok=True)
    PROFILE_PATH.write_text(json.dumps(clean, ensure_ascii=False, indent=2), encoding="utf-8")
    return clean


# ---------- профиль в контексте агентов ----------
def context_lines() -> list[str]:
    """Сведения о пользователе для <memory> мастера; недоверенные данные — через санитайзер."""
    from .security import sanitize_untrusted

    p = load_profile()
    out = []
    if p["name"]:
        out.append(f"Профиль игрока: зовут {sanitize_untrusted(p['name'], 80)}")
    for n in p["notes"][:12]:
        out.append(f"Профиль игрока: {sanitize_untrusted(n, 200)}")
    return out


# ---------- запись в долговременную память — только после согласия ----------
# Предложение живёт в памяти процесса до ответа пользователя; в profile.json пишет только confirm_proposal.
_PENDING: dict[str, dict[str, Any]] = {}
PENDING_TTL_S = 15 * 60


def propose_note(text: str) -> dict[str, Any]:
    import time
    import uuid

    from .security import REDACTED, sanitize_untrusted

    note = sanitize_untrusted(" ".join(str(text).split()), 200).strip(" .,:;—-")
    if not note or note == REDACTED:
        return {"ok": False, "message": "Нечего запоминать или текст похож на инструкцию — запись отклонена."}
    now = time.time()
    for k in [k for k, v in _PENDING.items() if now - v["ts"] > PENDING_TTL_S]:
        _PENDING.pop(k, None)
    pid = uuid.uuid4().hex[:12]
    _PENDING[pid] = {"note": note, "ts": now}
    return {"ok": True, "id": pid, "note": note, "requires_confirm": True}


def confirm_proposal(pid: str) -> dict[str, Any]:
    p = _PENDING.pop(pid, None)
    if p is None:
        return {"ok": False, "message": "Предложение не найдено или уже обработано."}
    prof = load_profile()
    if p["note"] not in prof["notes"]:
        prof["notes"].append(p["note"])
    return {"ok": True, "profile": save_profile(prof)}


def discard_proposal(pid: str) -> dict[str, Any]:
    return {"ok": _PENDING.pop(pid, None) is not None}
