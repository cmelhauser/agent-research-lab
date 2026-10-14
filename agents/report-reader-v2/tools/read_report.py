"""Report reader: turns a lab markdown report into a title, a verdict and typed tables."""

import re

_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
_SEPARATOR_CELL = re.compile(r"^:?-+:?$")
_INT = re.compile(r"^[+-]?\d+$")
_FLOAT = re.compile(r"^[+-]?(\d+\.\d*|\.\d+|\d+)([eE][+-]?\d+)?$")
_NOT_PROSE = re.compile(r"^\s*(\||[-*+]\s|\d+[.)]\s)")
_INF = re.compile(r"^[+-]?inf(inity)?$", re.IGNORECASE)


def _split_row(line: str) -> list[str]:
    """Split a table row on unescaped pipes; an escaped pipe stays in the cell as a pipe."""
    text = line.strip()
    cells = []
    current = []
    index = 0
    while index < len(text):
        char = text[index]
        if char == "\\" and index + 1 < len(text) and text[index + 1] == "|":
            current.append("|")
            index += 2
            continue
        if char == "|":
            cells.append("".join(current))
            current = []
        else:
            current.append(char)
        index += 1
    cells.append("".join(current))
    if text.startswith("|"):
        cells = cells[1:]
    if text.endswith("|") and not text.endswith("\\|") and cells:
        cells = cells[:-1]
    return [cell.strip() for cell in cells]


def _clean(cell: str) -> str:
    return cell.replace("**", "").replace("`", "").strip()


def _convert(cell: str):
    text = _clean(cell)
    lowered = text.lower()
    if lowered in ("", "n/a", "nan"):
        return None
    if text in ("True", "False"):
        return text == "True"
    if _INT.match(text):
        return int(text)
    if _FLOAT.match(text):
        return float(text)
    if _INF.match(text):
        return float("-inf") if text.startswith("-") else float("inf")
    return text


def _is_separator(line: str, width: int) -> bool:
    if "-" not in line:
        return False
    cells = _split_row(line)
    return len(cells) == width and all(_SEPARATOR_CELL.match(c) for c in cells)


def _outside_fences(lines: list[str]) -> list[str | None]:
    """Return each line, or None for lines inside (or delimiting) a fenced code block."""
    result: list[str | None] = []
    fence = None
    for line in lines:
        match = _FENCE.match(line)
        if fence is None:
            if match:
                fence = match.group(1)
                result.append(None)
            else:
                result.append(line)
        else:
            result.append(None)
            closes = match and match.group(1)[0] == fence[0] and len(match.group(1)) >= len(fence)
            if closes and not line.strip().strip(fence[0]):
                fence = None
    return result


def read_report(text: str) -> dict:
    """Return the title, verdict and tables of a markdown report."""
    lines = _outside_fences(text.replace("\r\n", "\n").replace("\r", "\n").split("\n"))
    title = None
    verdict = None
    tables = []
    index = 0
    while index < len(lines):
        line = lines[index]
        index += 1
        if line is None:
            continue
        stripped = line.strip()
        if re.match(r"^ {0,3}#{1,6}(\s|$)", line):
            if title is None and re.match(r"^#(\s|$)", stripped):
                title = re.sub(r"(^|\s+)#+$", "", stripped[1:].strip()).strip()
            continue
        if "|" in line and index < len(lines) and lines[index] is not None:
            columns = _split_row(line)
            if columns and _is_separator(lines[index], len(columns)):
                rows = []
                index += 1
                while index < len(lines):
                    row = lines[index]
                    if row is None or not row.strip() or "|" not in row:
                        break
                    cells = [_convert(c) for c in _split_row(row)][: len(columns)]
                    cells += [None] * (len(columns) - len(cells))
                    rows.append(cells)
                    index += 1
                tables.append({"columns": [_clean(c) for c in columns], "rows": rows})
                continue
        if verdict is None and re.search(r"\*\*.+?\*\*", line) and not _NOT_PROSE.match(line):
            verdict = stripped.replace("**", "")
    return {"title": title, "verdict": verdict, "tables": tables}
