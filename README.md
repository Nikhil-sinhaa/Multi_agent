# Travel Saathi

A trip planner with a Streamlit interface and a terminal client. Prices are estimates. The app does not book or take payments.

## Run locally

Use Python 3.13. From the repository root on Linux or macOS, run

```bash
python3.13 -m venv myvenv
source myvenv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
python main.py
streamlit run frontend.py
```

On Windows, create the environment with `py -3.13 -m venv myvenv`, activate with `.\myvenv\Scripts\Activate.ps1` in PowerShell and use `Copy-Item .env.example .env`. Preserve any existing .env.

Set `GROQ_API_KEY` in .env before starting the app or in your hosting platform’s secrets for deployment. Open [the app](http://localhost:8501) and try “Plan a trip for 6 days from Jharkhand to Paris”. The illustrated samples fill in editable requests. All plans require Groq.

## Configure services

Set credentials in .env and restart the app. Leave unused settings blank.

| Variable | Purpose |
| --- | --- |
| GROQ_API_KEY | Structured extraction and a single Markdown planning call via Groq |
| GROQ_MODEL | Optional model override, defaults to openai/gpt-oss-120b |
| TAVILY_API_KEY | Three searches per plan for hotels, attractions and transport |
| AVIATION_STACK_API_KEY | Current route status when both airport codes are known |
| DATABASE_URL | Optional PostgreSQL account history |

For example, try “From DEL to BOM for two people, March 4–6 2027, under ₹50,000”. The planner needs a destination and duration or date range. It passes extracted dates, origin, destination, budget and travellers to the planning pipeline. AviationStack uses only the airport pair for current status. Verify future schedules and prices separately. Search failures produce warnings. If Groq fails, the app asks you to retry and leaves history unchanged.

Groq receives your request, the selected prior plan and its retained request history, Tavily receives destination, dates, group size, budget and interests and AviationStack receives route codes. Avoid submitting sensitive information. Guest plans remain in Streamlit session state until the session ends. Download a PDF guide or Markdown copy before leaving. The PDF includes the itinerary, warnings and available research. Rupees appear as INR. The bundled PDF font supports Latin text. For other scripts use the Markdown download.

## Accounts and follow-ups

Use an empty PostgreSQL 16 database and a role allowed to create tables. For example, with local PostgreSQL and a configured role, run `createdb travel_planner` and set `DATABASE_URL=postgresql://username:password@localhost:5432/travel_planner`.

Run `python storage.py` as the operator to create each account. Choose a unique name and password of at least 12 characters. Sign in from the sidebar. The app stores requests and plans in PostgreSQL, displays the ten latest plans for that account, and uses the selected plan for follow-ups such as “Make it cheaper”. Expand **Previous requests for this trip** to see the original request and up to nine most recent follow-ups. Each saved revision retains its own context. Choose **New trip** to start fresh. Signing out clears session state. In the terminal, `python main.py --login` uses the latest saved plan. Ordinary CLI runs are independent.

## Docker

```bash
docker build -t travel-planner .
docker run --rm --env-file .env -p 127.0.0.1:8501:8501 travel-planner
```

Use a database hostname reachable from the container. For account creation use `docker run --rm -it --env-file .env travel-planner python storage.py`.

## Checks and operations

```bash
python -m pip check
python -m compileall -q *.py tools
python -m unittest discover -v
```

Use a separate disposable database for `TEST_DATABASE_URL` to enable the account isolation test. This test writes sample accounts and trips. Provider tests use mocks. GitHub Actions runs these checks with PostgreSQL and builds the image on pushes and pull requests.

Requests are capped at 2,000 characters. Each process accepts 30 plan requests and 12 sign-in attempts per rolling minute across users. These counters reset on restart. The planner logs warning counts and provider error types. Before public deployment configure HTTPS, shared rate limits across replicas, database retention and provider spending limits.

## Example with live services

> Plan a 5-day Paris trip from Delhi for 2 adults, 10–14 March 2027, total budget ₹2,50,000 including flights. We like museums and local food, prefer vegetarian meals, and want a mid-range hotel near the metro.

Both arrival and departure count as trip days. Include explicit airport codes for the flight status lookup. Extraction uses temperature 0 and the final Markdown plan uses 0.3. The model is prompted to distinguish sourced prices from estimates. Verify the amounts, totals and links independently.
