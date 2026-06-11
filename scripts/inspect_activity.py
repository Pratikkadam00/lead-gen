from __future__ import annotations

import sqlite3
from pathlib import Path


def main() -> None:
    db_path = Path("data/sales_agent.db")
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        """
        SELECT id, event_type, message, source, lead_id, metadata, created_at
        FROM activity_logs
        ORDER BY id DESC
        LIMIT 80
        """
    ).fetchall()
    for row in rows:
        metadata = (row["metadata"] or "{}").replace("\n", " ")[:240]
        print(
            f"{row['id']} | {row['created_at']} | {row['event_type']} | "
            f"lead={row['lead_id']} | {row['message']} | {metadata}"
        )
    conn.close()


if __name__ == "__main__":
    main()
