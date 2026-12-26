from __future__ import annotations

import hashlib
import json
import os
import re
from collections import Counter
from collections.abc import Callable
from datetime import UTC, date, datetime
from functools import partial
from html import escape
from pathlib import Path
from typing import Any

from .artwork import picture, write_artwork
from .files import write_text
from .normalize import reported_job_url
from .presentation import (
    ALL_FIELDS,
    LEGEND,
    TABLE_HEADER,
    Field,
    cell,
    destination,
    job_field,
    job_row,
)
from .qualifications import ACADEMIC_EXTRACTOR_VERSION

_DATABASES = (
    ("internship", "summer-2027", Path("internships/summer-2027.md"), "Summer 2027 internships"),
    ("internship", "spring-2027", Path("internships/spring-2027.md"), "Spring 2027 internships"),
    ("internship", "winter-2027", Path("internships/winter-2027.md"), "Winter 2027 internships"),
    ("internship", "fall-2026", Path("internships/fall-2026.md"), "Fall 2026 internships"),
    (
        "internship",
        "unscheduled",
        Path("internships/unscheduled.md"),
        "Internships with no season listed",
    ),
    ("new-grad", "2027", Path("new-grad/2027.md"), "2027 new-grad roles"),
    ("new-grad", "2026", Path("new-grad/2026.md"), "2026 new-grad roles"),
    (
        "new-grad",
        "unscheduled",
        Path("new-grad/unscheduled.md"),
        "New-grad roles with no start year listed",
    ),
)
# GitHub refuses to display or silently truncates larger Markdown files.
_MAX_PAGE_BYTES = 200_000
_MAX_PAGE_ROWS = 500
_LATEST_PER_COMPANY = 2
_FEATURED_CYCLE = "summer-2027"
_LINK_STATUSES = frozenset(
    {"ats-verified", "cross-source", "platform-structured", "source-reported", "unverified"}
)
_ACADEMIC_STATUSES = frozenset(
    {
        "explicit-date",
        "explicit-window",
        "explicit-lower-bound",
        "explicit-upper-bound",
        "student-status",
        "not-found",
        "unavailable",
    }
)
_REQUIREMENT_LEVELS = frozenset({"required", "preferred", "stated"})
_CYCLE_LABELS = {
    "summer-2027": "Summer 2027",
    "fall-2026": "Fall 2026",
    "spring-2027": "Spring 2027",
    "winter-2027": "Winter 2027",
    "2027": "2027",
    "2026": "2026",
    "unscheduled": "Not listed",
}


def _paginate(rows: list[str]) -> list[list[str]]:
    pages: list[list[str]] = [[]]
    size = 0
    for row in rows:
        row_size = len(row.encode("utf-8")) + 1
        if pages[-1] and (size + row_size > _MAX_PAGE_BYTES or len(pages[-1]) >= _MAX_PAGE_ROWS):
            pages.append([])
            size = 0
        pages[-1].append(row)
        size += row_size
    return pages


def _page_navigation(stem: str, page: int, total: int) -> str:
    """Link sibling pages; page 1 lives beside the directory holding the others."""

    def link(target: int, label: str) -> str:
        if target == 1:
            return f"[{label}](../{stem}.md)"
        return f"[{label}]({f'{stem}/' if page == 1 else ''}page-{target}.md)"

    numbers = " ".join(
        f"**{number}**" if number == page else link(number, str(number))
        for number in range(1, total + 1)
    )
    items = [f"Page {page} of {total}"]
    if page > 1:
        items.append(link(page - 1, "← Newer"))
    items.append(numbers)
    if page < total:
        items.append(link(page + 1, "Older →"))
    return " · ".join(items)


