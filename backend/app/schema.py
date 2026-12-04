from sqlalchemy import inspect

from app.db import engine


def get_schema() -> str:
    """Return all tables and columns as text, e.g. Album(AlbumId INTEGER, Title NVARCHAR(160))."""
    insp = inspect(engine)
    lines = []
    for table in insp.get_table_names():
        cols = ", ".join(f"{c['name']} {c['type']}" for c in insp.get_columns(table))
        lines.append(f"{table}({cols})")
    return "\n".join(lines)


if __name__ == "__main__":
    print(get_schema())
