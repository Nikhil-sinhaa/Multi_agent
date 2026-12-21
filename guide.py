"""Render a travel guide in memory, without loading remote content."""
from io import BytesIO
from xml.sax.saxutils import escape, quoteattr

from markdown_it import MarkdownIt
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Table, TableStyle

pdfmetrics.registerFont(TTFont("Vera", "Vera.ttf"))
pdfmetrics.registerFont(TTFont("VeraBold", "VeraBd.ttf"))
pdfmetrics.registerFontFamily("Vera", normal="Vera", bold="VeraBold")

GREEN = colors.HexColor("#106453")
BODY = ParagraphStyle("body", fontName="Vera", fontSize=10, leading=15,
                      textColor=colors.HexColor("#193732"), spaceAfter=7)
HEADING = ParagraphStyle("heading", parent=BODY, fontName="VeraBold", fontSize=14,
                         leading=19, textColor=GREEN, spaceBefore=9, keepWithNext=True)
CELL = ParagraphStyle("cell", parent=BODY, fontSize=9, leading=12, spaceAfter=0)


def plain(text):
    return escape(text.replace("₹", "INR "))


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
    canvas.setFont("Vera", 8)
    canvas.drawString(44, 30, "Check prices, schedules and availability before booking.")
    canvas.drawRightString(A4[0] - 44, 30, str(doc.page))


def guide_pdf(summary, markdown):
    data = BytesIO()
    doc = SimpleDocTemplate(data, pagesize=A4, title="Travel Saathi guide",
                            leftMargin=40, rightMargin=40, topMargin=56, bottomMargin=50)
    story = [Paragraph(plain(summary), HEADING)]
    rows = None
    heading = bullet = False
    parser = MarkdownIt("commonmark", {"html": False}).enable("table")
    for token in parser.parse(markdown):
        if token.type == "table_open":
            rows = []
        elif token.type == "tr_open":
            rows.append([])
        elif token.type == "table_close":
            story.append(Table(rows, colWidths=["*"] * len(rows[0]), repeatRows=1,
                               splitInRow=1, spaceAfter=10, style=TableStyle([
                                   ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#dceee8")),
                                   ("GRID", (0, 0), (-1, -1), .4, colors.HexColor("#bed6ce")),
                                   ("VALIGN", (0, 0), (-1, -1), "TOP"),
                               ])))
            rows = None
        elif token.type == "heading_open":
            heading = True
        elif token.type == "list_item_open":
            bullet = True
        elif token.type in ("inline", "fence", "code_block"):
            text = inline(token.children) if token.children else plain(token.content)
            if rows is not None:
                rows[-1].append(Paragraph(text, CELL))
            else:
                story.append(Paragraph(("•  " if bullet else "") + text, HEADING if heading else BODY))
            heading = bullet = False
    doc.build(story, onFirstPage=page_frame, onLaterPages=page_frame)
    return data.getvalue()
