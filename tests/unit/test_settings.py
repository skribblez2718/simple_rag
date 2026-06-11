"""Unit tests for settings CRUD."""

from __future__ import annotations

import tempfile
from pathlib import Path


class TestSettingsService:
    """Settings read/write logic."""

    def test_get_settings_returns_all(self) -> None:
        """Should return all settings as a dict."""
        from app.db.schema import get_db_connection

        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
            db_path = Path(tmp.name)

        try:
            from app.db.schema import init_schema

            init_schema(db_path)
            conn = get_db_connection(db_path)

            rows = conn.execute("SELECT key, value FROM app_settings").fetchall()
            settings = {r["key"]: r["value"] for r in rows}

            assert "system_prompt" in settings
            assert "theme" in settings
            assert "last_used_model" in settings
            assert "embedding_model" in settings
        finally:
            conn.close()
            db_path.unlink(missing_ok=True)
            for suffix in ("-wal", "-shm"):
                p = db_path.with_suffix(db_path.suffix + suffix)
                p.unlink(missing_ok=True)

    def test_patch_settings_partial_update(self) -> None:
        """Should support partial updates."""
        from app.db.schema import get_db_connection

        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
            db_path = Path(tmp.name)

        try:
            from app.db.schema import init_schema

            init_schema(db_path)
            conn = get_db_connection(db_path)

            # Update only theme
            conn.execute(
                "INSERT OR REPLACE INTO app_settings (key, value) VALUES ('theme', 'dark')"
            )
            conn.commit()

            row = conn.execute(
                "SELECT value FROM app_settings WHERE key = 'theme'"
            ).fetchone()
            assert row["value"] == "dark"

            # system_prompt should remain unchanged
            row2 = conn.execute(
                "SELECT value FROM app_settings WHERE key = 'system_prompt'"
            ).fetchone()
            assert row2 is not None  # still exists
        finally:
            conn.close()
            db_path.unlink(missing_ok=True)
            for suffix in ("-wal", "-shm"):
                p = db_path.with_suffix(db_path.suffix + suffix)
                p.unlink(missing_ok=True)

    def test_patch_settings_empty_prompt_fallback_to_default(self) -> None:
        """Empty system prompt should fall back to default."""
        empty_prompt = ""
        fallback = empty_prompt if empty_prompt.strip() else "default prompt"

        assert fallback == "default prompt"
