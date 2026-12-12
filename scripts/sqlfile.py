"""Shared helpers for reading .sql files with '-- name:' titled statements."""

from pathlib import Path


def load_queries(path: str | Path) -> list[tuple[str, str]]:
    """Read titled statements from a .sql file.

    Comment-only lines are skipped and statements are terminated by a
    line ending in ';', so semicolons inside comments cannot split one.
    """
    queries = []
    title = None
    buffer: list[str] = []

    def flush() -> None:
        nonlocal title, buffer
        sql = "\n".join(buffer).strip()
        if sql:
            queries.append((title or "Query", sql))
        title, buffer = None, []

    for line in Path(path).read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped.startswith("-- name:"):
            flush()
            title = stripped.split(":", 1)[1].strip()
        elif stripped.startswith("--"):
            continue
        else:
            buffer.append(line)
            if stripped.endswith(";"):
                buffer[-1] = line.rstrip().rstrip(";")
                flush()

    flush()
    return queries
