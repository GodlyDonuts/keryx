"""Confirm whether Workday postings that no feed reported this run are still published."""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor
from typing import Any
from urllib.parse import urlsplit

from .boards import RateGate, board_from_url
from .net import RequestError, get_json

_LIVE = "live"
_GONE = "gone"
_UNKNOWN = "unknown"
_MIN_SAMPLE_WITHOUT_LIVE = 20


def workday_posting_api_url(url: str) -> str | None:
    """Translate a public Workday posting URL to the endpoint its own page loads."""

    board = board_from_url(url, "liveness")
    if board is None or board["ats"] != "workday":
        return None
    parts = [part for part in urlsplit(url).path.split("/") if part]
    lowered = [part.casefold() for part in parts]
    if "job" not in lowered:
        return None
    posting = parts[lowered.index("job") + 1 :]
    if posting and posting[-1].casefold() == "apply":
        posting.pop()
    if not posting:
        return None
    return (
        f"https://{board['host']}/wday/cxs/{board['slug']}/{board['site']}/job/{'/'.join(posting)}"
    )


def _is_removed(error: RequestError) -> bool:
    # Rate limiters and firewalls also answer 403, but with HTML. Only Workday's own JSON error
    # is evidence that the posting was taken down.
    if error.status not in {403, 404, 410}:
        return False
    try:
        payload = json.loads(error.body)
    except ValueError:
        return False
    if not isinstance(payload, dict) or not payload.get("errorCode"):
        return False
    return error.status != 403 or payload["errorCode"] == "S22"


def _probe(api_url: str, gate: RateGate) -> str:
    try:
        payload = gate.call(lambda: get_json(api_url))
    except RequestError as error:
        return _GONE if _is_removed(error) else _UNKNOWN
    except (OSError, ValueError):
        return _UNKNOWN
    if isinstance(payload, Mapping) and isinstance(payload.get("jobPostingInfo"), Mapping):
        return _LIVE
    return _UNKNOWN


def verify_workday_jobs(
    jobs: Iterable[Mapping[str, Any]],
    *,
    observed_ids: set[str],
    today: str,
    gate: RateGate,
    limit: int = 240,
    max_workers: int = 4,
) -> tuple[set[str], set[str]]:
    """Return ``(live, gone)`` job IDs for the least recently checked unobserved postings."""

    candidates: list[tuple[str, str, str, str]] = []
    for job in jobs:
        identifier = str(job.get("id") or "")
        if (
            job.get("status") != "open"
            or identifier in observed_ids
            or job.get("link_checked") == today
        ):
            continue
        api_url = workday_posting_api_url(str(job.get("url") or ""))
        if api_url:
            candidates.append(
                (
                    str(job.get("link_checked") or ""),
                    str(job.get("first_seen") or ""),
                    identifier,
                    api_url,
                )
            )
    selected = sorted(candidates)[: max(0, limit)]
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        outcomes = list(executor.map(lambda item: _probe(item[3], gate), selected))
    live = {item[2] for item, outcome in zip(selected, outcomes, strict=True) if outcome == _LIVE}
    gone = {item[2] for item, outcome in zip(selected, outcomes, strict=True) if outcome == _GONE}
    if not live and len(gone) >= _MIN_SAMPLE_WITHOUT_LIVE:
        # Every posting vanishing at once means the endpoint changed, not that hiring stopped.
        return set(), set()
    return live, gone
