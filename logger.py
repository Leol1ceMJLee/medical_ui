import os
import json
from datetime import datetime
from logging.handlers import RotatingFileHandler
import logging

LOG_DIR = os.path.join(os.path.dirname(__file__), "logs")
os.makedirs(LOG_DIR, exist_ok=True)
LOG_PATH = os.path.join(LOG_DIR, "patients.log")

handler = RotatingFileHandler(LOG_PATH, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8")
formatter = logging.Formatter("%(message)s")
handler.setFormatter(formatter)

logger = logging.getLogger("patient_logger")
logger.setLevel(logging.INFO)
if not logger.handlers:
    logger.addHandler(handler)


def _make_entry(action: str, uid: str | None, payload: dict | None = None) -> dict:
    return {
        "timestamp": datetime.utcnow().isoformat() + "Z",
        "action": action,
        "uid": uid,
        "payload": payload or {},
    }


def save_log(action: str, uid: str | None = None, payload: dict | None = None):
    """Append a JSON log entry to local rotating log file."""
    entry = _make_entry(action, uid, payload)
    logger.info(json.dumps(entry, ensure_ascii=False))


def tail_logs(n: int = 200) -> list[str]:
    """Return last n log lines (best-effort)."""
    try:
        with open(LOG_PATH, "r", encoding="utf-8") as f:
            lines = f.readlines()
        return [l.strip() for l in lines[-n:]]
    except FileNotFoundError:
        return []
