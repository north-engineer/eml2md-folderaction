"""File-level orchestration: .eml in, note folder out."""

import datetime as dt
import os
import re
import shutil
from dataclasses import dataclass, field
from typing import List, Optional

from . import parse as parsing
from . import render as rendering
from .options import Options

try:
    from zoneinfo import ZoneInfo
except ImportError:                                          # pragma: no cover
    ZoneInfo = None

_MSGID = re.compile(rb"(?im)^Message-ID:\s*(<[^>\r\n]+>)")
HEADER_PEEK = 128 * 1024


@dataclass
class Result:
    source: str
    folder: Optional[str] = None
    markdown: Optional[str] = None
    attachments: List[str] = field(default_factory=list)
    skipped: bool = False
    reason: str = ""

    def __str__(self):
        if self.skipped:
            return "skipped %s (%s)" % (os.path.basename(self.source), self.reason)
        return "%s -> %s (%d attachment%s)" % (
            os.path.basename(self.source), os.path.basename(self.folder or "?"),
            len(self.attachments), "" if len(self.attachments) == 1 else "s")


def local_zone():
    """This machine's IANA zone, not a frozen offset.

    ``datetime.now().astimezone().tzinfo`` hands back today's fixed offset,
    which quietly shifts every message sent on the other side of a DST
    boundary by an hour. Find the real zone instead.
    """
    if ZoneInfo is not None:
        candidates = []
        env = os.environ.get("TZ")
        if env:
            candidates.append(env.lstrip(":"))
        link = "/etc/localtime"
        if os.path.islink(link):
            target = os.path.realpath(link)
            marker = "/zoneinfo/"
            if marker in target:
                candidates.append(target.split(marker, 1)[1])
        for name in candidates:
            try:
                return ZoneInfo(name)
            except Exception:
                continue
    return dt.datetime.now().astimezone().tzinfo


def resolve_tz(name: Optional[str]):
    if not name:
        return local_zone()
    if ZoneInfo is None:                                     # pragma: no cover
        raise RuntimeError("zoneinfo is unavailable; drop the timezone option")
    return ZoneInfo(name)


def convert_bytes(raw: bytes, opts: Optional[Options] = None,
                  fallback_date: Optional[dt.datetime] = None):
    """Parse and render without touching the filesystem.

    Returns ``(markdown, ParsedMessage)``. Attachment bytes live on the
    message, so a caller can write them wherever it likes.
    """
    opts = opts or Options()
    tz = resolve_tz(opts.timezone)
    msg = parsing.parse(raw, parse_calendar=opts.parse_calendar)
    if msg.date is None and fallback_date is not None:
        msg.date, msg.date_source = fallback_date, "mtime"
    if msg.date is not None:
        msg.date = msg.date.astimezone(tz)
    return rendering.render(msg, opts, tz), msg


def convert_file(path: str, opts: Optional[Options] = None) -> Result:
    """Convert one ``.eml`` into a dated folder of markdown + attachments."""
    opts = opts or Options()
    path = os.path.abspath(path)
    result = Result(source=path)

    with open(path, "rb") as fh:
        raw = fh.read()

    mtime = dt.datetime.fromtimestamp(os.path.getmtime(path),
                                      tz=dt.timezone.utc)
    markdown, msg = convert_bytes(raw, opts, fallback_date=mtime)
    if msg.date is None:                                     # pragma: no cover
        result.skipped, result.reason = True, "no usable date"
        return result

    parent = os.path.abspath(os.path.expanduser(opts.out_dir)) if opts.out_dir \
        else os.path.dirname(path)
    base = rendering.folder_name(msg.date, opts.folder_format)
    folder, existing = _target_folder(parent, base, msg.message_id, opts)
    if folder is None:
        result.skipped, result.reason = True, existing
        result.folder = os.path.join(parent, base)
        return result

    result.folder = folder
    result.markdown = os.path.join(folder, os.path.basename(folder) + ".md")
    result.attachments = [os.path.join(folder, a.filename) for a in msg.attachments]

    if opts.dry_run:
        return result

    os.makedirs(folder, exist_ok=True)
    for att in msg.attachments:
        with open(os.path.join(folder, att.filename), "wb") as fh:
            fh.write(att.data)
    with open(result.markdown, "w", encoding="utf-8") as fh:
        fh.write(markdown)

    target_eml = os.path.join(folder, os.path.basename(folder) + ".eml")
    if os.path.abspath(path) != os.path.abspath(target_eml):
        if opts.keep_original:
            shutil.copy2(path, target_eml)
        else:
            shutil.move(path, target_eml)
    return result


def _target_folder(parent: str, base: str, message_id: str, opts: Options):
    """Pick the output folder. Returns ``(path, None)`` or ``(None, reason)``."""
    candidate = os.path.join(parent, base)
    if not os.path.exists(candidate):
        return candidate, None

    if message_id and _holds_message(candidate, message_id):
        return None, "already converted"
    if opts.on_existing == "skip":
        return None, "folder exists"
    if opts.on_existing == "replace":
        return candidate, None

    for n in range(2, 100):
        alt = "%s-%d" % (candidate, n)
        if not os.path.exists(alt):
            return alt, None
        if message_id and _holds_message(alt, message_id):
            return None, "already converted"
    return None, "too many folders for this timestamp"    # pragma: no cover


def _holds_message(folder: str, message_id: str) -> bool:
    """True when this folder already contains the same message."""
    try:
        names = os.listdir(folder)
    except OSError:                                          # pragma: no cover
        return False
    wanted = message_id.strip().encode("utf-8", "replace")
    for name in names:
        if not name.lower().endswith(".eml"):
            continue
        try:
            with open(os.path.join(folder, name), "rb") as fh:
                head = fh.read(HEADER_PEEK)
        except OSError:                                      # pragma: no cover
            continue
        found = _MSGID.search(head)
        if found and found.group(1) == wanted:
            return True
    return False
