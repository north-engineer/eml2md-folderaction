"""Render a ParsedMessage as an Obsidian note."""

import datetime as dt
import re
from typing import List, Optional

from . import ics
from .html2md import html_to_markdown, strip_tags
from .options import Options
from .parse import ParsedMessage

CID_TOKEN = re.compile(r"\[cid:([^\]\s]+)\]")
# Outlook plain text writes "label<url>" with no space before the bracket.
BARE_LINK = re.compile(r"(?<!\S)([^\s<>]+)<((?:https?://|mailto:)[^>\s]+)>")
QUOTE_START = re.compile(
    r"^(?:"
    r"-{2,}\s*(?:Original Message|Forwarded message|Forwarded Message)\s*-{2,}"
    r"|_{10,}"
    r"|From:\s.+"
    r"|On .{4,80}\bwrote:\s*"
    r"|Begin forwarded message:\s*"
    r")$", re.I)

_YAML_UNSAFE = re.compile(r"^[\s\-?:,\[\]{}#&*!|<>'\"%@`]|[:#]\s|:$|^$|[\n\r\t]|\s$")
_YAML_LOOKALIKE = re.compile(
    r"^(?:true|false|yes|no|on|off|null|~|[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)$", re.I)


# ---------------------------------------------------------------------------
# YAML helpers


