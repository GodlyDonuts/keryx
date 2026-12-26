"""Turn job records into short, scannable Markdown."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from typing import Any
from urllib.parse import quote


@dataclass(frozen=True)
class Field:
    slug: str
    label: str
    pattern: re.Pattern[str]


def _field(slug: str, label: str, pattern: str) -> Field:
    return Field(slug, label, re.compile(rf"\b(?:{pattern})\b", re.IGNORECASE))


# Order matters: a role belongs to the first field whose pattern matches its title.
FIELDS = (
    _field("quant", "📈 Quant & trading", r"quant(?:itative)? (?:trad|research|dev|analy|strat|fin|"
           r"risk|soft|eng|invest|model|port)\w*|quants?|trad(?:er|ing)"),
    _field("product", "🧭 Product & program", r"(?:technical )?(?:product|program|project) "
           r"(?:manage(?:r|ment)|owner)|APM|TPM"),
    _field("hardware", "🔌 Hardware & embedded", r"hardware|embedded|firmware|fpga|asics?|silicon|"
           r"semiconductors?|electrical|electronics?|rf|photonics?|circuits?|vlsi|soc|analog|"
           r"mixed[- ]signal|robot(?:ics?|s)|mechatronics?|avionics|"
           r"(?:design|physical) verification"),
    _field("software", "💻 Software & IT", r"software|sde|swe|sdet|developers?|programmers?|"
           r"front[- ]?end|back[- ]?end|full[- ]?stack|web|mobile|ios|android|devops|devsecops|sre|"
           r"site reliability|cloud|cyber\w*|(?:information|network|application|product) security|"
           r"security (?:engineer|analyst)\w*|information (?:technology|systems?)|IT|"
           r"computer science|computer engineer\w*|network engineer\w*|platform engineer\w*|"
           r"technology"),
    _field("data-ai", "🤖 Data & AI", r"data|machine learning|deep learning|ml|ai|llms?|nlp|"
           r"artificial intelligence|computer vision|analytics?|business intelligence|"
           r"applied scien\w+|statistic\w*"),
    _field("engineering", "⚙️ Other engineering", r"engineer(?:s|ing)?|mechanical|civil|structural|"
           r"manufacturing|aerospace|chemical|industrial|geotechnical|CAD"),
)  # fmt: skip
OTHER_FIELD = Field("other", "🔬 Research & business", re.compile(r"(?!)"))
# Shown in the order students most often look for them.
_DISPLAY_ORDER = ("software", "data-ai", "hardware", "engineering", "quant", "product", "other")
ALL_FIELDS = tuple(
    sorted((*FIELDS, OTHER_FIELD), key=lambda field: _DISPLAY_ORDER.index(field.slug))
)

LEGEND = (
    "<sub>🎓 student or graduation condition · 🇺🇸 US citizens only · 🛂 visa sponsorship note · "
    "No note means Keryx found nothing, so always check the posting.</sub>"
)
TABLE_HEADER = ("| Company | Role | Location | Posted | Link |", "|---|---|---|---:|---|")

_SPONSORSHIP = {
    "citizens-only": "🇺🇸 US citizens only",
    "u.s. citizenship is required": "🇺🇸 US citizens only",
    "no-sponsorship": "🛂 No visa sponsorship",
    "does not offer sponsorship": "🛂 No visa sponsorship",
    "offers": "🛂 Offers visa sponsorship",
    "offers sponsorship": "🛂 Offers visa sponsorship",
}
_LEVELS = frozenset({"required", "preferred", "stated"})
_COUNTRY_SUFFIX = re.compile(
    r",\s*(?:United States(?: of America)?|USA?|U\.S\.A?\.?)(?=\s*(?:$|[;,]))", re.IGNORECASE
)
_CITY_STATE = re.compile(r"[^,;]+,\s*[A-Z]{2}(?=\s*(?:$|[;,]))")
_MAX_LOCATION = 48
_MAX_TITLE = 110


def job_field(title: object) -> Field:
    text = str(title or "")
    return next((field for field in FIELDS if field.pattern.search(text)), OTHER_FIELD)


def cell(value: object) -> str:
    text = " ".join(str(value or "—").replace("|", "/").split())
    return (
        text.replace("\\", "\\\\")
        .replace("[", "\\[")
        .replace("]", "\\]")
        .replace("*", "\\*")
        .replace("_", "\\_")
        .replace("`", "\\`")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace("://", "&#58;//")
    )


def _shorten(text: str, limit: int) -> str:
    return text if len(text) <= limit else f"{text[: limit - 1].rstrip(' ,;-–')}…"


def short_title(value: object) -> str:
    title = re.split(r"\s+Job Details\s*(?:[/|]|$)", " ".join(str(value or "").split()))[0]
    return _shorten(title, _MAX_TITLE)


def short_location(value: object) -> str:
    """Show at most two places; some postings list hundreds."""

    text = " ".join(str(value or "").split()).split(" ~ ")[0]
    text = re.sub(r",(?=\S)", ", ", text)
    text = _COUNTRY_SUFFIX.sub("", text).strip(" ,;")
    pairs = [match.strip(" ,;") for match in _CITY_STATE.findall(text)]
    if ";" in text:
        places = [part.strip() for part in text.split(";") if part.strip()]
    elif len(pairs) > 1:
        places = pairs
    elif text.count(",") > 2:
        places = [part.strip() for part in text.split(",") if part.strip()]
    else:
        places = [text] if text else []
    places = list(dict.fromkeys(places))
    shown = "; ".join(_shorten(place, _MAX_LOCATION) for place in places[:2])
    return f"{shown} +{len(places) - 2} more" if len(places) > 2 else shown


def short_date(value: object, *, today: date) -> str:
    try:
        posted = date.fromisoformat(str(value))
    except ValueError:
        return "—"
    # Non-breaking spaces keep the narrow column on one line.
    if posted.year == today.year:
        return f"{posted:%b}&nbsp;{posted.day}"
    return f"{posted:%b}&nbsp;{posted.year}"


def eligibility_notes(job: dict[str, Any]) -> list[str]:
    """Describe only known conditions, keeping required, preferred, and stated distinct."""

    notes: list[str] = []
    eligibility = job.get("academic_eligibility")
    if isinstance(eligibility, dict):

        def level(key: str) -> str:
            value = eligibility.get(key)
            return f" ({value})" if value in _LEVELS else ""

        status = str(eligibility.get("status") or "")
        start, end = (str(eligibility.get(f"graduation_{key}") or "") for key in ("start", "end"))
        contradictory = bool(start and end and start[:4] > end[:4])
        if status.startswith("explicit-") and not contradictory:
            summary = str(eligibility.get("summary") or "")
            if "graduation" not in summary:
                summary = f"Graduating {summary}"
            notes.append(f"🎓 {cell(summary)}{level('requirement_level')}")
        if eligibility.get("currently_enrolled"):
            notes.append(f"🎓 Current students{level('currently_enrolled_level')}")
        if eligibility.get("return_to_school"):
            notes.append(f"🎓 Returning to school{level('return_to_school_level')}")
    sponsorship = _SPONSORSHIP.get(str(job.get("sponsorship") or "").casefold())
    if sponsorship:
        notes.append(sponsorship)
    return notes


def destination(job: dict[str, Any]) -> str | None:
    url = job.get("url")
    return quote(url, safe=":/?#@!$&'*+,;=%~._-") if isinstance(url, str) and url else None


def apply_link(job: dict[str, Any]) -> str:
    url = destination(job)
    if url is None:
        return f"link unavailable<br><sub>{cell(job.get('url_host') or 'external site')}</sub>"
    if job.get("url_host") == "jobright.ai":
        return f"[View on Jobright]({url})"
    return f"**[Apply]({url})**"


def job_row(
    job: dict[str, Any], *, today: date, term: str | None = None, link: str | None = None
) -> str:
    notes = eligibility_notes(job)
    if term:
        notes.insert(0, term)
    role = cell(short_title(job.get("title")))
    if notes:
        role += f"<br><sub>{' · '.join(notes)}</sub>"
    columns = (
        f"**{cell(job.get('company'))}**",
        role,
        cell(short_location(job.get("location"))),
        short_date(job.get("posted_at"), today=today),
        link or apply_link(job),
    )
    return f"| {' | '.join(columns)} |"
