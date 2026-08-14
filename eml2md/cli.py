"""Command line entry point."""

import argparse
import glob
import os
import sys
import traceback

from . import __version__
from .convert import convert_file
from .options import (BODY_CHOICES, ON_EXISTING_CHOICES, TAG_POSITION_CHOICES,
                      TAG_STYLE_CHOICES, Options)

DESCRIPTION = """\
Convert .eml files into dated Obsidian note folders.

Each message becomes a folder named for when it was sent (YYYY.mm.DD.HHMMSS)
holding the original .eml, a markdown rendering with YAML frontmatter, and
every attachment as its own file.
"""


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="eml2md", description=DESCRIPTION,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("paths", nargs="*", metavar="PATH",
                   help=".eml files, or directories to scan for them")
    p.add_argument("--version", action="version", version="eml2md " + __version__)
    p.add_argument("-c", "--config", metavar="FILE",
                   help="JSON config (default: ~/.config/eml2md/config.json)")

    out = p.add_argument_group("output")
    out.add_argument("-o", "--out-dir", metavar="DIR",
                     help="where note folders go (default: beside the .eml)")
    out.add_argument("-k", "--keep-original", action="store_true", default=None,
                     help="copy the .eml instead of moving it into the folder")
    out.add_argument("--on-existing", choices=ON_EXISTING_CHOICES,
                     help="what to do when the folder already exists "
                          "(default: suffix)")
    out.add_argument("--folder-format", metavar="FMT",
                     help="strftime pattern for folder names "
                          "(default: %%Y.%%m.%%d.%%H%%M%%S)")
    out.add_argument("--timezone", metavar="TZ",
                     help="IANA timezone for dates (default: this machine's)")

    body = p.add_argument_group("body")
    body.add_argument("-b", "--body", choices=BODY_CHOICES,
                      help="which part to render (default: auto = plain, "
                           "falling back to converted HTML)")
    body.add_argument("--wrap-quoted", action="store_true", default=None,
                      help="fold quoted reply history into a collapsed callout")
    body.add_argument("--attachments-heading", metavar="TEXT",
                      help='heading above leftover attachments '
                           '(default: "Attachments"; empty string for none)')

    ctx = p.add_argument_group("context")
    ctx.add_argument("--tag-style", choices=TAG_STYLE_CHOICES,
                     help="how domain tags are written (default: dot -> #acme.com)")
    ctx.add_argument("--tag-position", choices=TAG_POSITION_CHOICES,
                     help="where tags go (default: footer)")
    ctx.add_argument("--no-kind-tag", dest="kind_tag", action="store_false",
                     default=None, help="omit the #email / #invite tag")
    ctx.add_argument("--exclude-domain", metavar="DOMAIN", action="append",
                     dest="exclude_domains",
                     help="leave this domain out of tags and frontmatter "
                          "(repeatable)")
    ctx.add_argument("--me", metavar="ADDR", action="append",
                     help="your address or domain, to record sent/received "
                          "(repeatable)")
    ctx.add_argument("--no-threading", dest="threading", action="store_false",
                     default=None, help="omit message_id / in_reply_to / thread")
    ctx.add_argument("--no-calendar", dest="parse_calendar", action="store_false",
                     default=None, help="do not read event details out of .ics parts")

    run = p.add_argument_group("run")
    run.add_argument("-n", "--dry-run", action="store_true", default=None,
                     help="report what would be written, change nothing")
    run.add_argument("-v", "--verbose", action="store_true", default=None,
                     help="print each conversion")
    run.add_argument("-q", "--quiet", action="store_true",
                     help="only print errors")
    return p


def gather(paths):
    found = []
    for path in paths:
        path = os.path.expanduser(path)
        if os.path.isdir(path):
            found.extend(sorted(glob.glob(os.path.join(path, "*.eml"))))
            found.extend(sorted(glob.glob(os.path.join(path, "*.EML"))))
        elif os.path.isfile(path):
            found.append(path)
        else:
            matches = sorted(glob.glob(path))
            if not matches:
                raise FileNotFoundError(path)
            found.extend(matches)
    seen, out = set(), []
    for path in found:
        real = os.path.abspath(path)
        if real not in seen:
            seen.add(real)
            out.append(real)
    return out


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    if not args.paths:
        build_parser().print_help()
        return 2

    try:
        opts = Options.from_config(args.config)
    except (ValueError, OSError) as exc:
        print("eml2md: bad config: %s" % exc, file=sys.stderr)
        return 2

    overrides = {name: getattr(args, name, None) for name in (
        "out_dir", "keep_original", "on_existing", "folder_format", "timezone",
        "body", "wrap_quoted", "attachments_heading", "tag_style",
        "tag_position", "kind_tag", "exclude_domains", "me", "threading",
        "parse_calendar", "dry_run", "verbose")}
    try:
        opts = opts.merged(**overrides)
    except ValueError as exc:                                # pragma: no cover
        print("eml2md: %s" % exc, file=sys.stderr)
        return 2

    try:
        files = gather(args.paths)
    except FileNotFoundError as exc:
        print("eml2md: no such path: %s" % exc, file=sys.stderr)
        return 2
    if not files:
        if not args.quiet:
            print("eml2md: nothing to convert")
        return 0

    failures = 0
    for path in files:
        try:
            result = convert_file(path, opts)
        except Exception as exc:
            failures += 1
            print("eml2md: %s: %s" % (os.path.basename(path), exc),
                  file=sys.stderr)
            if opts.verbose:
                traceback.print_exc()
            continue
        if args.quiet:
            continue
        if opts.verbose or opts.dry_run or not result.skipped:
            prefix = "would write " if opts.dry_run and not result.skipped else ""
            print(prefix + str(result))
    return 1 if failures else 0


if __name__ == "__main__":                                   # pragma: no cover
    sys.exit(main())
