"""Settings REST API.

GET  /api/settings — return all app settings as JSON
PATCH /api/settings — partial update (system_prompt, theme, last_used_model, embedding_model)
"""

from __future__ import annotations

import logging

from fastapi import APIRouter

from app.db.schema import get_db_connection

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/settings", tags=["settings"])


@router.get("")
async def get_settings():
    """Get all application settings."""
    conn = get_db_connection()
    try:
        rows = conn.execute(
            "SELECT key, value FROM app_settings"
        ).fetchall()

        settings = {row["key"]: row["value"] for row in rows}
        return settings
    finally:
        conn.close()


@router.patch("")
async def update_settings(body: dict):
    """Update one or more settings.

    Accepts partial updates for: system_prompt, theme, last_used_model, embedding_model.
    """
    allowed_keys = {"system_prompt", "theme", "last_used_model", "embedding_model"}
    conn = get_db_connection()
    try:
        for key, value in body.items():
            if key in allowed_keys:
                conn.execute(
                    "INSERT OR REPLACE INTO app_settings (key, value) VALUES (?, ?)",
                    (key, str(value)),
                )

        conn.commit()

        # Return updated settings
        rows = conn.execute(
            "SELECT key, value FROM app_settings"
        ).fetchall()

        return {row["key"]: row["value"] for row in rows}
    finally:
        conn.close()
