from __future__ import annotations

import hashlib
import html
import ipaddress
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit

from .models import Observation, Program

_US_STATE_CODES = (
    "AL|AK|AZ|AR|CA|CO|CT|DE|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|MO|"
    "MT|NE|NV|NH|NJ|NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY|DC"
)
_US_STATE_NAMES = (
    "Alabama|Alaska|Arizona|Arkansas|California|Colorado|Connecticut|Delaware|Florida|"
    "Georgia|Hawaii|Idaho|Illinois|Indiana|Iowa|Kansas|Kentucky|Louisiana|Maine|Maryland|"
    "Massachusetts|Michigan|Minnesota|Mississippi|Missouri|Montana|Nebraska|Nevada|"
    "New Hampshire|New Jersey|New Mexico|New York|North Carolina|North Dakota|Ohio|Oklahoma|"
    "Oregon|Pennsylvania|Rhode Island|South Carolina|South Dakota|Tennessee|Texas|Utah|"
    "Vermont|Virginia|Washington|West Virginia|Wisconsin|Wyoming|District of Columbia"
)
_EXPLICIT_US_MARKER = re.compile(
    rf"(?:\bUnited States\b|\bUSA\b|\bU\.S\.\b|\bUS remote\b|remote[^|;]*\bUS\b|"
    rf"\b(?:{_US_STATE_NAMES})\b)",
    re.IGNORECASE,
)
_US_STATE_CODE = re.compile(rf"(?:,\s*|\b)(?:{_US_STATE_CODES})\b")
_FOREIGN_MARKER = re.compile(
    r"\b(?:Canada|Canadian|Toronto|Vancouver|Montreal|Calgary|Ottawa|Edmonton|Kitchener|"
    r"United Kingdom|UK|London|India|Germany|France|Ireland|Poland|Singapore|Australia|"
    r"Netherlands|Spain|Sweden|Mexico|Brazil|China|Japan|Taiwan|Israel)\b",
    re.IGNORECASE,
)
_CANADIAN_PROVINCE = re.compile(r"(?:,\s*|\b)(?:AB|BC|MB|NB|NL|NS|NT|NU|ON|PE|QC|SK|YT)\b")
_FOREIGN_URL = re.compile(
    r"(?:[-_/](?:canada|india|united-kingdom|uk|germany|france|singapore|australia)(?:[-_/]|$)|"
    r"(?:CAD|CAN)[-_]Remote)",
    re.IGNORECASE,
)
_TECH = re.compile(
    r"\b(?:software|developer|engineer|engineering|data|machine learning|ML|AI|artificial "
    r"intelligence|quant|quantitative|trading|technology|IT|cyber|security|product|hardware|"
    r"firmware|electrical|computer|robotics|systems|cloud|research|analyst|analytics|frontend|"
    r"backend|full[ -]?stack|devops|infrastructure)\b",
    re.IGNORECASE,
)
_ST_CLOUD = re.compile(r"\b(?:st|saint)\.?\s+cloud\b", re.IGNORECASE)
_INTERN = re.compile(r"\b(?:intern(?:ship)?|co[ -]?op)\b", re.IGNORECASE)
_NEW_GRAD = re.compile(
    r"\b(?:new grad(?:uate)?|university grad(?:uate)?|college grad(?:uate)?|early career|"
    r"entry[ -]?level|graduate program)\b",
    re.IGNORECASE,
)
_IDENTITY_QUERY = frozenset({"gh_jid", "job", "job_id", "jobid", "posting_id", "position"})
_HOST_LABEL = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
_QUERY_VALUE = re.compile(r"^[A-Za-z0-9._~-]{1,160}$")
_PERCENT_ESCAPE = re.compile(r"%[0-9A-Fa-f]{2}")
_DANGEROUS_ESCAPE = re.compile(r"%(?:0[0-9A-Fa-f]|1[0-9A-Fa-f]|2[35fF]|3[fF]|40|5[cC]|7[fF])")
_BLOCKED_SUFFIXES = (
    ".example",
    ".internal",
    ".invalid",
    ".lan",
    ".local",
    ".localhost",
    ".onion",
    ".test",
)
_BLOCKED_HOSTS = frozenset(
    {
        "0.0.0.0",
        "bit.ly",
        "docs.google.com",
        "drive.google.com",
        "dropbox.com",
        "forms.gle",
        "localhost",
        "lnkd.in",
        "linktr.ee",
        "metadata.google.internal",
        "t.co",
        "tinyurl.com",
        "typeform.com",
        "www.jotform.com",
    }
)
_DOWNLOAD_SUFFIXES = (
    ".app",
    ".dmg",
    ".docm",
    ".exe",
    ".iso",
    ".jar",
    ".msi",
    ".pkg",
    ".scr",
    ".xlsm",
    ".zip",
)
_RECRUITING_PLATFORM_SUFFIXES = (
    "applytojob.com",
    "ashbyhq.com",
    "avature.net",
    "bamboohr.com",
    "greenhouse.io",
    "icims.com",
    "jobvite.com",
    "lever.co",
    "myworkdayjobs.com",
    "myworkdaysite.com",
    "oraclecloud.com",
    "recruitee.com",
    "rippling.com",
    "smartrecruiters.com",
    "taleo.net",
    "workable.com",
    "workatastartup.com",
)


