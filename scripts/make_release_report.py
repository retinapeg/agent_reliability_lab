"""Print docs/report.md with the three rendered figures using ReportLab, offline."""

import argparse
import io
import os
import re
from html import escape
from pathlib import Path

from matplotlib import get_data_path
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase.pdfmetrics import registerFont, registerFontFamily, stringWidth
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Paragraph

from agent_reliability.analysis.release import verify

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "docs/report.md"
TARGET = ROOT / "output/pdf/agent-reliability-lab.pdf"
WIDTH, HEIGHT = A4
LEFT = 43
SPAN = WIDTH - 2 * LEFT
NAVY = colors.HexColor("#172D46")
SLATE = colors.HexColor("#445B70")
TEAL = colors.HexColor("#006E6B")
RULE = colors.HexColor("#CED9E1")


def paragraph(canvas, block, y):
    # The source uses only links, emphasis and inline code in prose.
    text = escape(" ".join(block.splitlines()), quote=False)
    # The printed edition names each file so readers can find it in an offline archive.
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"`([^`]+)`", r'<font name="StudyMono" size="9.2">\1</font>', text)
    para = Paragraph(text, ParagraphStyle(
        "body", fontName="StudySans", fontSize=9.7, leading=13.7, textColor=NAVY,
    ))
    _, h = para.wrap(SPAN, HEIGHT)
    para.drawOn(canvas, LEFT, y - h)
    return y - h - 8


def table(canvas, block, y):
    rows = [[c.strip() for c in line.strip("|").split("|")] for line in block.splitlines()]
    rows.pop(1)  # Markdown alignment rule
    step = 17
    ends = [LEFT, LEFT + 0.44 * SPAN, LEFT + 0.62 * SPAN, LEFT + 0.8 * SPAN, LEFT + SPAN]
    widths = [max(stringWidth(row[col], "StudyBold", 8.8) for row in rows)
              for col in range(5)]
    if any(ends[i] - ends[i - 1] < widths[i] + (widths[0] if i == 1 else 0) + 8
           for i in range(1, 5)):
        raise ValueError("Table columns overlap")
    for i, row in enumerate(rows):
        if i % 2 == 0:
            canvas.setFillColor(NAVY if not i else colors.HexColor("#F0F5F7"))
            canvas.rect(LEFT, y - step, SPAN, step, stroke=0, fill=1)
        canvas.setFont("StudyBold" if not i else "StudySans", 8.8)
        canvas.setFillColor(NAVY if i else colors.white)
        canvas.drawString(LEFT + 6, y - 12, row[0])
        for end, cell in zip(ends[1:], row[1:], strict=True):
            canvas.drawRightString(end - 6, y - 12, cell)
        y -= step
    canvas.setStrokeColor(RULE)
    canvas.line(LEFT, y, WIDTH - LEFT, y)
    return y - 10


def render():
    verify(ROOT)
    pages = SOURCE.read_text(encoding="utf-8").split("<!-- page -->")
    stream = io.BytesIO()
    fonts = Path(get_data_path()) / "fonts/ttf"
    for name, file in (("StudySans", "DejaVuSans"), ("StudyBold", "DejaVuSans-Bold"),
                       ("StudyMono", "DejaVuSansMono")):
        registerFont(TTFont(name, str(fonts / f"{file}.ttf")))
    registerFontFamily("StudySans", normal="StudySans", bold="StudyBold")
    os.environ["SOURCE_DATE_EPOCH"] = "1797033600"  # Release date in UTC
    canvas = Canvas(stream, pagesize=A4, invariant=1, pageCompression=1,
                    initialFontName="StudySans")
    canvas.setCreator("Agent Reliability Lab")
    canvas.setTitle(pages[0].splitlines()[0].lstrip("# "))
    canvas.setAuthor("Agent Reliability Lab")
    canvas.setSubject("Comparison of the frozen September and November 2026 coding studies")
    for number, page in enumerate(pages, 1):
        canvas.setFillColor(TEAL)
        canvas.setFont("StudyBold", 9)
        canvas.drawString(LEFT, HEIGHT - 32, "AGENT RELIABILITY LAB    /    RESEARCH REPORT")
        canvas.setFont("StudySans", 9)
        canvas.setFillColor(SLATE)
        canvas.drawRightString(WIDTH - LEFT, HEIGHT - 32, "12 December 2026")
        canvas.setLineWidth(0.6)
        canvas.setStrokeColor(RULE)
        for height in (HEIGHT - 42, 39):
            canvas.line(LEFT, height, WIDTH - LEFT, height)
        canvas.drawString(LEFT, 24, "Coding and independent review    /    Frozen Python tasks")
        canvas.drawRightString(WIDTH - LEFT, 24, f"{number}  /  {len(pages)}")
        y = HEIGHT - 55
        for block in page.strip().split("\n\n"):
            if block.startswith("#"):
                level, title = block.split(" ", 1)
                sub = level == "###"
                size = 12 if sub else 20
                if stringWidth(title, "StudyBold", size) > SPAN:
                    raise ValueError(f"Heading too wide: {title}")
                if not sub:
                    canvas.bookmarkPage(f"page{number}")
                    canvas.addOutlineEntry(title, f"page{number}")
                canvas.setFillColor(TEAL if sub else NAVY)
                canvas.setFont("StudyBold", size)
                canvas.drawString(LEFT, y - size, title)
                y -= size + 7
            elif block.startswith("!["):
                image = SOURCE.parent / block.split("](")[1].rstrip(")")
                pixels = ImageReader(str(image))
                w, h = pixels.getSize()
                height = SPAN * h / w
                canvas.drawImage(pixels, LEFT, y - height, width=SPAN, height=height)
                y -= height + 7
            elif block.startswith("|"):
                y = table(canvas, block, y)
            else:
                y = paragraph(canvas, block, y)
        if y < 39:
            raise ValueError(f"Page {number} exceeds the text area by {39 - y:.1f} pt")
        canvas.showPage()
    canvas.save()
    return stream.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="compare without writing")
    args = parser.parse_args()
    content = render()
    if args.check:
        if TARGET.read_bytes() != content:
            raise SystemExit("Report differs. Recheck the figure and ReportLab versions.")
        print("Report matched.")
    else:
        TARGET.parent.mkdir(parents=True, exist_ok=True)
        TARGET.write_bytes(content)
        print(TARGET.relative_to(ROOT))


if __name__ == "__main__":
    main()
