"""Tests: python3 -m unittest discover -s tests -v"""

import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from eml2md import Options, convert_bytes, convert_file          # noqa: E402
from eml2md import ics, parse, render                            # noqa: E402
from eml2md.cli import main                                      # noqa: E402
from eml2md.html2md import html_to_markdown                      # noqa: E402

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
EASTERN = Options(timezone="America/Detroit")


def fixture(name: str) -> bytes:
    with open(os.path.join(FIXTURES, name + ".eml"), "rb") as fh:
        return fh.read()


def frontmatter(markdown: str) -> dict:
    """Good enough for the flat scalars and simple lists we emit."""
    lines = markdown.split("\n")
    assert lines[0] == "---"
    end = lines.index("---", 1)
    data, key = {}, None
    for line in lines[1:end]:
        if line.startswith("  - "):
            data.setdefault(key, []).append(_unquote(line[4:]))
        else:
            key, _, value = line.partition(":")
            key = key.strip()
            data[key] = _unquote(value.strip()) if value.strip() else []
    return data


def _unquote(value: str) -> str:
    if len(value) > 1 and value[0] == '"' and value[-1] == '"':
        return value[1:-1].replace('\\"', '"').replace("\\\\", "\\")
    return value


def body_of(markdown: str) -> str:
    lines = markdown.split("\n")
    return "\n".join(lines[lines.index("---", 1) + 1:])


class TempDir(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="eml2md-test-")
        self.addCleanup(shutil.rmtree, self.dir, True)

    def stage(self, name: str, as_name=None) -> str:
        dest = os.path.join(self.dir, (as_name or name) + ".eml")
        shutil.copy(os.path.join(FIXTURES, name + ".eml"), dest)
        return dest


# ---------------------------------------------------------------------------


class TestNaming(TempDir):
    def test_folder_name_is_local_time(self):
        # 2026-01-19 08:15:42 UTC is 03:15 in Detroit (EST, -05:00).
        result = convert_file(self.stage("outlook-invite"), EASTERN)
        self.assertEqual(os.path.basename(result.folder), "2026.01.19.031542")

    def test_folder_name_respects_dst(self):
        """A fixed local offset would put this an hour off."""
        winter = fixture("outlook-invite")
        summer = winter.replace(b"Mon, 19 Jan 2026 08:15:42 +0000",
                                b"Sun, 19 Jul 2026 08:15:42 +0000")
        for raw, expected in ((winter, "03:15:42"), (summer, "04:15:42")):
            _, msg = convert_bytes(raw, EASTERN)
            self.assertEqual(msg.date.strftime("%H:%M:%S"), expected)

    def test_timezone_option(self):
        _, msg = convert_bytes(fixture("outlook-invite"),
                               Options(timezone="Europe/Berlin"))
        self.assertEqual(msg.date.strftime("%Y.%m.%d.%H%M%S"), "2026.01.19.091542")

    def test_folder_format_option(self):
        opts = Options(timezone="America/Detroit", folder_format="%Y-%m-%d %H%M")
        result = convert_file(self.stage("outlook-invite"), opts)
        self.assertEqual(os.path.basename(result.folder), "2026-01-19 0315")

    def test_missing_date_falls_back_to_received(self):
        raw = (b"Received: from mx.example by mx2.example; "
               b"Mon, 19 Jan 2026 08:15:42 +0000\r\n"
               b"From: a@b.example\r\nSubject: no date\r\n\r\nbody\r\n")
        _, msg = convert_bytes(raw, EASTERN)
        self.assertEqual(msg.date_source, "received")
        self.assertEqual(msg.date.strftime("%H:%M:%S"), "03:15:42")


