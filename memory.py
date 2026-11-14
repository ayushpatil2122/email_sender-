"""Memory module: remembers which companies/emails already received a campaign.

Sent history is stored in sent_history.json next to this file, so the agent
never sends to the same company/email twice — even across app restarts.
"""

import json
import os
import threading
from datetime import datetime

MEMORY_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sent_history.json")

_lock = threading.Lock()


def _normalize(email: str) -> str:
    """Normalize an email address so lookups are case/space insensitive."""
    return (email or "").strip().lower()


def load_history() -> dict:
    """Load the full sent history. Returns {email: {company, sent_at, subject}}."""
    if not os.path.exists(MEMORY_FILE):
        return {}
    try:
        with open(MEMORY_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except (json.JSONDecodeError, OSError):
        # Corrupted file -> start fresh rather than crash
        return {}


def save_history(history: dict) -> None:
    with _lock:
        with open(MEMORY_FILE, "w", encoding="utf-8") as f:
            json.dump(history, f, indent=2, ensure_ascii=False)


def has_been_sent(email: str) -> bool:
    """True if we already sent an email to this address before."""
    return _normalize(email) in load_history()


def record_sent(email: str, company: str, subject: str = "") -> None:
    """Mark an email as sent (remember it forever)."""
    history = load_history()
    history[_normalize(email)] = {
        "company": company,
        "subject": subject,
        "sent_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    save_history(history)


def forget(email: str) -> None:
    """Remove one email from history (allows re-sending to it)."""
    history = load_history()
    history.pop(_normalize(email), None)
    save_history(history)


def clear_history() -> None:
    """Forget everyone (the agent will send to all companies again)."""
    if os.path.exists(MEMORY_FILE):
        os.remove(MEMORY_FILE)


def history_count() -> int:
    return len(load_history())
