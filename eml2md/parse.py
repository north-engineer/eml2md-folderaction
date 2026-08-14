"""Turn a raw RFC 822 message into a structure the renderer can use."""

import datetime as dt
import email
import email.policy
import email.utils
import mimetypes
import re
import unicodedata
from dataclasses import dataclass, field
from email.message import EmailMessage
from typing import Dict, List, Optional, Tuple

from . import ics

MAX_NAME = 120
_BAD_CHARS = re.compile(r'[\x00-\x1f\x7f/\\:*?"<>|\[\]^#]')
_WS = re.compile(r"\s+")
_RE_PREFIX = re.compile(
    r"^(?:\s*(?:re|fw|fwd|aw|sv|vs|antwort|tr|rif)\s*(?:\[\d+\])?\s*:\s*)+", re.I)


@dataclass
class Attachment:
    filename: str                 # unique, filesystem- and wikilink-safe
    original_name: str
    content_type: str
    data: bytes
    cid: Optional[str] = None
    inline: bool = False
    referenced: bool = False      # set once the body embeds it

    @property
    def size(self) -> int:
        return len(self.data)


@dataclass
class ParsedMessage:
    date: Optional[dt.datetime] = None          # aware, in the target timezone
    date_source: str = "header"                 # header | received | mtime
    from_addr: str = ""
    from_name: str = ""
    to: List[Tuple[str, str]] = field(default_factory=list)     # (name, addr)
    cc: List[Tuple[str, str]] = field(default_factory=list)
    bcc: List[Tuple[str, str]] = field(default_factory=list)
    reply_to: List[Tuple[str, str]] = field(default_factory=list)
    subject: str = ""
    message_id: str = ""
    in_reply_to: str = ""
    references: List[str] = field(default_factory=list)
    plain: Optional[str] = None
    html: Optional[str] = None
    attachments: List[Attachment] = field(default_factory=list)
    events: List[ics.Event] = field(default_factory=list)

    # -- derived ------------------------------------------------------------
    @property
    def thread(self) -> str:
        return _RE_PREFIX.sub("", self.subject or "").strip()

    @property
    def participants(self) -> List[str]:
        seen, out = set(), []
        for addr in [self.from_addr] + [a for _, a in self.to + self.cc + self.bcc]:
            key = addr.lower()
            if addr and key not in seen:
                seen.add(key)
                out.append(addr)
        return out

    def domains(self, exclude=()) -> List[str]:
        skip = {d.lower() for d in exclude}
        seen, out = set(), []
        for addr in self.participants:
            _, _, domain = addr.partition("@")
            domain = domain.strip().lower().strip(".")
            if domain and domain not in seen and domain not in skip:
                seen.add(domain)
                out.append(domain)
        return out

    def cid_map(self) -> Dict[str, str]:
        return {a.cid: a.filename for a in self.attachments if a.cid}


# ---------------------------------------------------------------------------
# parsing


def load(raw: bytes) -> EmailMessage:
    try:
        return email.message_from_bytes(raw, policy=email.policy.default)
    except Exception:                                        # pragma: no cover
        return email.message_from_bytes(raw, policy=email.policy.compat32)


def parse(raw: bytes, parse_calendar: bool = True) -> ParsedMessage:
    msg = load(raw)
    out = ParsedMessage()

    out.from_name, out.from_addr = _first_address(msg, "From")
    out.to = _addresses(msg, "To")
    out.cc = _addresses(msg, "Cc")
    out.bcc = _addresses(msg, "Bcc")
    out.reply_to = _addresses(msg, "Reply-To")
    out.subject = _header(msg, "Subject").strip()
    out.message_id = _header(msg, "Message-ID").strip()
    out.in_reply_to = _header(msg, "In-Reply-To").strip()
    out.references = _header(msg, "References").split()
    out.date = _date(msg)
    if out.date is None:
        received = _received_date(msg)
        if received is not None:
            out.date, out.date_source = received, "received"

    body_plain, body_html = _body_parts(msg)
    out.plain = _text(body_plain) if body_plain is not None else None
    out.html = _text(body_html) if body_html is not None else None

    skip = {id(p) for p in (body_plain, body_html) if p is not None}
    out.attachments = _attachments(msg, skip)

    if parse_calendar:
        for att in out.attachments:
            if att.content_type in ("text/calendar", "application/ics") or \
                    att.filename.lower().endswith(".ics"):
                try:
                    out.events.extend(
                        ics.parse_events(att.data.decode("utf-8", "replace")))
                except Exception:
                    pass
    return out


# -- headers ----------------------------------------------------------------


def _header(msg, name: str) -> str:
    value = msg.get(name)
    if value is None:
        return ""
    try:
        return str(value)
    except Exception:                                        # pragma: no cover
        return ""


def _addresses(msg, name: str) -> List[Tuple[str, str]]:
    raw = msg.get_all(name)
    if not raw:
        return []
    pairs = email.utils.getaddresses([str(v) for v in raw])
    out, seen = [], set()
    for display, addr in pairs:
        addr = addr.strip()
        if not addr or "@" not in addr:
            continue
        key = addr.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append((_clean(display), addr))
    return out


def _first_address(msg, name: str) -> Tuple[str, str]:
    found = _addresses(msg, name)
    if found:
        return found[0]
    return "", ""


def _clean(text: str) -> str:
    return _WS.sub(" ", (text or "").replace('"', "")).strip()


