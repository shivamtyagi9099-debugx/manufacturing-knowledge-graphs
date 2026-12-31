"""Read the .cypher files.

* Build scripts (00-04) are lists of statements separated by ';'.
* Query libraries (05, 06, retrieval) contain named statements:  // name: xyz

LOAD CSV statements are adapted for the Python loader: the clause
    LOAD CSV WITH HEADERS FROM 'file:///knowledge/defects.csv' AS row
is replaced with
    UNWIND $rows AS row
and the rows are read from kg/knowledge/defects.csv by Python. The rest of the
statement is unchanged, so Neo4j executes exactly the Cypher shown in the file.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .config import CYPHER_DIR

LOAD_CSV_RE = re.compile(
    r"LOAD\s+CSV\s+WITH\s+HEADERS\s+FROM\s+'file:///([^']+)'\s+AS\s+(\w+)", re.IGNORECASE)
NAME_RE = re.compile(r"^\s*//\s*name:\s*([A-Za-z0-9_]+)\s*$")

# Labels that may be substituted into __LABEL__ (labels cannot be parameters in Cypher).
ALLOWED_LABELS = {
    "Defect", "Cause", "ProcessParameter", "Procedure", "InspectionMethod", "Component", "Part",
    "Machine", "Die", "Bin", "Casting", "Inspection", "Image", "Document", "Chunk", "Source",
}


@dataclass(frozen=True)
class Statement:
    text: str            # statement as written in the file (without the final ';')
    name: str | None     # value of a '// name:' comment, if any
    file: str
    line: int            # line number where the statement starts

    @property
    def csv_path(self) -> str | None:
        m = LOAD_CSV_RE.search(self.text)
        return m.group(1) if m else None

    def for_python(self) -> str:
        """Statement with LOAD CSV replaced by UNWIND $rows (rows supplied by Python)."""
        return LOAD_CSV_RE.sub(lambda m: f"UNWIND $rows AS {m.group(2)}", self.text, count=1)

    @property
    def is_schema(self) -> bool:
        head = self.code_only().lstrip().upper()
        return head.startswith(("CREATE CONSTRAINT", "CREATE INDEX", "CREATE FULLTEXT", "CREATE VECTOR",
                                "DROP INDEX", "DROP CONSTRAINT", "CREATE RANGE", "CREATE TEXT"))

    def code_only(self) -> str:
        return "\n".join(l for l in self.text.splitlines() if not l.strip().startswith("//"))


def parse_statements(text: str, file: str = "<string>") -> list[Statement]:
    """Split a Cypher file into statements on ';' at the end of a line.

    Comment lines are kept with their statement (so `// name:` labels stay attached).
    Semicolons inside string literals are not supported - the project files avoid them.
    """
    statements: list[Statement] = []
    buf: list[str] = []
    start = 1
    for no, line in enumerate(text.splitlines(), start=1):
        if not buf:
            start = no
        buf.append(line)
        stripped = line.rstrip()
        if stripped.endswith(";") and not stripped.lstrip().startswith("//"):
            body = "\n".join(buf).rstrip()[:-1].rstrip()
            name = None
            for l in buf:
                m = NAME_RE.match(l)
                if m:
                    name = m.group(1)
                    break
            code = "\n".join(l for l in body.splitlines() if not l.strip().startswith("//")).strip()
            if code:
                statements.append(Statement(text=_strip_leading_comments(body), name=name, file=file, line=start))
            buf = []
    rest = "\n".join(l for l in buf if not l.strip().startswith("//")).strip()
    if rest:
        raise ValueError(f"{file}: statement starting at line {start} does not end with ';'")
    return statements


def _strip_leading_comments(body: str) -> str:
    lines = body.splitlines()
    while lines and (not lines[0].strip() or lines[0].strip().startswith("//")):
        lines.pop(0)
    return "\n".join(lines)


def load_file(name: str) -> list[Statement]:
    path = CYPHER_DIR / name
    return parse_statements(path.read_text(encoding="utf-8"), file=name)


@lru_cache(maxsize=None)
def library(name: str) -> dict[str, str]:
    """Named statements of a query library, e.g. library('retrieval.cypher')['defect_diagnostics']."""
    result: dict[str, str] = {}
    for st in load_file(name):
        if st.name:
            if st.name in result:
                raise ValueError(f"{name}: duplicate query name {st.name}")
            result[st.name] = st.text
    return result


def with_label(query: str, label: str) -> str:
    if label not in ALLOWED_LABELS:
        raise ValueError(f"label {label!r} is not allowed")
    return query.replace("__LABEL__", label)


def build_scripts() -> list[Path]:
    return sorted(p for p in CYPHER_DIR.glob("0[0-4]_*.cypher"))


def all_cypher_files() -> list[Path]:
    return sorted(CYPHER_DIR.rglob("*.cypher"))


def file_text(path: Path) -> str:
    return Path(path).read_text(encoding="utf-8")
