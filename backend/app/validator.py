import sqlglot
from sqlglot import exp


class UnsafeSQLError(ValueError):
    pass


BLOCKED = (exp.Insert, exp.Update, exp.Delete, exp.Drop, exp.Create, exp.Alter, exp.Command)


def validate_sql(sql: str, max_rows: int = 100, dialect: str = "sqlite") -> str:
    try:
        statements = [s for s in sqlglot.parse(sql, read=dialect) if s is not None]
    except sqlglot.errors.ParseError as e:
        raise UnsafeSQLError(f"Could not parse SQL: {e}")

    if len(statements) != 1:
        raise UnsafeSQLError("Only one SQL statement is allowed.")

    tree = statements[0]
    if not isinstance(tree, (exp.Select, exp.Union)):
        raise UnsafeSQLError("Only SELECT queries are allowed.")
    if tree.find(*BLOCKED):
        raise UnsafeSQLError("Query contains a blocked operation.")

    if not tree.args.get("limit"):
        tree = tree.limit(max_rows)
    return tree.sql(dialect=dialect)
