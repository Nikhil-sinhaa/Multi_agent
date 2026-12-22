"""Shared presentation for new guides and previously saved Markdown plans."""
import re

from markdown_it import MarkdownIt

PARSER = MarkdownIt("commonmark", {"html": False}).enable("table")
DAY = re.compile(r"^#{1,4}\s+\**Day\s+(\d+)\b[ .:–—-]*(.*)$", re.I | re.M)
SOURCE = re.compile(r"^\s*\d+\.\s+\*\*(.+?)\*\*\s*\n(https?://[^\s]+)", re.M)


def stack_rows(headers, rows):
    """Give each row its own heading when a table is too wide for a phone."""
    lines = []
    for row in rows:
        label = row[0].strip("* ")
        if headers[0].lower() == "day" and re.match(r"^\d", label):
            label = "Day " + label
        lines.append("### " + label)
        for name, value in zip(headers[1:], row[1:]):
            if value and value not in ("-", "—"):
                if name.lower().startswith("approx. cost"):
                    name = "Estimated spend"
                lines.append(f"**{name.strip('* ')}**  {value}")
    return "\n\n".join(lines)


def compact_tables(markdown):
    lines = markdown.splitlines()
    replacements = []
    rows = None
    for token in PARSER.parse(markdown):
        if token.type == "table_open":
            start, end = token.map
            rows = []
        elif token.type == "tr_open":
            rows.append([])
        elif token.type == "inline" and rows:
            rows[-1].append(token.content.strip())
        elif token.type == "table_close":
            if len(rows) > 1 and len(rows[0]) > 3:
                replacements.append((start, end, stack_rows(rows[0], rows[1:])))
            rows = None
    for start, end, text in reversed(replacements):
        lines[start:end] = [text]
    return "\n".join(lines)


def sections(response):
    text = re.sub(r"<br\s*/?>", " · ", response, flags=re.I)
    text = text.replace("‑", "-").replace("\u202f", " ")
    text = re.sub(r"^---+\s*$", "", text, flags=re.M)
    text = re.sub(r"<(https?://[^>\s]+)>", r"[View source](\1)", text)
    text = re.sub(r"(?<![<(])https?://[^\s|<>]+", lambda m: f"[View source]({m[0]})", text)
    text = compact_tables(text)
    groups = {"Itinerary": [], "Travel & stay": [], "Budget": [], "Tips": []}
    current = "Itinerary"
    for block in re.split(r"(?=^##?\s+)", text, flags=re.M):
        block = block.strip()
        if not block:
            continue
        first, _, body = block.partition("\n")
        name = first.strip("#* ").lower()
        if first.startswith("#"):
            if re.match(r"day\s+\d+", name):
                current = "Itinerary"
                block = "### " + block.lstrip("# ")
            elif name.startswith(("day-by-day", "itinerary", "daily itinerary")):
                current = "Itinerary"
            elif name.startswith(("flight", "where to stay", "travel & stay", "transport", "accommodation")):
                current = "Travel & stay"
            elif name.startswith("budget"):
                current = "Budget"
            elif name.startswith(("tips", "check before", "travel tips")):
                current = "Tips"
            if name in (current.lower(), "budget table") or name.startswith("day-by-day"):
                block = body.strip()
        if block:
            groups[current].append(block)
    return {name: "\n\n".join(parts) for name, parts in groups.items() if parts} or {"Itinerary": response}


def references(result):
    groups = []
    flight = result.get("flight_results")
    if flight and flight != "Unavailable" and not flight.startswith("Skipped"):
        groups.append("### Flight status\n\n" + flight)
    seen = set()
    for field, label in (("hotel_results", "Hotels"), ("places_results", "Places"),
                         ("transport_results", "Transport")):
        links = []
        for title, url in SOURCE.findall(result.get(field) or ""):
            if url in seen:
                continue
            seen.add(url)
            title = re.sub(r"[\[\]*_<>]", "", title)
            url = url.replace("(", "%28").replace(")", "%29")
            links.append(f"- [{title}]({url})")
        if links:
            groups.append(f"### {label}\n\n" + "\n".join(links))
    return "\n\n".join(groups)
