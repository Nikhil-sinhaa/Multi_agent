import os
import unittest
from unittest.mock import patch
from uuid import uuid4

from langchain_core.messages import AIMessage

import main
import storage
from trip import Trip


class PlannerTests(unittest.TestCase):
    @patch.dict(os.environ, {"GROQ_API_KEY": "mock", "TAVILY_API_KEY": "mock"})
    @patch("main.tavily_search", side_effect=TimeoutError)
    @patch("main.ChatGroq")
    def test_partial_and_followup(self, groq, hotels):
        model = groq.return_value
        parser = model.with_structured_output.return_value
        parser.invoke.return_value = Trip(destination="Paris", days=3, budget="₹50,000")
        model.invoke.side_effect = [AIMessage(content=text) for text in
                                    ["₹45,000", "₹35,000"]]
        first = main.collect("Paris, 3 days, ₹50,000")
        self.assertIn("Tavily", first["warnings"][0])
        self.assertEqual(6, hotels.call_count)
        self.assertIn("Paris", hotels.call_args.args[0])
        second = main.collect("Make it cheaper", first)
        self.assertIn("₹45,000", parser.invoke.call_args.args[0][-1][1])
        self.assertIn("₹45,000", model.invoke.call_args.args[0][-1].content)
        self.assertIn("₹35,000", second["final_response"])

    @patch.dict(os.environ, {"GROQ_API_KEY": "mock"})
    @patch("main.ChatGroq")
    def test_missing_destination(self, groq):
        groq.return_value.with_structured_output.return_value.invoke.return_value = Trip(days=2)
        with self.assertRaisesRegex(main.PlanningError, "Where"):
            main.collect("Two days")

    def test_dates(self):
        self.assertEqual(3, Trip(start="2027-01-01", end="2027-01-03").days)


@unittest.skipUnless(os.getenv("TEST_DATABASE_URL"), "Requires temporary PostgreSQL")
class HistoryTests(unittest.TestCase):
    def test_isolation(self):
        with patch.dict(os.environ, {"DATABASE_URL": os.environ["TEST_DATABASE_URL"],
                                    "GROQ_API_KEY": "", "TAVILY_API_KEY": ""}):
            self.addCleanup(storage.pool().close)
            a, b, password = [uuid4().hex for _ in range(3)]
            storage.create_user(a, password)
            storage.create_user(b, password)
            self.assertIsNone(storage.login(a, "wrong"))
            owner = storage.login(a, password)
            self.assertIsNotNone(owner)
            storage.save(owner, {"trip": Trip(destination="Paris", days=3), "final_response": "plan"})
            self.assertEqual(storage.recent(owner)[0]["trip"].destination, "Paris")
            self.assertEqual(storage.recent(storage.login(b, password)), [])


class ServiceTests(unittest.TestCase):
    @patch.dict(os.environ, {"GROQ_API_KEY": "mock", "TAVILY_API_KEY": ""})
    @patch("main.ChatGroq")
    @patch("storage.save")
    def test_model_failure_does_not_save(self, save, groq):
        model = groq.return_value
        model.with_structured_output.return_value.invoke.return_value = Trip(destination="Paris", days=6)
        model.invoke.side_effect = TimeoutError
        with self.assertRaisesRegex(main.PlanningError, "generate"):
            main.collect("plan a trip for 6 day from jharkhand to paris", owner=1)
        save.assert_not_called()

    def test_limits(self):
        with self.assertRaises(main.PlanningError):
            main.collect("a" * 2001)
        from limits import Window
        window = Window(1)
        with patch("limits.monotonic", side_effect=[0, 1, 61]):
            self.assertTrue(window.allow())
            self.assertFalse(window.allow())
            self.assertTrue(window.allow())


