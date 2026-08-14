"""Regenerate tests/fixtures/*.eml.

The fixtures are synthetic: invented people at example.com, shaped like the
real Outlook and Gmail output the converter has to survive. Run this only when
a fixture needs to change -- the generated files are committed.
"""

import base64
import os

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "fixtures")

# 1x1 PNG and a 2-byte-larger variant, so the two inline images differ.
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmM"
    "IQAAAABJRU5ErkJggg==")
JPG = base64.b64decode(
    "/9j/4AAQSkZJRgABAQEAYABgAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0a"
    "HBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/wAALCAABAAEBAREA/8QAFAABAAAAAAAA"
    "AAAAAAAAAAAACf/EABQQAQAAAAAAAAAAAAAAAAAAAAD/2gAIAQEAAD8AKp//2Q==")
PDF = b"%PDF-1.4\n1 0 obj<</Type/Catalog>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n"

ICS = "\r\n".join([
    "BEGIN:VCALENDAR",
    "METHOD:REQUEST",
    "PRODID:-//Microsoft Corporation//Outlook 16.0 MIMEDIR//EN",
    "VERSION:2.0",
    "BEGIN:VTIMEZONE",
    "TZID:Eastern Standard Time",
    "BEGIN:STANDARD",
    "DTSTART:16011104T020000",
    "TZOFFSETFROM:-0400",
    "TZOFFSETTO:-0500",
    "RRULE:FREQ=YEARLY;INTERVAL=1;BYDAY=1SU;BYMONTH=11",
    "END:STANDARD",
    "BEGIN:DAYLIGHT",
    "DTSTART:16010311T020000",
    "TZOFFSETFROM:-0500",
    "TZOFFSETTO:-0400",
    "RRULE:FREQ=YEARLY;INTERVAL=1;BYDAY=2SU;BYMONTH=3",
    "END:DAYLIGHT",
    "END:VTIMEZONE",
    "BEGIN:VEVENT",
    "ORGANIZER;CN=Dana Reyes:mailto:dana@northwind.example",
    "ATTENDEE;CN=Sam Okafor;RSVP=TRUE:mailto:sam@harbor.example",
    "ATTENDEE;CN=Jo Park:mailto:jo@northwind.example",
    "SUMMARY;LANGUAGE=en-US:Server room walkthrough",
    "DTSTART;TZID=Eastern Standard Time:20260119T090000",
    "DTEND;TZID=Eastern Standard Time:20260119T100000",
    "UID:040000008200E00074C5B7101A82E008000000001234",
    "RRULE:FREQ=MONTHLY;INTERVAL=1;BYDAY=3MO",
    "LOCATION:Third floor IT closet\\, 100 Main St",
    "DESCRIPTION:Bring the rack drawings.",
    "STATUS:CONFIRMED",
    "END:VEVENT",
    "END:VCALENDAR",
    "",
])


def b64(data: bytes) -> str:
    text = base64.b64encode(data).decode("ascii")
    return "\n".join(text[i:i + 76] for i in range(0, len(text), 76))


def write(name: str, text: str):
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, name)
    with open(path, "wb") as fh:
        fh.write(text.replace("\n", "\r\n").encode("utf-8"))
    print("wrote", path)


# ---------------------------------------------------------------------------

OUTLOOK_INVITE = """\
Return-Path: <dana@northwind.example>
From: Dana Reyes <dana@northwind.example>
To: Sam Okafor <sam@harbor.example>, Jo Park <jo@NORTHWIND.example>
Cc: "Ops, Team" <ops@harbor.example>
Subject: Server room walkthrough
Date: Mon, 19 Jan 2026 08:15:42 +0000
Message-ID: <AAA111@northwind.example>
Content-Type: multipart/mixed; boundary="OUTER"
MIME-Version: 1.0

--OUTER
Content-Type: multipart/alternative; boundary="INNER"

--INNER
Content-Type: text/plain; charset="utf-8"
Content-Transfer-Encoding: 7bit

Team,

Walkthrough is on the calendar. Agenda attached.

Thanks,
Dana

Dana Reyes  :  555-0100  :  dana@northwind.example<mailto:dana@northwind.example>  :  www.northwind.example<http://www.northwind.example/>

--INNER
Content-Type: text/html; charset="utf-8"
Content-Transfer-Encoding: 7bit

<html><body><p>Team,</p><p>Walkthrough is on the calendar. Agenda attached.</p>
<p>Thanks,<br>Dana</p></body></html>

--INNER--

--OUTER
Content-Type: text/calendar; method=REQUEST; charset="utf-8"
Content-Transfer-Encoding: 7bit

%(ics)s
--OUTER
Content-Type: application/pdf; name="Walkthrough Agenda.pdf"
Content-Disposition: attachment; filename="Walkthrough Agenda.pdf"
Content-Transfer-Encoding: base64

%(pdf)s

--OUTER--
""" % {"ics": ICS.replace("\r\n", "\n"), "pdf": b64(PDF)}