class TestFrontmatter(unittest.TestCase):
    def setUp(self):
        self.markdown, self.msg = convert_bytes(fixture("outlook-invite"), EASTERN)
        self.data = frontmatter(self.markdown)

    def test_core_fields(self):
        self.assertEqual(self.data["date"], "2026.01.19")
        self.assertEqual(self.data["time"], "03:15:42")
        self.assertEqual(self.data["datetime"], "2026-01-19T03:15:42-05:00")
        self.assertEqual(self.data["author"], "dana@northwind.example")
        self.assertEqual(self.data["from_name"], "Dana Reyes")
        self.assertEqual(self.data["subject"], "Server room walkthrough")

    def test_recipients_keep_header_casing_and_order(self):
        self.assertEqual(self.data["To"],
                         ["sam@harbor.example", "jo@NORTHWIND.example"])
        self.assertEqual(self.data["Cc"], ["ops@harbor.example"])

    def test_domains_are_deduped_and_lowercased(self):
        self.assertEqual(self.data["domains"],
                         ["northwind.example", "harbor.example"])

    def test_attachments_listed(self):
        self.assertEqual(self.data["attachments"],
                         ["Walkthrough Agenda.pdf", "invite.ics"])

    def test_subject_with_colon_is_quoted(self):
        markdown, _ = convert_bytes(fixture("inline-image"), EASTERN)
        self.assertIn('subject: "Re: Server room walkthrough"', markdown)

    def test_subject_starting_with_bracket_is_quoted(self):
        markdown, _ = convert_bytes(fixture("html-only"), EASTERN)
        self.assertIn('subject: "[Ticket #4021] Rack power question"', markdown)

    def test_threading_fields(self):
        data = frontmatter(convert_bytes(fixture("inline-image"), EASTERN)[0])
        self.assertEqual(data["thread"], "Server room walkthrough")
        self.assertEqual(data["in_reply_to"], "<AAA111@northwind.example>")
        self.assertEqual(data["message_id"], "<BBB222@harbor.example>")

    def test_threading_can_be_switched_off(self):
        opts = Options(timezone="America/Detroit", threading=False)
        data = frontmatter(convert_bytes(fixture("inline-image"), opts)[0])
        self.assertNotIn("in_reply_to", data)
        self.assertNotIn("thread", data)

    def test_direction_needs_me(self):
        self.assertNotIn("direction", self.data)
        opts = Options(timezone="America/Detroit", me=["harbor.example"])
        self.assertEqual(frontmatter(convert_bytes(fixture("inline-image"),
                                                   opts)[0])["direction"], "sent")
        self.assertEqual(frontmatter(convert_bytes(fixture("outlook-invite"),
                                                   opts)[0])["direction"],
                         "received")


class TestCalendar(unittest.TestCase):
    def setUp(self):
        self.markdown, self.msg = convert_bytes(fixture("outlook-invite"), EASTERN)
        self.data = frontmatter(self.markdown)

    def test_kind_is_invite(self):
        self.assertEqual(self.data["kind"], "invite")

    def test_event_details(self):
        self.assertEqual(self.data["event_summary"], "Server room walkthrough")
        self.assertEqual(self.data["event_start"], "2026-01-19T09:00:00-05:00")
        self.assertEqual(self.data["event_end"], "2026-01-19T10:00:00-05:00")
        self.assertEqual(self.data["event_location"],
                         "Third floor IT closet, 100 Main St")
        self.assertEqual(self.data["event_organizer"], "dana@northwind.example")
        self.assertEqual(self.data["event_recurrence"],
                         "FREQ=MONTHLY;INTERVAL=1;BYDAY=3MO")
        self.assertEqual(self.data["event_attendees"],
                         ["sam@harbor.example", "jo@northwind.example"])

    def test_unnamed_calendar_part_becomes_invite_ics(self):
        names = [a.filename for a in self.msg.attachments]
        self.assertEqual(names.count("invite.ics"), 1)

    def test_calendar_parsing_can_be_switched_off(self):
        opts = Options(timezone="America/Detroit", parse_calendar=False)
        data = frontmatter(convert_bytes(fixture("outlook-invite"), opts)[0])
        self.assertEqual(data["kind"], "email")
        self.assertNotIn("event_start", data)

    def test_windows_timezone_names(self):
        events = ics.parse_events(
            "BEGIN:VEVENT\r\n"
            "DTSTART;TZID=Eastern Standard Time:20260119T090000\r\n"
            "END:VEVENT\r\n")
        self.assertEqual(events[0]["dtstart"].utcoffset().total_seconds(),
                         -5 * 3600)

    def test_all_day_event_is_a_date(self):
        events = ics.parse_events(
            "BEGIN:VEVENT\r\nDTSTART;VALUE=DATE:20260119\r\nEND:VEVENT\r\n")
        self.assertEqual(ics.format_when(events[0]["dtstart"]), "2026-01-19")

    def test_line_folding(self):
        events = ics.parse_events(
            "BEGIN:VEVENT\r\nSUMMARY:Long\r\n  title\r\nEND:VEVENT\r\n")
        self.assertEqual(events[0]["summary"], "Long title")


