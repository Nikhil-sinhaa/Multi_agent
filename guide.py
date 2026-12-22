"""Render a travel guide in memory, without loading remote content."""
from io import BytesIO
from xml.sax.saxutils import escape, quoteattr

from itinerary import PARSER
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Table, TableStyle

pdfmetrics.registerFont(TTFont("Vera", "Vera.ttf"))
pdfmetrics.registerFont(TTFont("VeraBold", "VeraBd.ttf"))
pdfmetrics.registerFontFamily("Vera", normal="Vera", bold="VeraBold")

GREEN = colors.HexColor("#106453")
BODY = ParagraphStyle("body", fontName="Vera", fontSize=10, leading=15,
                      textColor=colors.HexColor("#193732"), spaceAfter=7)
HEADING = ParagraphStyle("heading", parent=BODY, fontName="VeraBold", fontSize=14,
                         leading=19, textColor=GREEN, spaceBefore=9, keepWithNext=True)
CELL = ParagraphStyle("cell", parent=BODY, fontSize=9, leading=12, spaceAfter=0)


TITLE = ParagraphStyle("title", parent=HEADING, fontSize=17, leading=23, textColor=colors.white,
                       backColor=GREEN, borderPadding=13, leftIndent=13, rightIndent=13,
                       spaceBefore=14, spaceAfter=22)
SUBHEAD = ParagraphStyle("subhead", parent=HEADING, fontSize=11, leading=16,
                          spaceBefore=7, spaceAfter=5)
DAY = ParagraphStyle("day", parent=SUBHEAD, backColor=colors.HexColor("#e5f3ec"),
                     borderPadding=7, leftIndent=7, rightIndent=7, spaceBefore=13, spaceAfter=12)


def plain(text):
    return escape(text.replace("₹", "INR ").replace("→", " to ").replace("‑", "-")
                  .replace("\u202f", " ").replace("\u00a0", " "))


def inline(tokens):
    parts = []
    link = False
    for token in tokens:
        if token.type == "link_open":
            url = token.attrGet("href") or ""
            link = url.startswith(("https://", "http://"))
            if link:
                parts.append(f'<a href={quoteattr(url)} color="#106453"><u>')
        elif token.type == "link_close":
            if link:
                parts.append("</u></a>")
            link = False
        elif token.type == "strong_open":
            parts.append("<b>")
        elif token.type == "strong_close":
            parts.append("</b>")
        elif token.type in ("hardbreak", "softbreak"):
            parts.append("<br/>")
        else:
            parts.append(plain(token.content))
    return "".join(parts)


def page_frame(canvas, doc):
    canvas.setFillColor(GREEN)
    canvas.setFont("VeraBold", 11)
    canvas.drawString(44, A4[1] - 39, "TRAVEL SAATHI")
    canvas.setStrokeColor(colors.HexColor("#c3d8ce"))
    canvas.line(46, 44, A4[0] - 46, 44)
    canvas.setFont("Vera", 8)
    canvas.drawString(44, 30, "Check prices, schedules and availability before booking.")
    canvas.drawRightString(A4[0] - 44, 30, str(doc.page))


def guide_pdf(summary, markdown):
    data = BytesIO()
    doc = SimpleDocTemplate(data, pagesize=A4, title="Travel Saathi guide",
                            leftMargin=40, rightMargin=40, topMargin=56, bottomMargin=50)
    story = [Paragraph(plain(summary), TITLE)]
    rows = None
    heading = bullet = False
    day_start = None
    for token in PARSER.parse(markdown):
        if token.type == "table_open":
            rows = []
        elif token.type == "tr_open":
            rows.append([])
        elif token.type == "table_close":
            story.append(Table(rows, colWidths=[(doc.width - 12) / len(rows[0])] * len(rows[0]), repeatRows=1,
                               splitInRow=1, spaceAfter=10, style=TableStyle([
                                   ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#dceee8")),
                                   ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f6f8f6")]),
                                   ("TOPPADDING", (0, 0), (-1, -1), 6),
                                   ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                                   ("VALIGN", (0, 0), (-1, -1), "TOP"),
                               ])))
            rows = None
        elif token.type == "heading_open":
            if day_start is not None:
                story[day_start:] = [KeepTogether(story[day_start:])]
                day_start = None
            heading = HEADING if token.tag in ("h1", "h2") else SUBHEAD
        elif token.type == "list_item_open":
            bullet = True
        elif token.type in ("inline", "fence", "code_block"):
            text = inline(token.children) if token.children else plain(token.content)
            if rows is not None:
                rows[-1].append(Paragraph(text, CELL))
            else:
                if heading and token.content.strip("* ").lower().startswith("day "):
                    day_start = len(story)
                    heading = DAY
                story.append(Paragraph(("•  " if bullet else "") + text, heading or BODY))
            heading = bullet = False
    if day_start is not None:
        story[day_start:] = [KeepTogether(story[day_start:])]
    doc.build(story, onFirstPage=page_frame, onLaterPages=page_frame)
    return data.getvalue()
