"""Database connection utilities — re-export for convenience."""

from app.db.schema import DB_PATH, get_db_connection, init_schema

__all__ = ["DB_PATH", "get_db_connection", "init_schema"]
