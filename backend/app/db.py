"""Database connection.

Set DATABASE_URL in .env to point the app at any SQL database. Examples:
  sqlite:///data/chinook.db
  postgresql://user:password@host:5432/dbname
  mysql+pymysql://user:password@host:3306/dbname     (also run: pip install pymysql)
"""
import os
import sqlite3

from dotenv import load_dotenv
from sqlalchemy import create_engine, event
from sqlalchemy.engine import make_url

load_dotenv()

_default = f"sqlite:///{os.getenv('DB_PATH', 'data/chinook.db')}"
DATABASE_URL = os.getenv("DATABASE_URL", _default)
if DATABASE_URL.startswith("postgres://"):  # some hosts hand out this older form
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)

_url = make_url(DATABASE_URL)
BACKEND = _url.get_backend_name()

# Name sqlglot uses to parse/validate SQL for this database (None = generic)
SQL_DIALECT = {
    "sqlite": "sqlite",
    "postgresql": "postgres",
    "mysql": "mysql",
    "mariadb": "mysql",
    "mssql": "tsql",
}.get(BACKEND)

# Name shown to the LLM so it writes the right SQL flavour
DIALECT_LABEL = {
    "sqlite": "SQLite",
    "postgresql": "PostgreSQL",
    "mysql": "MySQL",
    "mariadb": "MariaDB",
    "mssql": "SQL Server",
}.get(BACKEND, BACKEND)

if BACKEND == "sqlite":
    _path = _url.database
    # mode=ro opens the file read-only, so even a bad query cannot change data
    engine = create_engine(
        "sqlite://",
        creator=lambda: sqlite3.connect(f"file:{_path}?mode=ro", uri=True),
    )
else:
    engine = create_engine(DATABASE_URL, pool_pre_ping=True)

    @event.listens_for(engine, "connect")
    def _make_read_only(dbapi_conn, _record):
        cur = dbapi_conn.cursor()
        try:
            if BACKEND == "postgresql":
                cur.execute("SET default_transaction_read_only = on")
                cur.execute("SET statement_timeout = 10000")  # 10 seconds
            elif BACKEND in ("mysql", "mariadb"):
                cur.execute("SET SESSION TRANSACTION READ ONLY")
        finally:
            cur.close()
        dbapi_conn.commit()