INLINE_IMAGE = """\
From: "Okafor, Sam" <sam@harbor.example>
To: dana@northwind.example
Subject: Re: Server room walkthrough
Date: Tue, 20 Jan 2026 14:05:00 -0500
Message-ID: <BBB222@harbor.example>
In-Reply-To: <AAA111@northwind.example>
References: <AAA111@northwind.example>
Content-Type: multipart/related; boundary="REL"; type="multipart/alternative"
MIME-Version: 1.0

--REL
Content-Type: multipart/alternative; boundary="ALT"

--ALT
Content-Type: text/plain; charset="utf-8"

Here is the plug I meant:

[cid:plug-photo-1]

And the label on the rack:

[cid:rack-label-1]

Sam

--ALT
Content-Type: text/html; charset="utf-8"

<html><body><p>Here is the plug I meant:</p>
<p><img src="cid:plug-photo-1" alt="plug"></p>
<p>And the label on the rack:</p>
<p><img src="cid:rack-label-1" alt="rack label"></p>
<p>Sam</p></body></html>

--ALT--

--REL
Content-Type: image/png; name="photo.png"
Content-Disposition: inline; filename="photo.png"
Content-ID: <plug-photo-1>
Content-Transfer-Encoding: base64

%(png)s

--REL
Content-Type: image/jpeg; name="photo.png"
Content-Disposition: inline; filename="photo.png"
Content-ID: <rack-label-1>
Content-Transfer-Encoding: base64

%(jpg)s

--REL--
""" % {"png": b64(PNG), "jpg": b64(JPG)}

HTML_ONLY = """\
From: notifications@ticketing.example
To: Sam Okafor <sam@harbor.example>
Subject: [Ticket #4021] Rack power question
Date: Wed, 8 Jul 2026 17:40:09 +0000
Message-ID: <CCC333@ticketing.example>
Content-Type: text/html; charset="utf-8"
Content-Transfer-Encoding: quoted-printable
MIME-Version: 1.0

<html><head><style>p{color:red}</style></head><body>
<h2>Ticket updated</h2>
<p>A technician replied to <b></b><b>ticket 4021</b>.</p>
<table><tr><th>Field</th><th>Value</th></tr>
<tr><td>Priority</td><td>Normal</td></tr>
<tr><td>Owner</td><td>Jo Park</td></tr></table>
<ul><li>Confirm the <i>NEMA L5-20</i> receptacle</li>
<li>Photograph the panel schedule</li></ul>
<p>Open it here: <a href=3D"https://tickets.example/4021">ticket 4021</a> or =
visit <a href=3D"https://tickets.example">https://tickets.example</a>.</p>
<blockquote><p>Original question: which plug is on the UPS?</p></blockquote>
</body></html>
"""

NO_ATTACHMENTS = """\
From: Jo Park <jo@northwind.example>
To: sam@harbor.example, dana@northwind.example
Subject: Re: Server room walkthrough
Date: Thu, 16 Jul 2026 11:02:33 -0400
Message-ID: <DDD444@northwind.example>
In-Reply-To: <BBB222@harbor.example>
Content-Type: text/plain; charset="utf-8"
MIME-Version: 1.0

Works for me.

On Tue, Jan 20, 2026 at 2:05 PM Sam Okafor <sam@harbor.example> wrote:
> Here is the plug I meant.
"""

if __name__ == "__main__":
    write("outlook-invite.eml", OUTLOOK_INVITE)
    write("inline-image.eml", INLINE_IMAGE)
    write("html-only.eml", HTML_ONLY)
    write("no-attachments.eml", NO_ATTACHMENTS)
