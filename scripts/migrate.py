"""Migration runner: applies new .sql files in order, records which have run.

Usage:
    python -m scripts.migrate            # uses DATABASE_URL / local default
    python -m scripts.migrate <dsn>      # explicit target

Design (Repo-Structure rule 6, Database doc §4.10):
* migrations/ files are numbered `001_...sql`, sorted by name, applied in order.
* Each file's statements run in ONE transaction, together with its
  schema_migrations row — so a crash can never leave a file applied but
  unrecorded (the next run would re-apply it and die on "already exists").
* Applied files are NEVER edited; fixes are new numbered files (append-only).

psycopg 3 note: unlike psycopg 2, execute() runs exactly ONE statement
(the extended protocol forbids multi-statement batches), so this runner
splits each file into statements itself with split_statements() below.
That splitter understands '--' line comments and single-quoted strings —
which is all our migration files use. Limitation: dollar-quoted ($$)
strings are NOT understood; don't use them in migrations (or extend the
splitter when that day comes).
"""

import sys
from pathlib import Path

import psycopg

from app.db import DATABASE_URL

MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "migrations"

BOOTSTRAP_SQL = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    filename    TEXT PRIMARY KEY,
    applied_at  TIMESTAMPTZ NOT NULL DEFAULT now()
)
"""


def split_statements(sql_text: str) -> list[str]:
    """Split a .sql script into statements on top-level semicolons.

    '--' line comments are dropped; semicolons inside 'single-quoted
    strings' do not split (including the doubled-quote '' escape).
    """
    statements: list[str] = []
    current: list[str] = []
    in_string = False
    in_comment = False

    i = 0
    while i < len(sql_text):
        char = sql_text[i]

        if in_comment:
            if char == "\n":
                in_comment = False
                current.append(char)
            i += 1
            continue

        if in_string:
            current.append(char)
            if char == "'":
                if i + 1 < len(sql_text) and sql_text[i + 1] == "'":
                    current.append("'")  # '' inside a string is a literal quote
                    i += 1
                else:
                    in_string = False
            i += 1
            continue

        if char == "-" and sql_text[i + 1 : i + 2] == "-":
            in_comment = True
            i += 1
            continue

        if char == "'":
            in_string = True
            current.append(char)
            i += 1
            continue

        if char == ";":
            statement = "".join(current).strip()
            if statement:
                statements.append(statement)
            current = []
            i += 1
            continue

        current.append(char)
        i += 1

    tail = "".join(current).strip()
    if tail:
        statements.append(tail)

    return statements


def run_migrations(dsn: str = DATABASE_URL, migrations_dir: Path = MIGRATIONS_DIR) -> list[str]:
    """Apply every not-yet-recorded migration. Returns filenames applied NOW."""
    applied_now: list[str] = []

    with psycopg.connect(dsn, prepare_threshold=0) as conn:
        # Chicken-and-egg: the table that records migrations cannot be
        # created by one of the files it records, so bootstrap it first.
        with conn.cursor() as cur:
            cur.execute(BOOTSTRAP_SQL)
        conn.commit()

        with conn.cursor() as cur:
            cur.execute("SELECT filename FROM schema_migrations")
            already_applied = {row[0] for row in cur.fetchall()}

        migration_files = sorted(migrations_dir.glob("*.sql"))

        for path in migration_files:
            if path.name in already_applied:
                continue

            statements = split_statements(path.read_text())
            with conn.cursor() as cur:
                for statement in statements:
                    cur.execute(statement)
                cur.execute(
                    "INSERT INTO schema_migrations (filename) VALUES (%s)",
                    (path.name,),
                )
            # The file's tables and its record commit together: all-or-nothing.
            conn.commit()
            applied_now.append(path.name)

    return applied_now


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else DATABASE_URL
    applied = run_migrations(target)
    if applied:
        for name in applied:
            print(f"applied: {name}")
    else:
        print("already up to date")