class TestAttachments(TempDir):
    def test_files_are_written(self):
        result = convert_file(self.stage("outlook-invite"), EASTERN)
        for name in ("Walkthrough Agenda.pdf", "invite.ics"):
            self.assertTrue(os.path.isfile(os.path.join(result.folder, name)), name)

    def test_duplicate_names_get_suffixes(self):
        _, msg = convert_bytes(fixture("inline-image"), EASTERN)
        self.assertEqual([a.filename for a in msg.attachments],
                         ["photo.png", "photo-1.png"])

    def test_inline_images_land_where_the_text_referenced_them(self):
        markdown, _ = convert_bytes(fixture("inline-image"), EASTERN)
        body = body_of(markdown)
        self.assertIn("Here is the plug I meant:\n\n![[photo.png]]", body)
        self.assertIn("And the label on the rack:\n\n![[photo-1.png]]", body)
        self.assertNotIn("## Attachments", body)
        self.assertNotIn("[cid:", body)

    def test_inline_images_from_html_body(self):
        opts = Options(timezone="America/Detroit", body="html")
        markdown, _ = convert_bytes(fixture("inline-image"), opts)
        self.assertIn("![[photo.png]]", markdown)
        self.assertIn("![[photo-1.png]]", markdown)
        self.assertNotIn("## Attachments", body_of(markdown))

    def test_unreferenced_attachments_go_to_the_footer(self):
        markdown, _ = convert_bytes(fixture("outlook-invite"), EASTERN)
        body = body_of(markdown)
        self.assertIn("## Attachments\n\n![[Walkthrough Agenda.pdf]]", body)

    def test_attachments_heading_is_optional(self):
        opts = Options(timezone="America/Detroit", attachments_heading="")
        markdown, _ = convert_bytes(fixture("outlook-invite"), opts)
        self.assertNotIn("## Attachments", markdown)
        self.assertIn("![[Walkthrough Agenda.pdf]]", markdown)

    def test_filenames_are_made_safe(self):
        for raw, expected in (
                ("../../etc/passwd", "etc-passwd"),
                ("Q3 [final]|v2.pdf", "Q3 -final--v2.pdf"),
                ("bad:name.txt", "bad-name.txt"),
                ("", "attachment-1.bin"),
        ):
            self.assertEqual(parse._safe_name(raw, "application/octet-stream", 1),
                             expected)

    def test_long_filenames_are_trimmed_but_keep_the_extension(self):
        name = parse._safe_name("x" * 400 + ".pdf", "application/pdf", 1)
        self.assertTrue(name.endswith(".pdf"))
        self.assertLessEqual(len(name), parse.MAX_NAME)


class TestTags(unittest.TestCase):
    def markdown(self, **kwargs):
        opts = Options(timezone="America/Detroit", **kwargs)
        return convert_bytes(fixture("outlook-invite"), opts)[0]

    def test_footer_by_default(self):
        self.assertTrue(self.markdown().rstrip().endswith(
            "#invite #northwind.example #harbor.example"))

    def test_dash_style(self):
        self.assertIn("#northwind-example", self.markdown(tag_style="dash"))

    def test_nested_style(self):
        self.assertIn("#domain/northwind.example",
                      self.markdown(tag_style="nested"))

    def test_frontmatter_position(self):
        data = frontmatter(self.markdown(tag_position="frontmatter"))
        self.assertEqual(data["tags"],
                         ["invite", "northwind.example", "harbor.example"])
        self.assertNotIn("#invite ", self.markdown(tag_position="frontmatter"))

    def test_both_positions(self):
        markdown = self.markdown(tag_position="both")
        self.assertIn("tags:", markdown)
        self.assertIn("#northwind.example", markdown)

    def test_excluded_domains_disappear_everywhere(self):
        markdown = self.markdown(exclude_domains=["harbor.example"])
        self.assertNotIn("harbor.example", frontmatter(markdown)["domains"])
        self.assertNotIn("#harbor.example", markdown)

    def test_kind_tag_can_be_dropped(self):
        self.assertNotIn("#invite", self.markdown(kind_tag=False))

    def test_tags_can_be_switched_off(self):
        markdown = self.markdown(tag_position="none")
        self.assertNotIn("#northwind.example", markdown)


