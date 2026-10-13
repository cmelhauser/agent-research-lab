"""Baseline report reader: handles plain titles and tables with simple numbers."""


def read_report(text: str) -> dict:
    """Return the title, a verdict (not implemented) and the tables of a markdown report."""
    lines = text.splitlines()
    title = None
    tables = []
    for number, line in enumerate(lines):
        if line.startswith("# ") and title is None:
            title = line[2:]
        if line.startswith("|") and number + 1 < len(lines) and set(lines[number + 1]) <= set("|-"):
            columns = [c.strip() for c in line.strip("|").split("|")]
            rows = []
            for row in lines[number + 2 :]:
                if not row.startswith("|"):
                    break
                rows.append(
                    [float(c) if c.strip().isdigit() else c.strip() for c in row.strip("|").split("|")]
                )
            tables.append({"columns": columns, "rows": rows})
    return {"title": title, "verdict": None, "tables": tables}