@dataclass(frozen=True)
class URLDecision:
    url: str
    host: str
    reason: str | None = None


def clean_text(value: object) -> str:
    text = html.unescape(str(value or ""))
    text = re.sub(r"!\[[^]]*]\([^)]*\)", "", text)
    text = re.sub(r"\[([^]]+)]\([^)]*\)", r"\1", text)
    text = re.sub(
        r"</?(?:blockquote|br|div|h[1-6]|li|ol|p|section|table|td|th|tr|ul)\b[^>]*>",
        ". ",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"(?:\.\s*){2,}", ". ", text)
    return " ".join(text.replace("|", "/").split()).strip(" .")


def sanitize_job_url(value: str) -> URLDecision:
    raw = value.strip()
    if not raw or len(raw) > 4_096:
        return URLDecision("", "", "empty-or-oversized")
    if any(ord(character) < 32 or ord(character) == 127 for character in raw):
        return URLDecision("", "", "control-character")
    if "\\" in raw:
        return URLDecision("", "", "backslash")
    try:
        parsed = urlsplit(raw)
        host_value = parsed.hostname
        port = parsed.port
    except ValueError:
        return URLDecision("", "", "invalid-authority")
    if parsed.scheme.casefold() not in {"http", "https"} or not host_value:
        return URLDecision("", "", "invalid-scheme-or-host")
    if parsed.username is not None or parsed.password is not None:
        return URLDecision("", "", "embedded-credentials")
    if port not in {None, 443}:
        return URLDecision("", "", "nonstandard-port")
    try:
        host = host_value.encode("ascii", "strict").decode("ascii").casefold()
    except UnicodeError:
        return URLDecision("", "", "non-ascii-host")
    if len(host) > 253 or host.endswith(".") or "." not in host:
        return URLDecision("", host, "invalid-hostname")
    if any(
        not _HOST_LABEL.fullmatch(label) or label.startswith("xn--") for label in host.split(".")
    ):
        return URLDecision("", host, "invalid-hostname")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        return URLDecision("", host, "ip-literal")
    if host in _BLOCKED_HOSTS or any(host.endswith(suffix) for suffix in _BLOCKED_SUFFIXES):
        return URLDecision("", host, "blocked-host")

    path = re.sub(r"/{2,}", "/", parsed.path or "/")
    escapes = "".join(_PERCENT_ESCAPE.findall(path))
    if path.count("%") != len(escapes) // 3:
        return URLDecision("", host, "invalid-percent-escape")
    if _DANGEROUS_ESCAPE.search(path):
        return URLDecision("", host, "encoded-delimiter-or-control")
    path_segments = [segment.casefold() for segment in path.split("/")]
    if any(segment in {".", "..", "%2e", "%2e%2e", ".%2e", "%2e."} for segment in path_segments):
        return URLDecision("", host, "dot-segment")
    path = quote(path, safe="/%!$&*+,-._~;=:@").rstrip("/")
    if path.casefold().endswith("/apply"):
        path = path[:-6]
    if path.casefold().endswith(_DOWNLOAD_SUFFIXES):
        return URLDecision("", host, "download-link")
    try:
        parsed_query = parse_qsl(parsed.query, max_num_fields=64)
    except ValueError:
        return URLDecision("", host, "oversized-query")
    identity: dict[str, str] = {}
    for key, item in parsed_query:
        normalized_key = key.casefold()
        if normalized_key in _IDENTITY_QUERY and _QUERY_VALUE.fullmatch(item):
            identity.setdefault(normalized_key, item)
    query = urlencode(sorted(identity.items()))
    sanitized = urlunsplit(("https", host, path or "/", query, ""))
    return URLDecision(sanitized, host)


def reported_job_url(value: str) -> URLDecision:
    """Return the application URL exactly as supplied by a configured source feed."""
    raw = html.unescape(str(value or "")).strip()
    if not raw:
        return URLDecision("", "", "empty")
    try:
        parsed = urlsplit(raw)
        host = (parsed.hostname or "").casefold()
    except ValueError:
        return URLDecision("", "", "invalid-web-url")
    if parsed.scheme.casefold() not in {"http", "https"} or not parsed.netloc:
        return URLDecision("", host, "invalid-web-url")
    return URLDecision(raw, host)


def canonical_url(value: str) -> str:
    return sanitize_job_url(value).url


