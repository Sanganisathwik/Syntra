"""
Persistent Conversation Store for SYNTRA AI Analyst.
Stores structured multi-turn Q&A history and feedback inside each session's cache directory
so refreshing the page or resuming a session preserves investigation context.
"""

import json
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from core.query_engine import SESSION_CACHE_ROOT


class ConversationStore:
    """Persists conversation turns and user feedback keyed by session_id."""

    @classmethod
    def _turns_path(cls, session_id: str, root: Path = SESSION_CACHE_ROOT) -> Path:
        safe_id = re.sub(r"[^a-zA-Z0-9_-]", "_", session_id)
        session_dir = root / safe_id
        session_dir.mkdir(parents=True, exist_ok=True)
        return session_dir / "turns.json"

    @classmethod
    def load_turns(cls, session_id: str, root: Path = SESSION_CACHE_ROOT) -> List[Dict[str, Any]]:
        path = cls._turns_path(session_id, root=root)
        if not path.is_file():
            return []
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except Exception:
            return []

    @classmethod
    def append_turn(
        cls,
        session_id: str,
        turn: Dict[str, Any],
        root: Path = SESSION_CACHE_ROOT,
        max_turns: int = 50,
    ) -> Dict[str, Any]:
        turns = cls.load_turns(session_id, root=root)
        stored = dict(turn)
        stored.setdefault("timestamp", round(time.time(), 3))
        turns.append(stored)
        if len(turns) > max_turns:
            turns = turns[-max_turns:]
        path = cls._turns_path(session_id, root=root)
        path.write_text(json.dumps(turns, default=str), encoding="utf-8")
        return stored

    @classmethod
    def record_feedback(
        cls,
        session_id: str,
        turn_id: str,
        rating: str,
        note: Optional[str] = None,
        root: Path = SESSION_CACHE_ROOT,
    ) -> bool:
        if rating not in ("up", "down"):
            raise ValueError("rating must be 'up' or 'down'")
        turns = cls.load_turns(session_id, root=root)
        updated = False
        for t in turns:
            if t.get("turn_id") == turn_id:
                t["feedback"] = {"rating": rating, "note": note, "updated_at": round(time.time(), 3)}
                updated = True
                break
        if updated:
            path = cls._turns_path(session_id, root=root)
            path.write_text(json.dumps(turns, default=str), encoding="utf-8")
        return updated
