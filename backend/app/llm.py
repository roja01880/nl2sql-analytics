import os
import time
from google import genai

_client = None


def _get_client():
    global _client
    if _client is None:
        _client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
    return _client


def build_prompt(schema: str, question: str, dialect: str = "SQLite") -> str:
    return f"""You are an expert {dialect} analyst.
Given this database schema:

{schema}

Write ONE {dialect} SELECT query that answers the question below.
Rules:
- Return only the SQL. No explanation, no markdown.
- Use only tables and columns that exist in the schema.
- Use {dialect} syntax and functions.
- Never use INSERT, UPDATE, DELETE, DROP, or ALTER.
- If the question cannot be answered with a read-only SELECT query, reply with exactly: UNANSWERABLE
- Round monetary or decimal results to 2 places using ROUND(value, 2).

Question: {question}
SQL:"""


def build_fix_prompt(schema: str, question: str, bad_sql: str, error: str, dialect: str = "SQLite") -> str:
    return f"""You are an expert {dialect} analyst.
Database schema:

{schema}

Question: {question}

This SQL failed:
{bad_sql}

Error message: {error}

Write a corrected ONE {dialect} SELECT query that answers the question.
Return only the SQL. No explanation, no markdown."""


def clean_sql(text: str) -> str:
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.lower().startswith("sql"):
            text = text[3:]
    return text.strip().rstrip(";") + ";"


def _call_model(prompt: str) -> str:
    models = [os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")]
    fallback = os.getenv("GEMINI_FALLBACK_MODEL")
    if fallback:
        models.append(fallback)

    last_error = None
    for model in models:
        for attempt in range(3):
            try:
                response = _get_client().models.generate_content(
                    model=model, contents=prompt
                )
                return response.text
            except Exception as e:
                last_error = e
                # retry only on "overloaded" or "rate limit" errors
                if "503" in str(e) or "429" in str(e):
                    time.sleep(2 ** attempt)
                else:
                    raise
    if last_error:
        raise last_error
    raise RuntimeError("No Gemini model could be called")


def generate_sql(schema: str, question: str, dialect: str = "SQLite") -> str:
    return clean_sql(_call_model(build_prompt(schema, question, dialect)))


def fix_sql(schema: str, question: str, bad_sql: str, error: str, dialect: str = "SQLite") -> str:
    return clean_sql(_call_model(build_fix_prompt(schema, question, bad_sql, error, dialect)))