def _write_database(
    root: Path,
    relative_path: Path,
    title: str,
    jobs: list[dict[str, Any]],
    *,
    today: date,
    header: Callable[[Path], list[str]] = lambda _: [],
) -> None:
    pages = _paginate([job_row(job, today=today) for job in jobs])
    directory = relative_path.with_suffix("")
    for number, rows in enumerate(pages, start=1):
        page = relative_path if number == 1 else directory / f"page-{number}.md"
        navigation = (
            _page_navigation(relative_path.stem, number, len(pages)) if len(pages) > 1 else ""
        )
        home = _relative_link(page, Path("README.md"))
        intro = [f"[← All listings]({home}) · **{len(jobs):,} open roles** · newest first", ""]
        write_text(
            root / page,
            _markdown(title, rows, intro=[*intro, *header(page)], navigation=navigation),
        )
    for stale in (root / directory).glob("page-*.md"):
        suffix = stale.stem.removeprefix("page-")
        if suffix.isdigit() and int(suffix) > len(pages):
            stale.unlink()


def _relative_link(page: Path, target: Path) -> str:
    return Path(os.path.relpath(target, page.parent)).as_posix()


def _field_path(database: Path, field: Field) -> Path:
    return database.with_suffix("") / f"{field.slug}.md"


def _field_menu(
    page: Path, database: Path, counts: dict[str, int], total: int, current: Field | None
) -> list[str]:
    """Link every non-empty field for this term, with the current one in bold."""

    items = ["**All**" if current is None else f"[All]({_relative_link(page, database)}) {total:,}"]
    for field in ALL_FIELDS:
        count = counts.get(field.slug, 0)
        if field == current:
            items.append(f"**{field.label}**")
        elif count:
            link = _relative_link(page, _field_path(database, field))
            items.append(f"[{field.label}]({link}) {count:,}")
    return [" &nbsp;·&nbsp; ".join(items), ""]


def _markdown(title: str, rows: list[str], *, intro: list[str], navigation: str = "") -> str:
    lines = [f"# {title}", "", *intro]
    if not rows:
        return "\n".join([*lines, "_No roles here right now. Check back soon._", ""])
    lines.extend([LEGEND, ""])
    if navigation:
        lines.extend([navigation, ""])
    lines.extend([*TABLE_HEADER, *rows, ""])
    if navigation:
        lines.extend([navigation, ""])
    return "\n".join(lines)