class PromptTests(unittest.TestCase):
    def test_optional_fields(self):
        from trip import Details, searches
        details = Details(destination="Paris", days=3, budget_amount="2 lakh")
        self.assertEqual(details.budget_amount, 200000)
        self.assertEqual(details.missing, ["origin"])
        queries = searches(Trip(destination="Paris", days=3))
        self.assertEqual(len(queries), 3)
        for query in queries.values():
            self.assertNotIn("None", query)
            self.assertIn("Paris", query)
        self.assertNotIn("budget", queries["hotel_results"])

    @patch.dict(os.environ, {"GROQ_API_KEY": "mock", "TAVILY_API_KEY": "mock"})
    @patch("main.tavily_search", side_effect=["hotel source", "museum source", "metro source"])
    @patch("main.ChatGroq")
    def test_search_and_final_prompt(self, groq, search):
        from trip import Details
        model = groq.return_value
        model.with_structured_output.return_value.invoke.return_value = Details(
            origin="Delhi", destination="Paris", start_date="2027-03-10",
            end_date="2027-03-14", travellers=2, interests=["museums", "local food"],
            budget_amount="₹2,50,000", budget_currency="INR")
        model.invoke.return_value = AIMessage(content="**Trip summary**")
        result = main.collect("Paris from Delhi for 5 days")
        self.assertEqual(result["trip"].days, 5)
        self.assertEqual([c.kwargs["temperature"] for c in groq.call_args_list], [0, 0.3])
        model.invoke.assert_called_once()
        hotel, places, transport = [c.args[0] for c in search.call_args_list]
        self.assertIn("250000 INR total trip budget", hotel)
        self.assertIn("museums local food", places)
        self.assertIn("airport to city", transport)
        prompt = model.invoke.call_args.args[0][-1].content
        for source in ("hotel source", "museum source", "metro source"):
            self.assertIn(source, prompt)

    @patch.dict(os.environ, {"GROQ_API_KEY": "mock"})
    @patch("main.ChatGroq")
    def test_conflicting_days(self, groq):
        groq.return_value.with_structured_output.return_value.invoke.return_value = Trip(
            destination="Paris", start_date="2027-03-10", end_date="2027-03-15", days=5)
        with self.assertRaisesRegex(main.PlanningError, "conflict"):
            main.collect("Paris, 5 days, 10–15 March")


class GuideTests(unittest.TestCase):
    @patch.dict(os.environ, {"GROQ_API_KEY": "mock", "TAVILY_API_KEY": ""})
    @patch("main.ChatGroq")
    def test_trip_scoped_requests(self, groq):
        model = groq.return_value
        parser = model.with_structured_output.return_value
        parser.invoke.return_value = Trip(destination="Paris", days=6)
        model.invoke.return_value = AIMessage(content="Sample itinerary")
        first = main.collect("Paris for 6 days, avoid stairs")
        second = main.collect("Add a museum", first)
        third = main.collect("Change the hotel", second)
        for prompt in (parser.invoke.call_args.args[0][-1][1], model.invoke.call_args.args[0][-1].content):
            for question in third["requests"]:
                self.assertIn(question, prompt)
        self.assertEqual(len(first["requests"]), 1)
        fresh = main.collect("New Paris trip")
        self.assertNotIn("avoid stairs", model.invoke.call_args.args[0][-1].content)
        self.assertEqual(fresh["requests"], ["New Paris trip"])

    def test_pdf(self):
        from guide import guide_pdf
        pdf = guide_pdf("Paris · ₹50,000", "## Budget\n\n|Item|Cost|\n|---|---|\n|Bus|₹50|\n\n"
                        "[Tickets](https://example.org/tickets)\n\n" + "Day **plan** & tips\n\n" * 110)
        self.assertTrue(pdf.startswith(b"%PDF-"))
        self.assertIn(b"https://example.org/tickets", pdf)
        self.assertGreater(pdf.count(b"/Type /Page\n"), 1)