def is_recruiting_platform_url(value: str) -> bool:
    decision = sanitize_job_url(value)
    if not decision.url:
        return False
    host = decision.host
    if not any(
        host == suffix or host.endswith(f".{suffix}") for suffix in _RECRUITING_PLATFORM_SUFFIXES
    ):
        return False
    parsed = urlsplit(decision.url)
    parts = [part for part in parsed.path.split("/") if part]
    if "greenhouse.io" in host:
        return "jobs" in parts and any(part.isdigit() for part in parts)
    if host in {"jobs.ashbyhq.com", "jobs.lever.co", "jobs.eu.lever.co"}:
        return len(parts) >= 2
    if "myworkdayjobs.com" in host or "myworkdaysite.com" in host:
        return any(part.casefold() == "job" for part in parts) and len(parts) >= 3
    return len(parts) >= 2 or bool(parsed.query)


def external_identity(url: str, fallback: str) -> str:
    parsed = urlsplit(url)
    host = (parsed.hostname or "").casefold()
    parts = [part for part in parsed.path.split("/") if part and part.casefold() != "apply"]
    query = dict(parse_qsl(parsed.query))
    if "greenhouse.io" in host and "jobs" in parts:
        index = parts.index("jobs")
        if index + 1 < len(parts):
            return f"greenhouse:{parts[index + 1]}"
    if query.get("gh_jid"):
        return f"greenhouse:{query['gh_jid']}"
    if host == "jobs.lever.co" and len(parts) >= 2:
        return f"lever:{parts[1]}"
    if host == "jobs.ashbyhq.com" and len(parts) >= 2:
        return f"ashby:{parts[1]}"
    if "myworkdayjobs.com" in host or "myworkdaysite.com" in host:
        tenant = host.split(".")[0]
        requisition = parts[-1].rsplit("_", 1)[-1] if parts else fallback
        return f"workday:{tenant}:{requisition}"
    canonical = canonical_url(url)
    return canonical or fallback


def is_workday_host(host: object) -> bool:
    return str(host or "").endswith((".myworkdayjobs.com", ".myworkdaysite.com"))


def job_id(observation: Observation) -> str:
    identity = external_identity(observation.url, observation.external_id)
    digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:24]
    return f"job_{digest}"


def is_us_role(location: str, *, trusted_us: bool, context: str = "") -> bool:
    explicit_us = bool(_EXPLICIT_US_MARKER.search(location))
    state_code = bool(_US_STATE_CODE.search(location))
    foreign = bool(_FOREIGN_MARKER.search(location) or _CANADIAN_PROVINCE.search(location))
    if _FOREIGN_URL.search(context) and not explicit_us:
        return False
    if explicit_us or state_code:
        return True
    if foreign or _FOREIGN_MARKER.search(context):
        return False
    return trusted_us


def infer_program(title: str) -> Program | None:
    if _INTERN.search(title):
        return "internship"
    if _NEW_GRAD.search(title):
        return "new-grad"
    return None


def is_technical(title: str, description: str = "") -> bool:
    # St. Cloud is a city in Florida and Minnesota, not evidence of a cloud computing role.
    text = _ST_CLOUD.sub(" ", f"{title} {description[:2_000]}")
    return bool(_TECH.search(text))


def infer_cycle(*, title: str, description: str, program: Program, hint: str | None = None) -> str:
    text = f"{title} {description[:4_000]}".casefold()
    if program == "internship":
        if re.search(r"(?:fall|autumn)[^\n]{0,25}2026|2026[^\n]{0,25}(?:fall|autumn)", text):
            return "fall-2026"
        if re.search(r"(?:summer)[^\n]{0,25}2027|2027[^\n]{0,25}(?:summer)", text):
            return "summer-2027"
        if re.search(r"(?:spring)[^\n]{0,25}2027|2027[^\n]{0,25}(?:spring)", text):
            return "spring-2027"
        if re.search(r"(?:winter)[^\n]{0,25}2027|2027[^\n]{0,25}(?:winter)", text):
            return "winter-2027"
        if hint in {"fall-2026", "summer-2027", "spring-2027", "winter-2027"}:
            return hint
        return "unscheduled"
    explicit_years = re.findall(r"\b20(?:26|27)\b", text)
    if "2027" in explicit_years:
        return "2027"
    if "2026" in explicit_years:
        return "2026"
    if hint in {"2026", "2027"}:
        return hint
    return "unscheduled"


def epoch_date(value: object) -> str | None:
    if not isinstance(value, int | float):
        return None
    try:
        return datetime.fromtimestamp(value, tz=UTC).date().isoformat()
    except (OSError, OverflowError, ValueError):
        return None


def iso_date(value: object) -> str | None:
    text = str(value or "").strip()
    match = re.match(r"(20\d{2}-\d{2}-\d{2})", text)
    return match.group(1) if match else None
