"""Move long-closed roles out of the live database so it cannot outgrow GitHub's file limit."""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from .files import write_text

RETAIN_CLOSED_DAYS = 14


def split_closed_jobs(
    payload: dict[str, Any], *, today: str, retain_days: int = RETAIN_CLOSED_DAYS
) -> tuple[dict[str, Any], dict[str, list[dict[str, Any]]]]:
    """Separate roles closed before the retention window, grouped by the month they closed."""

    cutoff = (date.fromisoformat(today) - timedelta(days=retain_days)).isoformat()
    retained: list[dict[str, Any]] = []
    archived: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for job in payload["jobs"]:
        closed_at = str(job.get("closed_at") or "")
        if job.get("status") == "closed" and closed_at and closed_at < cutoff:
            archived[closed_at[:7]].append(job)
        else:
            retained.append(job)
    return {**payload, "jobs": retained}, dict(archived)


def save_archive(directory: Path, archived: dict[str, list[dict[str, Any]]]) -> None:
    """Merge records into one JSON Lines file per month, one role per line."""

    for month, jobs in sorted(archived.items()):
        path = directory / f"{month}.jsonl"
        records: dict[str, dict[str, Any]] = {}
        if path.exists():
            for line in path.read_text(encoding="utf-8").splitlines():
                record = json.loads(line)
                records[str(record["id"])] = record
        records.update({str(job["id"]): job for job in jobs})
        lines = (
            json.dumps(records[key], sort_keys=True, separators=(",", ":"))
            for key in sorted(records)
        )
        write_text(path, "\n".join(lines) + "\n")
