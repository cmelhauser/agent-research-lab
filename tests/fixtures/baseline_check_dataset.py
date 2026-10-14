"""Baseline dataset checker: only notices missing columns and an availability that precedes its event."""


def check_dataset(csv_text: str) -> list[str]:
    """Return issue codes found in a CSV dataset."""
    lines = csv_text.strip().splitlines()
    header = lines[0].split(",") if lines else []
    issues = []
    for column in ("event_time", "available_at"):
        if column not in header:
            issues.append(f"missing_column:{column}")
    if not issues:
        e, a = header.index("event_time"), header.index("available_at")
        for line in lines[1:]:
            cells = line.split(",")
            if cells[a] < cells[e]:
                issues.append("available_before_event")
                break
    return sorted(issues)
