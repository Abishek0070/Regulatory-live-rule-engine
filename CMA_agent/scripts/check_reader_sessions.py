"""Print current tenant reader session count without credentials."""
from sqlalchemy import text
from app.db import engine

with engine().connect() as connection:
    print(connection.scalar(text("SELECT count(*) FROM pg_stat_activity WHERE usename=session_user")))
