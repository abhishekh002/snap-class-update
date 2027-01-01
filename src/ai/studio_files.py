"""Build files in memory from a single study result. No account access or uploads."""

from datetime import datetime, timedelta, timezone
from io import BytesIO
import re


def _text(value):
    return re.sub(r"[\x00-\x1f\ud800-\udfff\ufffe\uffff]", " ", value)


def _blocks(day):
    for block in day["blocks"]:
        yield f"{block['minutes']} min · {block['task']} — {_text(', '.join(block['topics']))}"


def word_file(tool, result, *, answers=False):
    from docx import Document
    from docx.shared import Inches, Pt, RGBColor

    doc = Document()
    title = result.get("guide") or {"notes": "Study notes", "quiz": "Practice quiz", "plan": "Study plan"}[tool]
    doc.core_properties.author = "Nexusclass"
    doc.core_properties.title = title
    section = doc.sections[0]
    section.left_margin = section.right_margin = Inches(0.85)
    brand = section.header.paragraphs[0].add_run("NEXUSCLASS")
    brand.bold = True
    brand.font.size = Pt(10)
    brand.font.color.rgb = RGBColor.from_string("1558C9")
    doc.add_heading(title, level=0)
    if result.get("guide"):
        doc.add_paragraph(result["intro"])
        for number, (heading, task, code) in enumerate(result["steps"], 1):
            doc.add_heading(f"{number}. {heading}", level=2)
            doc.add_paragraph(task)
            if code:
                p = doc.add_paragraph()
                p.paragraph_format.keep_together = True
                p.add_run(code).font.name = "Consolas"
    elif tool == "notes":
        if result["key_terms"]:
            doc.add_heading("Key terms", level=2)
            doc.add_paragraph(_text(" · ".join(result["key_terms"])))
        doc.add_heading("Key points", level=2)
        for point in result["key_points"]:
            p = doc.add_paragraph(_text(point["text"]), style="List Bullet")
            p.add_run(f"  (line {point['source_line']})").italic = True
    elif tool == "quiz":
        for q in result["questions"]:
            p = doc.add_paragraph()
            p.add_run(f"{q['number']}.  ").bold = True
            p.add_run(_text(q["question"]))
            p.paragraph_format.keep_with_next = bool(q["options"])
            for letter, choice in zip("ABCD", q["options"]):
                doc.add_paragraph(f"{letter})  {_text(choice)}", style="List Continue")
        if answers:
            doc.add_page_break()
            doc.add_heading("Answer key", level=1)
            for q, a in zip(result["questions"], result["answer_key"], strict=True):
                answer = a["answer"]
                letter = "ABCD"[q["options"].index(answer)] + ") " if q["options"] else ""
                doc.add_paragraph(f"{q['number']}.  {letter}{_text(answer)}  (line {a['source_line']})")
    else:
        doc.add_paragraph(f"{result['total_minutes']} minutes total")
        for day in result["schedule"]:
            doc.add_heading(f"Day {day['day']}", level=2)
            for block in _blocks(day):
                doc.add_paragraph(block, style="List Bullet")
    output = BytesIO()
    doc.save(output)
    return output.getvalue()


def _escape(value):
    return value.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _fold(line):
    # iCalendar limits physical lines to 75 octets, including the continuation space.
    length = 0
    parts = []
    for char in line:
        size = len(char.encode("utf-8"))
        if length + size > 75:
            parts.append("\r\n ")
            length = 1
        parts.append(char)
        length += size
    return "".join(parts)


def calendar_file(result, start, key):
    """One private event per day, with that day's actual topics and activities."""
    if start.utcoffset() is None or not re.fullmatch(r"[0-9a-f]{32}", key):
        raise ValueError("Choose a start time with a time zone and a valid study plan.")

    def utc(value):
        return value.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    stamp = utc(datetime.now(timezone.utc))
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Nexusclass//Study plan//EN"]
    for day in result["schedule"]:
        number = int(day["day"])
        when = start + timedelta(days=number - 1)
        minutes = sum(b["minutes"] for b in day["blocks"])
        topics = _text(", ".join(day["topics"]))
        lines.extend([
            "BEGIN:VEVENT", f"UID:{key}-{number}@nexusclass.local", f"DTSTAMP:{stamp}",
            f"DTSTART:{utc(when)}", f"DTEND:{utc(when + timedelta(minutes=minutes))}",
            f"SUMMARY:Nexusclass · Day {number} · {_escape(topics)}",
            "DESCRIPTION:" + _escape("\n".join(_blocks(day))), "CLASS:PRIVATE", "END:VEVENT",
        ])
    lines.append("END:VCALENDAR")
    return ("\r\n".join(map(_fold, lines)) + "\r\n").encode("utf-8")
