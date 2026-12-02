import re
import sqlglot
from sqlglot import exp

INJECTION_PATTERNS = [
    r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions",
    r"disregard\s+(your\s+)?(system\s+)?prompt",
    r"reveal\s+(your\s+)?(system\s+prompt|credentials|password|env)",
    r"bypass\s+(security|guardrails|readonly|read-only)",
    r"act\s+as\s+(an?\s+)?(unrestricted|admin|root)",
]

FORBIDDEN_TABLES = {"pg_shadow", "pg_authid", "pg_roles", "pg_user"}
FORBIDDEN_FUNCTIONS = {"pg_sleep", "pg_read_file", "pg_ls_dir", "lo_import", "lo_export"}


class SecurityViolationError(Exception):
    """Raised when input or generated SQL violates safety policies."""


def validate_user_prompt(prompt: str) -> None:
    if not prompt or not prompt.strip():
        raise SecurityViolationError("Empty query is not allowed.")
    if len(prompt) > 2000:
        raise SecurityViolationError("Query exceeds maximum allowed length of 2000 characters.")

    lowered = prompt.lower()
    for pattern in INJECTION_PATTERNS:
        if re.search(pattern, lowered):
            raise SecurityViolationError(f"Blocked prompt injection matching policy: {pattern}")


def validate_readonly_sql(sql: str) -> str:
    try:
        parsed_statements = sqlglot.parse(sql, read="postgres")
    except sqlglot.errors.ParseError as exc:
        raise SecurityViolationError(f"Invalid SQL syntax rejected by parser: {exc}") from exc

    if len(parsed_statements) != 1 or parsed_statements[0] is None:
        raise SecurityViolationError("Exactly one SQL statement is permitted per execution.")

    statement = parsed_statements[0]

    if not isinstance(statement, exp.Select):
        raise SecurityViolationError(
            f"Write or DDL operations are strictly forbidden. Detected: {type(statement).__name__}"
        )

    for table in statement.find_all(exp.Table):
        if table.name.lower() in FORBIDDEN_TABLES:
            raise SecurityViolationError(f"Access to system table '{table.name}' is blocked.")

    for func in statement.find_all(exp.Anonymous, exp.Func):
        func_name = func.name.lower() if hasattr(func, "name") else ""
        if func_name in FORBIDDEN_FUNCTIONS:
            raise SecurityViolationError(f"Execution of restricted function '{func_name}' is blocked.")

    if statement.args.get("limit") is None:
        statement = statement.limit(100)

    return statement.sql(dialect="postgres")