def yaml_scalar(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    text = str(value)
    if _YAML_UNSAFE.search(text) or _YAML_LOOKALIKE.match(text):
        return '"%s"' % text.replace("\\", "\\\\").replace('"', '\\"')
    return text


def yaml_lines(key: str, value) -> List[str]:
    if isinstance(value, (list, tuple)):
        if not value:
            return []
        return ["%s:" % key] + ["  - %s" % yaml_scalar(v) for v in value]
    return ["%s: %s" % (key, yaml_scalar(value))]


# ---------------------------------------------------------------------------
# body


def _tidy_link(match) -> str:
    """``www.x.com<http://www.x.com/>`` -> ``www.x.com``; keep real link text."""
    label, url = match.group(1), match.group(2)
    bare = url.split("://", 1)[-1]
    if url.lower().startswith("mailto:"):
        bare = url[7:]
    needle = label.strip().rstrip("/.,;)")
    if needle and needle.lower() in bare.lower():
        return label
    # The label is real link text, but plain-text email only gives us the last
    # word of it. Keep both rather than build a mislabelled markdown link.
    return "%s <%s>" % (label, url)


def _plain_to_markdown(text: str, msg: ParsedMessage) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    by_cid = msg.cid_map()

    def swap(match):
        cid = match.group(1).strip("<>")
        name = by_cid.get(cid)
        if not name:
            return match.group(0)
        for att in msg.attachments:
            if att.cid == cid:
                att.referenced = True
        return "\n![[%s]]\n" % name

    text = CID_TOKEN.sub(swap, text)

    text = BARE_LINK.sub(_tidy_link, text)
    text = "\n".join(line.rstrip() for line in text.split("\n"))
    return re.sub(r"\n{3,}", "\n\n", text).strip("\n")


def _html_to_markdown(html: str, msg: ParsedMessage) -> str:
    by_cid = msg.cid_map()
    used: List[str] = []

    def resolve(cid):
        name = by_cid.get(cid)
        if name:
            used.append(cid)
        return name

    try:
        text, _ = html_to_markdown(html, resolve)
    except Exception:
        return strip_tags(html)
    for att in msg.attachments:
        if att.cid in used:
            att.referenced = True
    return text


def render_body(msg: ParsedMessage, opts: Options) -> str:
    mode = opts.body
    plain = (msg.plain or "").strip()
    html = (msg.html or "").strip()
    if mode == "plain" or (mode == "auto" and plain):
        if plain:
            return _plain_to_markdown(msg.plain, msg)
        mode = "html"
    if html:
        return _html_to_markdown(msg.html, msg)
    return _plain_to_markdown(msg.plain or "", msg)


def fold_quoted(body: str) -> str:
    """Tuck a quoted reply/forward chain into a collapsed Obsidian callout."""
    lines = body.split("\n")
    for i, line in enumerate(lines):
        stripped = line.strip()
        if i < 2 or not QUOTE_START.match(stripped):
            continue
        head = "\n".join(lines[:i]).rstrip("\n")
        tail = [l if l.startswith(">") else "> " + l for l in lines[i:]]
        return head + "\n\n> [!quote]- Earlier in this thread\n" + "\n".join(tail)
    return body


# ---------------------------------------------------------------------------
# tags


def style_domain(domain: str, style: str) -> str:
    if style == "dash":
        return domain.replace(".", "-")
    if style == "nested":
        return "domain/" + domain
    return domain


def build_tags(msg: ParsedMessage, opts: Options) -> List[str]:
    if opts.tag_style == "none" or opts.tag_position == "none":
        return []
    tags: List[str] = []
    if opts.kind_tag:
        tags.append("invite" if msg.events else "email")
    for domain in msg.domains(exclude=opts.exclude_domains):
        tag = style_domain(domain, opts.tag_style)
        if tag not in tags:
            tags.append(tag)
    return tags


# ---------------------------------------------------------------------------
# frontmatter


def _direction(msg: ParsedMessage, opts: Options) -> Optional[str]:
    if not opts.me:
        return None
    sender = (msg.from_addr or "").lower()
    domain = sender.partition("@")[2]
    return "sent" if sender in opts.me or domain in opts.me else "received"


def build_frontmatter(msg: ParsedMessage, opts: Options, tz) -> List[str]:
    when = msg.date
    lines: List[str] = []
    if when is not None:
        lines += yaml_lines("date", when.strftime("%Y.%m.%d"))
        lines += yaml_lines("time", when.strftime("%H:%M:%S"))
        lines += yaml_lines("datetime", when.replace(microsecond=0).isoformat())
    lines += yaml_lines("author", msg.from_addr or "unknown")
    if msg.from_name and msg.from_name.lower() != (msg.from_addr or "").lower():
        lines += yaml_lines("from_name", msg.from_name)
    lines += yaml_lines("To", [a for _, a in msg.to])
    lines += yaml_lines("Cc", [a for _, a in msg.cc])
    lines += yaml_lines("Bcc", [a for _, a in msg.bcc])
    reply = [a for _, a in msg.reply_to if a.lower() != (msg.from_addr or "").lower()]
    lines += yaml_lines("reply_to", reply)
    lines += yaml_lines("subject", msg.subject)

    lines += yaml_lines("kind", "invite" if msg.events else "email")
    direction = _direction(msg, opts)
    if direction:
        lines += yaml_lines("direction", direction)

    if opts.threading:
        if msg.thread and msg.thread != msg.subject:
            lines += yaml_lines("thread", msg.thread)
        if msg.message_id:
            lines += yaml_lines("message_id", msg.message_id)
        if msg.in_reply_to:
            lines += yaml_lines("in_reply_to", msg.in_reply_to)

    lines += yaml_lines("domains", msg.domains(exclude=opts.exclude_domains))
    lines += yaml_lines("attachments", [a.filename for a in msg.attachments])
    lines += _event_lines(msg, tz)

    if opts.tag_position in ("frontmatter", "both"):
        lines += yaml_lines("tags", build_tags(msg, opts))
    return lines


def _event_lines(msg: ParsedMessage, tz) -> List[str]:
    if not msg.events:
        return []
    event = msg.events[0]
    lines: List[str] = []
    if event.get("summary"):
        lines += yaml_lines("event_summary", event["summary"])
    for key, label in (("dtstart", "event_start"), ("dtend", "event_end")):
        if event.get(key) is not None:
            lines += yaml_lines(label, ics.format_when(ics.to_local(event[key], tz)))
    for key, label in (("location", "event_location"),
                       ("organizer", "event_organizer"),
                       ("recurrence", "event_recurrence")):
        if event.get(key):
            lines += yaml_lines(label, event[key])
    if event.get("attendees"):
        lines += yaml_lines("event_attendees", event["attendees"])
    if len(msg.events) > 1:
        lines += yaml_lines("event_count", len(msg.events))
    return lines


# ---------------------------------------------------------------------------
# document


def render(msg: ParsedMessage, opts: Options, tz=None) -> str:
    body = render_body(msg, opts)
    if opts.wrap_quoted:
        body = fold_quoted(body)

    sections = []
    if body.strip():
        sections.append(body.strip("\n"))

    leftovers = [a for a in msg.attachments if not a.referenced]
    if leftovers:
        block = ["## " + opts.attachments_heading, ""] if opts.attachments_heading \
            else []
        block += ["![[%s]]" % a.filename for a in leftovers]
        sections.append("\n".join(block))

    if opts.tag_position in ("footer", "both"):
        tags = build_tags(msg, opts)
        if tags:
            sections.append("---\n\n" + " ".join("#" + t for t in tags))

    head = "\n".join(["---"] + build_frontmatter(msg, opts, tz) + ["---"])
    text = head + "\n\n" + "\n\n".join(sections)
    return re.sub(r"\n{4,}", "\n\n\n", text).rstrip("\n") + "\n"


def folder_name(when: Optional[dt.datetime], fmt: str) -> str:
    if when is None:
        raise ValueError("message has no usable date")
    return when.strftime(fmt)
