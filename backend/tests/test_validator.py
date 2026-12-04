# TODO (Week 2): write tests for dangerous queries, e.g.
# "DROP TABLE users", "SELECT 1; DELETE FROM users", etc.
import pytest
from app.validator import validate_sql, UnsafeSQLError


def test_allows_select():
    assert "SELECT" in validate_sql("SELECT * FROM Customer")


def test_adds_limit():
    assert "LIMIT 100" in validate_sql("SELECT * FROM Customer")


@pytest.mark.parametrize("sql", [
    "DROP TABLE Customer",
    "DELETE FROM Customer",
    "UPDATE Customer SET FirstName = 'x'",
    "SELECT 1; DROP TABLE Customer",
    "PRAGMA table_info(Customer)",
])
def test_blocks_dangerous(sql):
    with pytest.raises(UnsafeSQLError):
        validate_sql(sql)