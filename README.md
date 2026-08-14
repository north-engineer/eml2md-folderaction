# eml2md

Turn `.eml` files into dated Obsidian note folders, so a project's email is
searchable in the same place as the rest of the project.

Drop `Re: Office move.eml` into a `Communication/` folder and you get:

```
Communication/
└── 2026.05.21.194249/
    ├── 2026.05.21.194249.eml     ← the original, kept
    ├── 2026.05.21.194249.md      ← frontmatter + body + attachment links
    ├── Third floor plans.pdf
    └── Electrical power and systems plan.pdf
```

The folder name is when the message was sent, in your timezone
(`YYYY.mm.DD.HHMMSS`), so the directory listing is a chronological index of the
project's correspondence.

## Why

Pointing an agent at a mail client is expensive and vague. Pointing it at
`Clients/Acme/Active Projects/2026.05 Relocation/Communication/` is cheap and
exact: it can scan folder names for a date range, grep frontmatter for a
sender, read one message in full, and open the attachment that message
referenced — without loading a mailbox.

## The markdown

Verbatim output for `tests/fixtures/inline-image.eml`:

```markdown
---
date: 2026.01.20
time: 14:05:00
datetime: 2026-01-20T14:05:00-05:00
author: sam@harbor.example
from_name: Okafor, Sam
To:
  - dana@northwind.example
subject: "Re: Server room walkthrough"
kind: email
direction: sent
thread: Server room walkthrough
message_id: "<BBB222@harbor.example>"
in_reply_to: "<AAA111@northwind.example>"
domains:
  - harbor.example
  - northwind.example
attachments:
  - photo.png
  - photo-1.png
---

Here is the plug I meant:

![[photo.png]]

And the label on the rack:

![[photo-1.png]]

Sam

---

#email #harbor.example #northwind.example
```

What each part is for:

| Field | What it buys you |
| --- | --- |
| `date` / `time` / `datetime` | Sort and filter. `datetime` is ISO-8601 with the offset, so Dataview and JS both parse it. |
| `author`, `To`, `Cc` | Who was in the room. Grep-able addresses, header casing preserved. |
| `subject`, `thread` | `thread` is the subject with `Re:`/`Fwd:` stripped — every message in one conversation shares it. |
| `message_id`, `in_reply_to` | Exact reply chains, no guessing from subjects. |
| `kind` | `email` or `invite`. |
| `direction` | `sent` or `received`, once you tell it your addresses (`--me`). |
| `domains` | Every organisation on the message. |
| `attachments` | Filenames, so you can find the message that carried a document. |
| `event_*` | For invites: start, end, location, organiser, attendees, recurrence — lifted out of the `.ics`. |
| `#tags` footer | The same domains as Obsidian tags: `#harbor.example`, `#northwind.example`. Click one, see every message that touched that organisation. |

Inline images land where the message put them. Anything the body did not
reference is embedded under an `## Attachments` heading at the bottom.

## Install

Needs macOS and Python 3.9+ — that is what `/usr/bin/python3` already is. No
third-party packages, no virtualenv.

```bash
git clone https://github.com/north-engineer/eml2md-folderaction.git
cd eml2md-folderaction
./install.sh --config
```

Then wire it to a folder. Two ways:

**launchd (recommended).** Survives reboots, no Automation permission prompts,
and it catches files that appear through iCloud sync rather than the Finder:

```bash
./install.sh --watch "/path/to/Vault/Clients/Acme/Active Projects/2026.05 Relocation/Communication"
```

**Classic Folder Action.** The AppleScript route, if you want it attached the
way Folder Actions Setup shows it:

```bash
./install.sh --folder-action "/path/to/.../Communication"
```

macOS will ask your terminal for permission to control System Events the first
time. Both modes wait for a file to stop growing before converting it, so a
large message still syncing does not get half-converted.

Undo either with:

```bash
./install.sh --uninstall
```

## Use it directly

```bash
./bin/eml2md "message.eml"                  # one file
./bin/eml2md ~/Downloads/*.eml -o Communication   # many, into one folder
./bin/eml2md Communication --dry-run -v     # see what would happen
```

