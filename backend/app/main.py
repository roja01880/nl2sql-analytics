from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError

load_dotenv()

from app.db import DIALECT_LABEL, SQL_DIALECT
from app.schema import get_schema
from app.llm import generate_sql, fix_sql
from app.validator import validate_sql, UnsafeSQLError
from app.executor import run_query

MAX_RETRIES = 2

app = FastAPI(title="NL2SQL Analytics")

# Allow the frontend page to call this API. Restrict allow_origins when you deploy.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class Question(BaseModel):
    question: str


@app.get("/health")
def health():
    return {"status": "ok", "database": DIALECT_LABEL}


@app.get("/schema")
def schema():
    return {"schema": get_schema()}


@app.post("/ask")
def ask(q: Question):
    schema_text = get_schema()

    try:
        sql = generate_sql(schema_text, q.question, DIALECT_LABEL)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"LLM error: {e}")

    if sql.upper().startswith("UNANSWERABLE"):
        raise HTTPException(
            status_code=400,
            detail="I can only answer questions about this database, using read-only queries. Try rephrasing your question.",
        )

    retries = 0
    while True:
        try:
            sql = validate_sql(sql, dialect=SQL_DIALECT)
            columns, rows = run_query(sql)
            return {
                "question": q.question,
                "sql": sql,
                "columns": columns,
                "rows": rows,
                "retries": retries,
            }
        except UnsafeSQLError as e:
            # unsafe queries are rejected, never retried
            raise HTTPException(status_code=400, detail=f"Rejected: {e}")
        except SQLAlchemyError as e:
            error_text = str(getattr(e, "orig", e))
            if retries >= MAX_RETRIES:
                raise HTTPException(
                    status_code=400,
                    detail=f"SQL failed after {retries} retries: {error_text}",
                )
            retries += 1
            print(f"[retry {retries}] {error_text} | bad sql: {sql}")
            try:
                sql = fix_sql(schema_text, q.question, sql, error_text, DIALECT_LABEL)
            except Exception as llm_err:
                raise HTTPException(status_code=502, detail=f"LLM error: {llm_err}")
