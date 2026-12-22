import os
from base64 import b64encode
from pathlib import Path

import streamlit as st

import storage
from destinations import EXAMPLES
from guide import guide_pdf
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


def title(trip):
    duration = "day" if trip.days == 1 else "days"
    return f"{trip.destination} · {trip.days} {duration}"


def overview(trip):
    parts = [title(trip)]
    if trip.origin:
        parts.insert(0, f"From {trip.origin}")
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


def display(result):
    summary = overview(result["trip"])
    with st.container(key="result"):
        st.subheader("Your itinerary", anchor=False)
        st.text(summary)
        for warning in result["warnings"]:
            st.warning(warning)
        st.markdown(result["final_response"])
        sources = []
        for field, label in (("flight_results", "Flight status"), ("hotel_results", "Hotels"),
                             ("places_results", "Places"), ("transport_results", "Transport")):
            if result.get(field) and result[field] != "Unavailable":
                with st.expander(label):
                    st.text(result[field])
                sources.append(f"## {label}\n\n{result[field]}")
        if sources:
            st.caption("Check prices before booking. Flight status reflects current records only.")
        document = "\n\n".join([summary, *result["warnings"], result["final_response"], *sources])
        with st.container(horizontal=True):
            try:
                guide = guide_pdf(summary, "\n\n".join([*result["warnings"], result["final_response"], *sources]))
            except Exception:
                st.warning("PDF export failed. You can still download the Markdown guide.")
            else:
                st.download_button("Download PDF", guide, file_name="travel_guide.pdf",
                                   mime="application/pdf", icon=":material/picture_as_pdf:", on_click="ignore")
            st.download_button("Download Markdown", document, file_name="travel_plan.md",
                               icon=":material/download:", on_click="ignore")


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

with st.container(key="composer"):
    if previous:
        st.html('<div class="kicker">Revise this trip</div>')
        st.caption(title(previous["trip"]))
        with st.expander("Previous requests for this trip"):
            for request in requests_for(previous):
                st.text(request)
    else:
        st.html('<div class="kicker">Describe your trip</div>')
    hint = "Try changing the dates, budget or activities." if previous else (
        "Start with where you’re going and how long you’ll stay. Add your budget and interests if you like.")
    example = "Plan 5 days in Tokyo from Delhi for two under ₹1,50,000. We love street food."
    st.caption(hint)
    st.text_area("Describe your trip", key="request", max_chars=2000, height=100,
                 placeholder="Make it cheaper" if previous else example, label_visibility="collapsed")
    st.button("Update plan" if previous else "Plan my trip", type="primary",
              key="generate", icon=":material/arrow_forward:", icon_position="right",
              width="stretch", on_click=submit)
    if problem := st.session_state.pop("problem", None):
        st.error(problem)

if previous:
    display(previous)
else:
    with st.container(key="examples"):
        st.subheader("Try a sample trip", anchor=False)
        for col, (city, (days, budget)) in zip(st.columns(len(EXAMPLES)), EXAMPLES.items()):
            col.button(f"{city}  \n**{days} days**", key=city, width="stretch",
                       on_click=select_trip, args=(None, f"{city}, {days} days, {budget}"))