def _sort_jobs(jobs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    def key(job: dict[str, Any]) -> tuple[int, str, str]:
        posted = str(job.get("posted_at") or "").replace("-", "")
        posted_number = int(posted) if posted.isdigit() else 0
        return (
            -posted_number,
            str(job.get("company", "")).casefold(),
            str(job.get("title", "")).casefold(),
        )

    return sorted(
        jobs,
        key=key,
    )


def _browse_table(program: str, heading: str, counts: dict[tuple[str, str, str], int]) -> list[str]:
    databases = [(cycle, path) for kind, cycle, path, _ in _DATABASES if kind == program]

    def linked(count: int, path: Path) -> str:
        return f"[{count:,}]({path.as_posix()})" if count else "–"

    lines = [
        f"| {heading} | "
        + " | ".join(_CYCLE_LABELS[cycle].replace(" ", "&nbsp;") for cycle, _ in databases)
        + " |",
        "|---|" + "---:|" * len(databases),
    ]
    for field in ALL_FIELDS:
        cells = [
            linked(counts.get((program, cycle, field.slug), 0), _field_path(path, field))
            for cycle, path in databases
        ]
        lines.append(f"| {field.label} | {' | '.join(cells)} |")
    totals = [
        f"**{linked(sum(counts.get((program, cycle, f.slug), 0) for f in ALL_FIELDS), path)}**"
        for cycle, path in databases
    ]
    lines.append(f"| **Everything** | {' | '.join(totals)} |")
    return lines


def _plain_label(field: Field) -> str:
    return field.label.split(" ", 1)[1]


def _hero_block(internships: int, new_grad: int) -> str:
    alt = f"Keryx: {internships:,} open internships and {new_grad:,} new-grad roles"
    return picture("hero", alt, width="100%")


def _field_cards(cards: dict[str, tuple[str, int]]) -> str:
    """Link one card per field to the featured term."""

    database = next(path for _, cycle, path, _ in _DATABASES if cycle == _FEATURED_CYCLE)
    lines = ['<p align="center">']
    for slug, (label, count) in cards.items():
        target = database if slug == "all" else database.with_suffix("") / f"{slug}.md"
        image = picture(f"field-{slug}", f"{label}: {count:,} roles", width="200")
        lines.append(f'<a href="{target.as_posix()}">{image}</a>')
    lines.append("</p>")
    return "\n".join(lines)


def _count_table(counts: dict[tuple[str, str, str], int], updated_at: str | None = None) -> str:
    updated = [f"<sub>Updated {updated_at}</sub>", ""] if updated_at else []
    return "\n".join(
        [
            "### Internships and co-ops",
            "",
            *_browse_table("internship", "Field", counts),
            "",
            "### New-grad and entry-level",
            "",
            *_browse_table("new-grad", "Field", counts),
            "",
            *updated,
        ]
    )


def _button_link(job: dict[str, Any]) -> str | None:
    url = destination(job)
    if url is None:
        return None
    name, label = (
        ("view", "View on Jobright")
        if job.get("url_host") == "jobright.ai"
        else (
            "apply",
            "Apply",
        )
    )
    company = cell(job.get("company"))
    image = picture(name, f"{label}: {company}", width="76")
    return f'<a href="{escape(url)}">{image}</a>'


def _latest_table(jobs: list[dict[str, Any]], program: str, *, today: date, limit: int = 10) -> str:
    candidates = _sort_jobs([job for job in jobs if job.get("program") == program])
    direct = [job for job in candidates if job.get("url_host") != "jobright.ai"]
    fallbacks = [job for job in candidates if job.get("url_host") == "jobright.ai"]
    # One employer posting in bulk should not fill the whole front page.
    per_company: Counter[str] = Counter()
    latest: list[dict[str, Any]] = []
    for job in [*direct, *fallbacks]:
        company = str(job.get("company") or "").casefold()
        if per_company[company] >= _LATEST_PER_COMPANY:
            continue
        per_company[company] += 1
        latest.append(job)
        if len(latest) == limit:
            break
    if not latest:
        return "_No roles here right now. Check back soon._"
    rows = []
    for job in latest:
        cycle = str(job.get("cycle"))
        term = None if cycle == "unscheduled" else _CYCLE_LABELS.get(cycle)
        rows.append(job_row(job, today=today, term=term, link=_button_link(job)))
    # GitHub shrinks images to fit narrow columns, so pad the heading to the button's width.
    padding = "&nbsp;" * 6
    header = (TABLE_HEADER[0].replace(" Link ", f" {padding}Link{padding} "), TABLE_HEADER[1])
    return "\n".join([*header, *rows])


def _replace_generated_block(text: str, start: str, end: str, body: str) -> str:
    before, remainder = text.split(start, 1)
    _, after = remainder.split(end, 1)
    return f"{before}{start}\n{body}\n{end}{after}"


def _validate_publishable_jobs(jobs: list[dict[str, Any]]) -> None:
    for job in jobs:
        identifier = str(job.get("id", "unknown"))
        status = str(job.get("link_status", ""))
        if status not in _LINK_STATUSES:
            raise ValueError(f"{identifier} has an invalid link status")
        source_ids = {
            str(source.get("id", ""))
            for source in job.get("sources", [])
            if isinstance(source, dict)
        }
        eligibility = job.get("academic_eligibility")
        if eligibility is not None:
            if not isinstance(eligibility, dict):
                raise ValueError(f"{identifier} has invalid academic eligibility")
            academic_status = str(eligibility.get("status") or "")
            if eligibility.get("extractor_version") != ACADEMIC_EXTRACTOR_VERSION:
                raise ValueError(f"{identifier} has a stale academic eligibility extractor")
            if academic_status not in _ACADEMIC_STATUSES:
                raise ValueError(f"{identifier} has invalid academic eligibility status")
            checked_at = eligibility.get("checked_at")
            if academic_status == "unavailable":
                if checked_at is not None:
                    raise ValueError(f"{identifier} has an invalid unavailable check date")
            elif not isinstance(checked_at, str) or not re.fullmatch(
                r"20\d{2}-\d{2}-\d{2}", checked_at
            ):
                raise ValueError(f"{identifier} lacks a valid academic check date")
            summary = str(eligibility.get("summary") or "")
            evidence_fields = {
                key: str(eligibility.get(key) or "")
                for key in (
                    "evidence",
                    "graduation_evidence",
                    "currently_enrolled_evidence",
                    "return_to_school_evidence",
                )
            }
            if (
                not summary
                or len(summary) > 160
                or any(len(value) > 280 for value in evidence_fields.values())
            ):
                raise ValueError(f"{identifier} has oversized academic eligibility text")
            if (
                academic_status.startswith("explicit-")
                and eligibility.get("requirement_level") not in _REQUIREMENT_LEVELS
            ):
                raise ValueError(f"{identifier} has invalid graduation requirement level")
            if (
                academic_status.startswith("explicit-")
                and not evidence_fields["graduation_evidence"]
            ):
                raise ValueError(f"{identifier} lacks graduation evidence")
            if (
                eligibility.get("currently_enrolled")
                and eligibility.get("currently_enrolled_level") not in _REQUIREMENT_LEVELS
            ):
                raise ValueError(f"{identifier} has invalid enrollment requirement level")
            if (
                eligibility.get("currently_enrolled")
                and not evidence_fields["currently_enrolled_evidence"]
            ):
                raise ValueError(f"{identifier} lacks enrollment evidence")
            if (
                eligibility.get("return_to_school")
                and eligibility.get("return_to_school_level") not in _REQUIREMENT_LEVELS
            ):
                raise ValueError(f"{identifier} has invalid return-to-school requirement level")
            if (
                eligibility.get("return_to_school")
                and not evidence_fields["return_to_school_evidence"]
            ):
                raise ValueError(f"{identifier} lacks return-to-school evidence")
            academic_source = eligibility.get("source_id")
            if academic_status == "unavailable":
                if academic_source is not None:
                    raise ValueError(f"{identifier} has invalid unavailable eligibility provenance")
            elif not isinstance(academic_source, str) or academic_source not in source_ids:
                raise ValueError(f"{identifier} lacks academic eligibility provenance")
            for key in ("graduation_start", "graduation_end"):
                value = eligibility.get(key)
                if value is not None and not re.fullmatch(r"20\d{2}(?:-\d{2})?", str(value)):
                    raise ValueError(f"{identifier} has invalid {key}")
        raw_url = job.get("url")
        host = str(job.get("url_host") or "")
        fingerprint = str(job.get("url_fingerprint") or "")
        if raw_url is None:
            continue
        if not isinstance(raw_url, str):
            raise ValueError(f"{identifier} has a non-string application URL")
        decision = reported_job_url(raw_url)
        if not decision.url or decision.url != raw_url or decision.host != host:
            raise ValueError(f"{identifier} application URL is not a valid absolute web URL")
        if hashlib.sha256(raw_url.encode("utf-8")).hexdigest()[:24] != fingerprint:
            raise ValueError(f"{identifier} application URL fingerprint does not match")


def render_repository(
    root: Path,
    payload: dict[str, Any],
    boards: object,
    quarantine: object | None = None,
    *,
    today: date | None = None,
    updated_at: str | None = None,
) -> None:
    today = today or datetime.now(UTC).date()
    _validate_publishable_jobs(payload["jobs"])
    open_jobs = [job for job in payload["jobs"] if job.get("status") == "open"]
    counts: dict[tuple[str, str, str], int] = {}
    for program, cycle, relative_path, title in _DATABASES:
        jobs = _sort_jobs(
            [job for job in open_jobs if job["program"] == program and job["cycle"] == cycle]
        )
        by_field: dict[str, list[dict[str, Any]]] = {field.slug: [] for field in ALL_FIELDS}
        for job in jobs:
            by_field[job_field(job.get("title")).slug].append(job)
        field_counts = {slug: len(items) for slug, items in by_field.items()}
        counts.update({(program, cycle, slug): count for slug, count in field_counts.items()})
        menu = partial(_field_menu, database=relative_path, counts=field_counts, total=len(jobs))
        _write_database(
            root, relative_path, title, jobs, today=today, header=partial(menu, current=None)
        )
        for field in ALL_FIELDS:
            _write_database(
                root,
                _field_path(relative_path, field),
                f"{title}: {field.label}",
                by_field[field.slug],
                today=today,
                header=partial(menu, current=field),
            )

    closed = _sort_jobs([job for job in payload["jobs"] if job.get("status") == "closed"])
    closed_rows = _paginate([job_row(job, today=today) for job in closed])[0]
    closed_intro = [f"[← All listings](../README.md) · **{len(closed):,} closed roles**", ""]
    if len(closed_rows) < len(closed):
        closed_intro.extend(
            [
                f"Showing the {len(closed_rows)} most recently posted. The rest are in "
                "[data/jobs.json](../data/jobs.json) and the monthly files in [closed](closed).",
                "",
            ]
        )
    write_text(
        root / "archive/closed.md",
        _markdown("Recently closed roles", closed_rows, intro=closed_intro),
    )
    write_text(root / "data/jobs.json", json.dumps(payload, indent=2, sort_keys=True) + "\n")
    write_text(
        root / "data/boards.json",
        json.dumps({"schema_version": 1, "boards": boards}, indent=2, sort_keys=True) + "\n",
    )
    write_text(
        root / "data/quarantine.json",
        json.dumps(
            quarantine or {"schema_version": 1, "quarantined": []},
            indent=2,
            sort_keys=True,
        )
        + "\n",
    )

    totals = {
        program: sum(count for (kind, _, _), count in counts.items() if kind == program)
        for program in ("internship", "new-grad")
    }
    cards = {
        field.slug: (
            _plain_label(field),
            counts.get(("internship", _FEATURED_CYCLE, field.slug), 0),
        )
        for field in ALL_FIELDS
    }
    cards["all"] = ("Everything", sum(count for _, count in cards.values()))
    write_artwork(
        root / "assets",
        internships=totals["internship"],
        new_grad=totals["new-grad"],
        cards=cards,
    )

    readme_path = root / "README.md"
    readme = readme_path.read_text(encoding="utf-8")
    for name, body in (
        ("HERO", _hero_block(totals["internship"], totals["new-grad"])),
        ("FIELDS", _field_cards(cards)),
    ):
        readme = _replace_generated_block(
            readme, f"<!-- {name}:START -->", f"<!-- {name}:END -->", body
        )
    readme = _replace_generated_block(
        readme,
        "<!-- COUNTS:START -->",
        "<!-- COUNTS:END -->",
        _count_table(counts, updated_at),
    )
    readme = _replace_generated_block(
        readme,
        "<!-- LATEST-INTERNSHIPS:START -->",
        "<!-- LATEST-INTERNSHIPS:END -->",
        _latest_table(open_jobs, "internship", today=today),
    )
    readme = _replace_generated_block(
        readme,
        "<!-- LATEST-NEW-GRAD:START -->",
        "<!-- LATEST-NEW-GRAD:END -->",
        _latest_table(open_jobs, "new-grad", today=today),
    )
    write_text(readme_path, readme)