The original `.eml` is *moved* into the note folder, which is what makes a
watched folder self-clearing. `--keep-original` copies instead.

## Options

Every flag has a config-file equivalent in `~/.config/eml2md/config.json`, which
is what the folder action and launchd agent read.

| Flag | Config key | Default | |
| --- | --- | --- | --- |
| `-o, --out-dir DIR` | `out_dir` | beside the `.eml` | Where note folders go. |
| `-k, --keep-original` | `keep_original` | `false` | Copy the `.eml` instead of moving it. |
| `--on-existing` | `on_existing` | `suffix` | `skip`, `suffix`, or `replace` when the folder is taken. |
| `--folder-format FMT` | `folder_format` | `%Y.%m.%d.%H%M%S` | strftime pattern for folder names. |
| `--timezone TZ` | `timezone` | this machine's | IANA name, e.g. `America/Detroit`. |
| `-b, --body` | `body` | `auto` | `plain`, `html`, or `auto` (plain when present). |
| `--wrap-quoted` | `wrap_quoted` | `false` | Fold quoted reply history into a collapsed callout. |
| `--attachments-heading` | `attachments_heading` | `Attachments` | Empty string for bare embeds. |
| `--tag-style` | `tag_style` | `dot` | `dot` → `#acme.com`, `dash` → `#acme-com`, `nested` → `#domain/acme.com`, `none`. |
| `--tag-position` | `tag_position` | `footer` | `footer`, `frontmatter`, `both`, `none`. |
| `--no-kind-tag` | `kind_tag` | `true` | Drop the `#email` / `#invite` tag. |
| `--exclude-domain D` | `exclude_domains` | `[]` | Leave a domain out — your own, usually. |
| `--me ADDR` | `me` | `[]` | Your address or domain, to record `direction`. |
| `--no-threading` | `threading` | `true` | Drop `message_id` / `in_reply_to` / `thread`. |
| `--no-calendar` | `parse_calendar` | `true` | Do not read `.ics` parts. |
| `-n, --dry-run` | `dry_run` | `false` | Change nothing. |

A worked config:

```json
{
    "me": ["you@yourfirm.com", "yourfirm.com"],
    "exclude_domains": ["yourfirm.com"],
    "tag_style": "dot",
    "tag_position": "footer",
    "timezone": "America/Detroit"
}
```

Obsidian's documented tag characters are letters, digits, `_`, `-` and `/`. A
dot works in practice, and `#acme.com` reads better than the alternatives — but
if your setup disagrees, `--tag-style dash` or `nested` produce tags that stay
inside the documented set.

## Behaviour worth knowing

- **Timestamps are converted, not copied.** A header saying `15:24:24 +0000`
  becomes `10:24:24` in a `America/Chicago` vault, with the real zone — not
  today's offset — so a January message and a July message are both right.
- **Re-running is safe.** If a folder already holds a message with the same
  `Message-ID`, the file is skipped. Two different messages sent in the same
  second get `-2`, `-3` suffixes rather than overwriting each other.
- **Attachment names are sanitised**, deduplicated (`photo.png`,
  `photo-1.png`), and stripped of characters that break Obsidian wikilinks or
  path traversal.
- **Body source.** Outlook and Gmail send both plain text and HTML. Plain text
  is used by default because it survives the round trip better; `--body html`
  converts the HTML instead, which keeps tables, lists and link text, and
  places inline images more precisely. Messages with no plain part always use
  HTML.
- **Calendar parts.** An `.ics` attachment is exported as a file *and* read for
  frontmatter. A calendar part with no filename is exported as `invite.ics`
  only when the message carries no other `.ics`.

## Development

```bash
python3 -m unittest discover -s tests -v   # 73 tests, no dependencies
python3 tests/make_fixtures.py             # regenerate tests/fixtures/*.eml
```

The fixtures are synthetic messages shaped like real Outlook and Gmail output.

## Licence

MIT.