class TestBody(unittest.TestCase):
    def test_plain_is_preferred(self):
        markdown, _ = convert_bytes(fixture("outlook-invite"), EASTERN)
        self.assertIn("Walkthrough is on the calendar.", body_of(markdown))

    def test_outlook_link_noise_is_removed(self):
        markdown, _ = convert_bytes(fixture("outlook-invite"), EASTERN)
        self.assertIn("dana@northwind.example  :  www.northwind.example",
                      body_of(markdown))
        self.assertNotIn("<mailto:", markdown)

    def test_real_link_text_is_kept_as_an_autolink(self):
        text = render._tidy_link(
            render.BARE_LINK.match("options<https://example.com/x>"))
        self.assertEqual(text, "options <https://example.com/x>")

    def test_html_is_used_when_there_is_no_plain_part(self):
        markdown, _ = convert_bytes(fixture("html-only"), EASTERN)
        self.assertIn("## Ticket updated", markdown)

    def test_quoted_history_can_be_folded(self):
        opts = Options(timezone="America/Detroit", wrap_quoted=True)
        markdown, _ = convert_bytes(fixture("no-attachments"), opts)
        body = body_of(markdown)
        self.assertIn("> [!quote]- Earlier in this thread", body)
        self.assertIn("> On Tue, Jan 20, 2026 at 2:05 PM", body)
        self.assertTrue(body.strip().startswith("Works for me."))


class TestHtml(unittest.TestCase):
    def convert(self, html):
        return html_to_markdown(html)[0]

    def test_headings_and_emphasis(self):
        self.assertEqual(self.convert("<h2>Hi</h2><p>a <b>b</b> c</p>"),
                         "## Hi\n\na **b** c")

    def test_empty_emphasis_is_dropped(self):
        self.assertEqual(self.convert("<p>a<b></b>b</p>"), "ab")

    def test_emphasis_padding_stays_outside(self):
        self.assertEqual(self.convert("<p>a <b> b </b>c</p>"), "a **b** c")

    def test_lists_are_tight(self):
        self.assertEqual(self.convert("<ul><li>a</li><li>b</li></ul>"), "- a\n- b")

    def test_ordered_lists_are_numbered(self):
        self.assertEqual(self.convert("<ol><li>a</li><li>b</li></ol>"),
                         "1. a\n2. b")

    def test_nested_lists_are_indented(self):
        out = self.convert("<ul><li>a<ul><li>b</li></ul></li></ul>")
        self.assertIn("\n    - b", out)

    def test_link_text_that_is_the_url_is_left_bare(self):
        self.assertEqual(
            self.convert('<a href="https://x.example">https://x.example</a>'),
            "https://x.example")

    def test_link_with_text_becomes_markdown(self):
        self.assertEqual(self.convert('<a href="https://x.example">go</a>'),
                         "[go](https://x.example)")

    def test_table_becomes_a_table(self):
        out = self.convert("<table><tr><th>a</th><th>b</th></tr>"
                           "<tr><td>1</td><td>2</td></tr></table>")
        self.assertEqual(out, "| a | b |\n| --- | --- |\n| 1 | 2 |")

    def test_single_column_layout_table_is_unwrapped(self):
        out = self.convert("<table><tr><td>just text</td></tr></table>")
        self.assertEqual(out, "just text")

    def test_blockquote(self):
        self.assertEqual(self.convert("<blockquote><p>hi</p></blockquote>"), "> hi")

    def test_script_and_style_are_dropped(self):
        self.assertEqual(self.convert("<style>p{color:red}</style><p>hi</p>"), "hi")

    def test_unresolved_cid_does_not_leak_markup(self):
        self.assertEqual(self.convert('<img src="cid:x" alt="chart">'),
                         "[inline image: chart]")

    def test_malformed_html_does_not_raise(self):
        self.convert("<p>unclosed <b>bold <ul><li>x</table></p>")


class TestYaml(unittest.TestCase):
    def test_plain_scalars(self):
        self.assertEqual(render.yaml_scalar("hello"), "hello")
        self.assertEqual(render.yaml_scalar("a@b.example"), "a@b.example")

    def test_quotes_when_needed(self):
        for value in ("Re: hi", "[x] y", "- dash", "", "yes", "a  ",
                      "<id@x>", "trailing:"):
            self.assertTrue(render.yaml_scalar(value).startswith('"'), value)

    def test_time_is_not_quoted(self):
        self.assertEqual(render.yaml_scalar("03:15:42"), "03:15:42")

    def test_escapes_quotes(self):
        self.assertEqual(render.yaml_scalar('say "hi": now'), '"say \\"hi\\": now"')


