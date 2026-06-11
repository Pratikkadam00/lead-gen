from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from app.core.config import LOGS_DIR


LOG_FILE = LOGS_DIR / "sales_agent.log"


def _configure_logger() -> logging.Logger:
    logger = logging.getLogger("sales_agent")
    if logger.handlers:
        return logger
    logger.setLevel(logging.INFO)
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    handler = logging.FileHandler(LOG_FILE, encoding="utf-8")
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%dT%H:%M:%SZ")
    )
    logger.addHandler(handler)
    return logger


logger = _configure_logger()


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def log_activity(
    conn: Any,
    event_type: str,
    message: str,
    source: Optional[str] = None,
    lead_id: Optional[int] = None,
    metadata: Optional[Dict[str, Any]] = None,
) -> None:
    metadata = metadata or {}
    logger.info(
        json.dumps(
            {
                "event_type": event_type,
                "message": message,
                "source": source,
                "lead_id": lead_id,
                "metadata": metadata,
            },
            ensure_ascii=False,
        )
    )
    if conn is None:
        return
    conn.execute(
        """
        INSERT INTO activity_logs(event_type, message, source, lead_id, metadata, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (event_type, message, source, lead_id, json.dumps(metadata), utc_now()),
    )
    conn.commit()

