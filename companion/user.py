"""Who Saber is talking to. Set on first launch (companion/first_run.py) and stored in data/python-settings.json.

This module never imports backend, so it can be read before anything else starts.
A name change takes effect the next time Saber starts."""
import json
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]


def _settings():
    try:
        saved = json.loads((_ROOT / 'data' / 'python-settings.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return saved if isinstance(saved, dict) else {}


_saved = _settings()
USER_NAME = str(_saved.get('user_name') or '').strip() or 'Master'
USER_AR = str(_saved.get('user_name_ar') or '').strip() or USER_NAME
DISCORD_NAME = str(_saved.get('discord_name') or '').strip() or USER_NAME


def personalise(text):
    """Fill the {user} placeholder in persona.txt."""
    return text.replace('{user}', USER_NAME)