class TestFileHandling(TempDir):
    def test_source_is_moved_into_the_folder(self):
        source = self.stage("outlook-invite")
        result = convert_file(source, EASTERN)
        self.assertFalse(os.path.exists(source))
        self.assertTrue(os.path.isfile(
            os.path.join(result.folder, "2026.01.19.031542.eml")))

    def test_keep_original_copies_instead(self):
        source = self.stage("outlook-invite")
        opts = Options(timezone="America/Detroit", keep_original=True)
        convert_file(source, opts)
        self.assertTrue(os.path.exists(source))

    def test_out_dir(self):
        target = os.path.join(self.dir, "notes")
        opts = Options(timezone="America/Detroit", out_dir=target,
                       keep_original=True)
        result = convert_file(self.stage("outlook-invite"), opts)
        self.assertEqual(os.path.dirname(result.folder), target)

    def test_rerunning_the_same_message_is_a_no_op(self):
        opts = Options(timezone="America/Detroit", keep_original=True)
        first = convert_file(self.stage("outlook-invite"), opts)
        second = convert_file(self.stage("outlook-invite", "again"), opts)
        self.assertTrue(second.skipped)
        self.assertEqual(second.reason, "already converted")
        parent = os.path.dirname(first.folder)
        folders = [d for d in os.listdir(parent)
                   if os.path.isdir(os.path.join(parent, d))]
        self.assertEqual(folders, [os.path.basename(first.folder)])

    def test_a_different_message_at_the_same_second_gets_a_suffix(self):
        opts = Options(timezone="America/Detroit", keep_original=True)
        first = convert_file(self.stage("outlook-invite"), opts)
        other = os.path.join(self.dir, "other.eml")
        with open(other, "wb") as fh:
            fh.write(fixture("outlook-invite").replace(b"<AAA111@", b"<ZZZ999@"))
        second = convert_file(other, opts)
        self.assertEqual(second.folder, first.folder + "-2")

    def test_on_existing_skip(self):
        opts = Options(timezone="America/Detroit", keep_original=True,
                       on_existing="skip")
        convert_file(self.stage("outlook-invite"), opts)
        other = os.path.join(self.dir, "other.eml")
        with open(other, "wb") as fh:
            fh.write(fixture("outlook-invite").replace(b"<AAA111@", b"<ZZZ999@"))
        self.assertTrue(convert_file(other, opts).skipped)

    def test_dry_run_writes_nothing(self):
        source = self.stage("outlook-invite")
        opts = Options(timezone="America/Detroit", dry_run=True)
        result = convert_file(source, opts)
        self.assertFalse(os.path.exists(result.folder))
        self.assertTrue(os.path.exists(source))

    def test_markdown_ends_with_one_newline(self):
        result = convert_file(self.stage("outlook-invite"), EASTERN)
        with open(result.markdown, encoding="utf-8") as fh:
            text = fh.read()
        self.assertTrue(text.endswith("\n"))
        self.assertFalse(text.endswith("\n\n"))


class TestCli(TempDir):
    def test_directory_argument_converts_everything(self):
        for name in ("outlook-invite", "inline-image", "html-only"):
            self.stage(name)
        self.assertEqual(main([self.dir, "--timezone", "America/Detroit", "-q"]), 0)
        folders = sorted(d for d in os.listdir(self.dir)
                         if os.path.isdir(os.path.join(self.dir, d)))
        self.assertEqual(folders, ["2026.01.19.031542", "2026.01.20.140500",
                                   "2026.07.08.134009"])

    def test_missing_path_is_an_error(self):
        self.assertEqual(main([os.path.join(self.dir, "nope.eml"), "-q"]), 2)

    def test_unreadable_message_does_not_stop_the_batch(self):
        broken = os.path.join(self.dir, "broken.eml")
        with open(broken, "wb") as fh:
            fh.write(b"\x00\x01 not an email")
        self.stage("outlook-invite")
        code = main([self.dir, "--timezone", "America/Detroit", "-q"])
        self.assertIn(code, (0, 1))
        self.assertTrue(os.path.isdir(os.path.join(self.dir, "2026.01.19.031542")))

    def test_options_round_trip_through_a_config_file(self):
        config = os.path.join(self.dir, "config.json")
        with open(config, "w", encoding="utf-8") as fh:
            fh.write('{"timezone": "UTC", "keep_original": true, '
                     '"tag_style": "dash"}')
        source = self.stage("outlook-invite")
        self.assertEqual(main([source, "-c", config, "-q"]), 0)
        folder = os.path.join(self.dir, "2026.01.19.081542")
        self.assertTrue(os.path.isdir(folder))
        with open(os.path.join(folder, "2026.01.19.081542.md"),
                  encoding="utf-8") as fh:
            self.assertIn("#northwind-example", fh.read())

    def test_bad_config_key_is_reported(self):
        config = os.path.join(self.dir, "config.json")
        with open(config, "w", encoding="utf-8") as fh:
            fh.write('{"nonsense": 1}')
        self.assertEqual(main([self.dir, "-c", config, "-q"]), 2)


if __name__ == "__main__":
    unittest.main()
