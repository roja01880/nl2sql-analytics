from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import text

from app.db import engine


def _clean(v):
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    return v


def run_query(sql: str, limit: int = 100):
    """Run one validated SELECT and return (columns, rows). The connection is read-only."""
    with engine.connect() as conn:
        result = conn.execute(text(sql))
        columns = list(result.keys())
        rows = [tuple(_clean(v) for v in r) for r in result.fetchmany(limit)]
    return columns, rows
