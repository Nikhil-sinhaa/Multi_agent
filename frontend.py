import os
import re
from html import escape
from base64 import b64encode
from pathlib import Path

import streamlit as st

import storage
from destinations import EXAMPLES
from guide import guide_pdf
from itinerary import DAY, references, sections
from main import PlanningError, collect, requests_for

st.set_page_config(page_title="Travel Saathi · Trip planner", page_icon="🧭", layout="wide")
ASSETS = Path(__file__).parent / "assets"


def artwork(name):
    data = (ASSETS / f"{name}.svg").read_bytes()
    return "data:image/svg+xml;base64," + b64encode(data).decode()


css = (ASSETS / "style.css").read_text().replace("VALLEY", artwork("valley"))
for city, paper in zip(EXAMPLES, ["#fbe3df", "#dfedf6", "#f9e9cf", "#deefe4"]):
    css += f".st-key-{city} {{--paper:{paper};--art:url({artwork(city.lower())})}}"
st.html(f"<style>{css}</style>")


def select_trip(index=None, draft=""):
    st.session_state.selected = index
    st.session_state.request = draft


def place(name):
    return name.title() if name.islower() else name


def title(trip):
    duration = "day" if trip.days == 1 else "days"
    return f"{place(trip.destination)} · {trip.days} {duration}"


def overview(trip, include_destination=True):
    parts = [title(trip) if include_destination else f"{trip.days} {'day' if trip.days == 1 else 'days'}"]
    if trip.origin:
        parts.insert(0, f"From {place(trip.origin)}")
    if trip.start_date or trip.end_date:
        parts.append(" – ".join(str(d) for d in (trip.start_date, trip.end_date) if d))
    if trip.travellers:
        parts.append(f"{trip.travellers} traveller" + ("s" if trip.travellers != 1 else ""))
    if trip.budget:
        parts.append(trip.budget)
    elif trip.budget_amount is not None:
        amount = f"{trip.budget_amount:,.2f}".rstrip("0").rstrip(".")
        parts.append(f"{amount} {trip.budget_currency or ''}".strip())
    return " · ".join(parts)


with st.sidebar:
    st.html('<div class="brand">Travel Saathi</div>')
    if "owner" in st.session_state:
        if st.button("Sign out"):
            st.session_state.clear()
            st.rerun()
    elif os.getenv("DATABASE_URL"):
        with st.form("login", clear_on_submit=True):
            name = st.text_input("Username")
            password = st.text_input("Password", type="password")
            if st.form_submit_button("Sign in"):
                try:
                    owner = storage.login(name, password)
                    if owner is None:
                        st.error("Invalid credentials.")
                    else:
                        history = storage.recent(owner)
                        st.session_state.clear()
                        st.session_state.update(owner=owner, history=history)
                        st.rerun()
                except ValueError as exc:
                    st.error(str(exc))
                except Exception:
                    st.error("History unavailable. Try again later or plan as a guest.")
    history = st.session_state.setdefault("history", [])
    st.button("New trip", icon=":material/add:", on_click=select_trip, width="stretch")
    st.divider()
    st.html('<div class="kicker">Recent trips</div>')
    if not history:
        st.caption("Your last 10 plans will appear here.")
    for index, item in enumerate(history):
        st.button(title(item["trip"]), key=f"history_{index}", on_click=select_trip,
                  args=(index,), width="stretch", help=item.get("query"))
    if "owner" not in st.session_state:
        st.caption("Guest session · Download your plans before leaving.")

selected = st.session_state.get("selected", 0 if history else None)
previous = history[selected] if selected is not None else None


def day_plan(text):
    days = list(DAY.finditer(text))
    if not days:
        st.markdown(text)
        return
    intro = text[:days[0].start()].strip()
    if intro:
        if intro.startswith(("**Trip summary", "## Trip summary")):
            with st.expander("Trip details and assumptions"):
                st.markdown(intro)
        else:
            st.markdown(intro)
    for i, match in enumerate(days):
        end = days[i + 1].start() if i + 1 < len(days) else len(text)
        name = escape(match[2].strip("* "))
        with st.container(key=f"stop_{i}"):
            st.html(f'<div class="day-title"><span>Day {match[1]}</span>{name}</div>')
            body = text[match.end():end].strip()
            body = re.sub(r"(?im)^[-*]?\s*\*\*(morning|afternoon|evening|estimated spend):?\*\*[: ]*",
                          r"\n\n**\1** ", body)
            st.markdown(body.strip())