class DeploymentTests(unittest.TestCase):
    @patch.dict(os.environ, {"GROQ_API_KEY": "mock", "GROQ_MODEL": "custom", "TAVILY_API_KEY": ""})
    @patch("main.ChatGroq")
    def test_deployment_model_and_json(self, groq):
        model = groq.return_value
        model.with_structured_output.return_value.invoke.return_value = Trip(
            origin="Jharkhand", destination="Paris", days=6)
        model.invoke.return_value = AIMessage(content="Itinerary")
        main.collect("plan a trip for 6 day from jharkhand to paris")
        self.assertEqual(model.with_structured_output.call_args.kwargs["method"], "json_mode")
        self.assertEqual([call.kwargs["model"] for call in groq.call_args_list], ["custom", "custom"])

    def test_provider_errors_hide_secrets(self):
        error = Exception("sensitive provider details")
        error.status_code = 401
        message = str(main.provider_error(error, "fallback"))
        self.assertIn("API key", message)
        self.assertNotIn("sensitive", message)

    @patch("main.ChatGroq")
    def test_chat_json_retry(self, groq):
        from langchain_core.exceptions import OutputParserException
        model = groq.return_value
        model.with_structured_output.return_value.invoke.side_effect = OutputParserException("invalid")
        model.invoke.return_value = AIMessage(content='{"origin":"Jharkhand","destination":"Paris","days":6}')
        trip = main.extract(model, "plan a trip for 6 day from jharkhand to paris")
        self.assertEqual((trip.origin, trip.destination, trip.days), ("Jharkhand", "Paris", 6))


class PresentationTests(unittest.TestCase):
    def test_saved_day_table_and_links(self):
        from itinerary import sections
        guide = sections("""## Flights
From Delhi

## Day‑by‑day plan
| Day | Morning | Afternoon | Evening |
| --- | --- | --- | --- |
| **1 – Arrival** | Café<br>walk | Visit the river | <https://example.com/very-long-link> |

## Budget table
| Item | Amount |
| --- | --- |
| Hotel | ₹5,000 |
""")
        self.assertEqual(list(guide), ["Itinerary", "Travel & stay", "Budget"])
        self.assertIn("### Day 1 – Arrival", guide["Itinerary"])
        self.assertIn("Café · walk", guide["Itinerary"])
        self.assertIn("[View source](https://example.com/very-long-link)", guide["Itinerary"])
        self.assertIn("| Hotel | ₹5,000 |", guide["Budget"])

    def test_source_index(self):
        from itinerary import references
        hit = "   1. **City guide**\nhttps://example.com/city\n\n## Raw search result"
        sources = references({"hotel_results": hit, "places_results": hit})
        self.assertEqual(sources.count("https://example.com/city"), 1)
        self.assertNotIn("Raw search", sources)

    def test_new_format(self):
        from itinerary import DAY, sections
        guide = sections("""Keep arrival day light.

## Itinerary
### Day 1 — Arrival
**Morning** Walk

### Day 2 — Museums
**Afternoon** Visit a gallery

## Travel & stay
[Hotel](https://example.org/hotel)

## Budget
Estimate

## Tips
Pack light""")
        self.assertEqual(list(guide), ["Itinerary", "Travel & stay", "Budget", "Tips"])
        self.assertEqual(DAY.findall(guide["Itinerary"]), [("1", "Arrival"), ("2", "Museums")])
        self.assertTrue(guide["Itinerary"].startswith("Keep arrival"))
        self.assertEqual(guide["Travel & stay"], "[Hotel](https://example.org/hotel)")

    def test_rome_sources_exclude_snippets(self):
        from itinerary import references
        raw = """
       4. **Best Places to Stay in Rome on a Budget**
https://www.bigworldsmallpockets.com/places-to-stay-rome

# Where to Stay in Rome?
| Area | Best For | Budget Range Per Night |
| Centro Storico | First timers | 120 – 250€ |

       5. **Top 8 Budget Friendly Rome Hotels**
https://www.youtube.com/watch?v=example

## Transcript
for a touch of elegance"""
        sources = references({"hotel_results": raw})
        self.assertIn("[Best Places to Stay in Rome on a Budget](https://", sources)
        self.assertIn("[Top 8 Budget Friendly Rome Hotels](https://", sources)
        self.assertNotIn("Transcript", sources)
        self.assertNotIn("Centro Storico", sources)
        self.assertNotIn("**", sources)