def _date(msg) -> Optional[dt.datetime]:
    raw = msg.get("Date")
    if raw is None:
        return None
    try:
        value = getattr(raw, "datetime", None)
        if value is None:
            value = email.utils.parsedate_to_datetime(str(raw))
    except Exception:
        return None
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=dt.timezone.utc)
    return value


def _received_date(msg) -> Optional[dt.datetime]:
    """Fall back to the timestamp on the earliest Received hop."""
    received = msg.get_all("Received") or []
    for raw in reversed([str(r) for r in received]):
        _, _, tail = raw.rpartition(";")
        try:
            value = email.utils.parsedate_to_datetime(tail.strip())
        except Exception:
            continue
        if value is not None:
            return value if value.tzinfo else value.replace(tzinfo=dt.timezone.utc)
    return None


# -- bodies -----------------------------------------------------------------


def _body_parts(msg):
    """Pick the plain and html parts that make up the message body."""
    plain = html = None
    try:
        plain = msg.get_body(preferencelist=("plain",))
        html = msg.get_body(preferencelist=("html",))
    except Exception:                                        # pragma: no cover
        plain = html = None
    if plain is None and html is None and not msg.is_multipart():
        ctype = msg.get_content_type()
        if ctype == "text/html":
            html = msg
        elif ctype.startswith("text/"):
            plain = msg
    return plain, html


def _text(part) -> str:
    try:
        content = part.get_content()
        if isinstance(content, str):
            return content
    except Exception:
        pass
    payload = part.get_payload(decode=True)
    if payload is None:
        return ""
    charset = part.get_content_charset() or "utf-8"
    try:
        return payload.decode(charset, "replace")
    except (LookupError, UnicodeDecodeError):                # pragma: no cover
        return payload.decode("utf-8", "replace")


# -- attachments ------------------------------------------------------------


def _attachments(msg, skip_ids) -> List[Attachment]:
    out: List[Attachment] = []
    taken: Dict[str, int] = {}
    calendar_parts = []

    for part in msg.walk():
        if part.get_content_maintype() == "multipart":
            continue
        if id(part) in skip_ids:
            continue
        ctype = part.get_content_type()
        disposition = part.get_content_disposition()
        raw_name = _filename(part)
        cid = (part.get("Content-ID") or "").strip().strip("<>") or None

        if raw_name is None and disposition != "attachment" and cid is None:
            # Unnamed alternative bodies are not attachments. Unnamed calendar
            # parts are held back: they are usually a duplicate of an attached
            # invite.ics, and only worth exporting when there is no such file.
            if ctype == "text/calendar":
                calendar_parts.append(part)
            continue

        data = _payload(part)
        if data is None:
            continue
        name = _unique(_safe_name(raw_name, ctype, len(out) + 1), taken)
        out.append(Attachment(
            filename=name,
            original_name=raw_name or name,
            content_type=ctype,
            data=data,
            cid=cid,
            inline=(disposition == "inline" or (cid is not None and
                                                disposition is None)),
        ))

    if calendar_parts and not any(a.filename.lower().endswith(".ics") for a in out):
        for part in calendar_parts:
            data = _payload(part)
            if data is None:
                continue
            name = _unique("invite.ics", taken)
            out.append(Attachment(filename=name, original_name="invite.ics",
                                  content_type="text/calendar", data=data))
    return out


def _filename(part) -> Optional[str]:
    try:
        name = part.get_filename()
    except Exception:                                        # pragma: no cover
        name = None
    if not name:
        return None
    return _clean(str(name))


def _payload(part) -> Optional[bytes]:
    try:
        data = part.get_payload(decode=True)
    except Exception:                                        # pragma: no cover
        return None
    if data is None:
        try:
            content = part.get_content()
        except Exception:                                    # pragma: no cover
            return None
        if isinstance(content, str):
            return content.encode("utf-8")
        if isinstance(content, (bytes, bytearray)):
            return bytes(content)
        return bytes(str(content), "utf-8")
    return data


def _safe_name(raw: Optional[str], content_type: str, index: int) -> str:
    """Filesystem- and wikilink-safe filename, with a sane fallback."""
    name = unicodedata.normalize("NFC", raw or "")
    name = _BAD_CHARS.sub("-", name)
    # Trimming dots as well as spaces and dashes keeps traversal fragments and
    # dotfiles from surviving as names.
    name = _WS.sub(" ", name).strip(" .-")
    if not name or not name.strip(" .-_"):
        ext = mimetypes.guess_extension(content_type) or ".bin"
        if content_type == "text/calendar":
            ext = ".ics"
        name = "attachment-%d%s" % (index, ext)
    stem, dot, ext = name.rpartition(".")
    if not dot or len(ext) > 12:
        stem, ext = name, ""
    if len(name) > MAX_NAME:
        keep = MAX_NAME - (len(ext) + 1 if ext else 0)
        stem = stem[:keep].rstrip(" -")
    return stem + ("." + ext if ext else "")


def _unique(name: str, taken: Dict[str, int]) -> str:
    key = name.lower()
    if key not in taken:
        taken[key] = 0
        return name
    stem, dot, ext = name.rpartition(".")
    if not dot:
        stem, ext = name, ""
    while True:
        taken[key] += 1
        candidate = "%s-%d%s" % (stem, taken[key], ("." + ext) if ext else "")
        if candidate.lower() not in taken:
            taken[candidate.lower()] = 0
            return candidate