def display(result):
    trip = result["trip"]
    summary = overview(trip)
    groups = sections(result["final_response"])
    sources = references(result)
    if sources:
        groups["Sources"] = sources
    content = "\n\n".join([*result["warnings"], *(f"## {name}\n\n{text}" for name, text in groups.items())])
    with st.container(key="result"):
        st.html(f"""<div class="hero trip-cover"><small>Your itinerary</small>
        <h1>{escape(place(trip.destination))}</h1>
        <div>{escape(overview(trip, include_destination=False))}</div></div>""")
        with st.container(horizontal=True, key="actions"):
            try:
                guide = guide_pdf(summary, content)
            except Exception:
                st.warning("PDF export failed. You can still download the Markdown guide.")
            else:
                st.download_button("Download PDF", guide, file_name="travel_guide.pdf",
                                   type="primary", mime="application/pdf", icon=":material/download:", on_click="ignore")
            with st.popover("Revise trip", icon=":material/edit:"):
                composer()
                with st.expander("Previous requests"):
                    for request in requests_for(result):
                        st.text(request)
        if problem := st.session_state.pop("problem", None):
            st.error(problem)
        for warning in result["warnings"]:
            st.warning(warning)
        for tab, (name, text) in zip(st.tabs(list(groups)), groups.items()):
            with tab:
                if name == "Itinerary":
                    day_plan(text)
                elif name == "Sources":
                    with st.container(key="sources"):
                        st.markdown(text)
                else:
                    st.markdown(text)
        st.download_button("Download Markdown", summary + "\n\n" + content, file_name="travel_plan.md",
                           icon=":material/markdown:", on_click="ignore")
        st.caption("Check prices and availability before booking. Flight status reflects current records only.")


def submit():
    query = st.session_state.request.strip()
    if not query:
        st.session_state.problem = "Please describe your trip first."
        return
    try:
        with st.spinner("Planning your trip…"):
            result = collect(query, previous, st.session_state.get("owner"))
    except PlanningError as exc:
        st.session_state.problem = str(exc)
        return
    st.session_state.history = [result, *history[:9]]
    select_trip(0)


if not previous:
    st.html("""
    <div class="hero">
      <small>Travel Saathi</small>
      <h1>Where to next?</h1>
      <div>Turn your travel ideas into a day-by-day itinerary that fits your budget.</div>
    </div>""")

def composer():
    st.html('<div class="kicker">Revise this trip</div>' if previous else
            '<div class="kicker">Describe your trip</div>')
    hint = "Try changing the dates, budget or activities." if previous else (
        "Start with where you’re going and how long you’ll stay. Add your budget and interests if you like.")
    example = "Plan 5 days in Tokyo from Delhi for two under ₹1,50,000. We love street food."
    st.caption(hint)
    st.text_area("Describe your trip", key="request", max_chars=2000, height=100,
                 placeholder="Make it cheaper" if previous else example, label_visibility="collapsed")
    st.button("Update plan" if previous else "Plan my trip", type="primary",
              key="generate", icon=":material/arrow_forward:", icon_position="right",
              width="stretch", on_click=submit)


if previous:
    display(previous)
else:
    with st.container(key="composer"):
        composer()
        if problem := st.session_state.pop("problem", None):
            st.error(problem)
    with st.container(key="examples"):
        st.subheader("Try a sample trip", anchor=False)
        for col, (city, (days, budget)) in zip(st.columns(len(EXAMPLES)), EXAMPLES.items()):
            col.button(f"{city}  \n**{days} days**", key=city, width="stretch",
                       on_click=select_trip, args=(None, f"{city}, {days} days, {budget}"))
