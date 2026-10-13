"""Reference solution for report-reader: proves the hidden suite can be passed. Builders can't read tests/."""

import re

SEPARATOR = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$")
NUMBER = re.compile(r"^[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?$")


def parse_cell(cell: str):
    """One table cell as None, bool, int, float or a cleaned string."""
    text = cell.strip().replace("**", "").replace("`", "").strip()
    if text.lower() in {"n/a", "nan", ""}:
        return None
    if text in {"True", "False"}:
        return text == "True"
    if text.lower() in {"inf", "+inf"}:
        return float("inf")
    if text.lower() == "-inf":
        return float("-inf")
    if NUMBER.match(text):
        return float(text) if re.search(r"[.eE]", text) else int(text)
    return text


def split_row(line: str) -> list[str]:
    """Cells of a pipe row, honouring escaped pipes."""
    body = line.strip()
    if body.startswith("|"):
        body = body[1:]
    if body.endswith("|") and not body.endswith("\\|"):
        body = body[:-1]
    return [c.replace("\\|", "|") for c in re.split(r"(?<!\\)\|", body)]


def read_report(text: str) -> dict:
    """Title, verdict sentence and tables of a lab research report."""
    lines = text.splitlines()
    title = next((m.group(1).strip() for ln in lines if (m := re.match(r"^# +(.+?)\s*$", ln))), None)
    tables, verdict, i = [], None, 0
    while i < len(lines):
        line = lines[i]
        is_table_start = (
            line.lstrip().startswith("|") and i + 1 < len(lines) and SEPARATOR.match(lines[i + 1])
        )
        if is_table_start:
            columns = [c.strip().replace("**", "").replace("`", "") for c in split_row(line)]
            rows, i = [], i + 2
            while i < len(lines) and lines[i].lstrip().startswith("|"):
                cells = [parse_cell(c) for c in split_row(lines[i])]
                rows.append((cells + [None] * len(columns))[: len(columns)])
                i += 1
            tables.append({"columns": columns, "rows": rows})
            continue
        stripped = line.strip()
        if verdict is None and "**" in stripped and not stripped.startswith(("#", "|", "- ", "* ")):
            verdict = stripped.replace("**", "")
        i += 1
    return {"title": title, "verdict": verdict, "tables": tables}
