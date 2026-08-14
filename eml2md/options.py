"""Configuration for a conversion run."""

import json
import os
from dataclasses import dataclass, field, fields
from typing import List, Optional

CONFIG_ENV = "EML2MD_CONFIG"
DEFAULT_CONFIG = "~/.config/eml2md/config.json"

BODY_CHOICES = ("auto", "plain", "html")
TAG_STYLE_CHOICES = ("dot", "dash", "nested", "none")
TAG_POSITION_CHOICES = ("footer", "frontmatter", "both", "none")
ON_EXISTING_CHOICES = ("skip", "suffix", "replace")


@dataclass
class Options:
    """Everything that changes what a conversion produces.

    Defaults reproduce the layout this tool was modelled on: a folder named
    ``YYYY.mm.DD.HHMMSS`` in the sender's local-to-you timezone, holding the
    original ``.eml``, a markdown rendering, and every attachment as a file.
    """

    # --- where output goes -------------------------------------------------
    out_dir: Optional[str] = None          # default: alongside the source .eml
    keep_original: bool = False            # copy the .eml instead of moving it
    on_existing: str = "suffix"            # skip | suffix | replace

    # --- naming ------------------------------------------------------------
    timezone: Optional[str] = None         # IANA name; None = machine local
    folder_format: str = "%Y.%m.%d.%H%M%S"

    # --- body --------------------------------------------------------------
    body: str = "auto"                     # auto | plain | html
    wrap_quoted: bool = False              # fold quoted reply history into a callout

    # --- context enrichment ------------------------------------------------
    tag_style: str = "dot"                 # dot | dash | nested | none
    tag_position: str = "footer"           # footer | frontmatter | both | none
    kind_tag: bool = True                  # emit #email / #invite
    exclude_domains: List[str] = field(default_factory=list)
    me: List[str] = field(default_factory=list)   # your addresses/domains
    threading: bool = True                 # message_id / in_reply_to / thread
    parse_calendar: bool = True            # lift event details out of .ics parts
    attachments_heading: str = "Attachments"  # "" to emit bare embeds

    # --- misc --------------------------------------------------------------
    dry_run: bool = False
    verbose: bool = False

    def __post_init__(self):
        _check(self.body, BODY_CHOICES, "body")
        _check(self.tag_style, TAG_STYLE_CHOICES, "tag_style")
        _check(self.tag_position, TAG_POSITION_CHOICES, "tag_position")
        _check(self.on_existing, ON_EXISTING_CHOICES, "on_existing")
        self.exclude_domains = [d.lower().lstrip("@") for d in self.exclude_domains]
        self.me = [m.lower().lstrip("@") for m in self.me]

    # -- config file --------------------------------------------------------
    @classmethod
    def from_config(cls, path: Optional[str] = None) -> "Options":
        """Load options from JSON. Missing file -> plain defaults."""
        path = path or os.environ.get(CONFIG_ENV) or DEFAULT_CONFIG
        path = os.path.expanduser(path)
        if not os.path.isfile(path):
            return cls()
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return cls.from_dict(data)

    @classmethod
    def from_dict(cls, data: dict) -> "Options":
        known = {f.name for f in fields(cls)}
        unknown = set(data) - known
        if unknown:
            raise ValueError("unknown option(s): " + ", ".join(sorted(unknown)))
        return cls(**data)

    def merged(self, **overrides) -> "Options":
        """Copy with the non-None overrides applied."""
        data = {f.name: getattr(self, f.name) for f in fields(self)}
        data.update({k: v for k, v in overrides.items() if v is not None})
        return Options(**data)


def _check(value, choices, name):
    if value not in choices:
        raise ValueError(
            "%s must be one of %s (got %r)" % (name, ", ".join(choices), value)
        )
