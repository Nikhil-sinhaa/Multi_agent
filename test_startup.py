import os
import unittest
from unittest.mock import patch

from langchain_core.messages import AIMessage
from streamlit.testing.v1 import AppTest

import main


class StartupTests(unittest.TestCase):
    @patch.dict(os.environ, {"GROQ_API_KEY": "", "TAVILY_API_KEY": "", "DATABASE_URL": ""})
    def test_streamlit_without_keys(self):
        page = AppTest.from_file("frontend.py").run(timeout=10)
        self.assertFalse(page.exception)
        page.text_area[0].input("Weekend in Paris")
        page.button(key="generate").click().run()
        self.assertFalse(page.exception)
        self.assertIn("GROQ_API_KEY", page.error[0].value)

    @patch.dict(os.environ, {"GROQ_API_KEY": "test", "TAVILY_API_KEY": "test",
                             "AVIATION_STACK_API_KEY": "test", "DATABASE_URL": ""})
    @patch("tools.flight_tool.requests.get")
    @patch("tools.tavily_tool.TavilyClient")
    @patch("main.ChatGroq")
    def test_cli(self, groq, tavily, get):
        get.return_value.json.return_value = {"data": []}
        tavily.return_value.search.return_value = {"results": []}
        model = groq.return_value
        model.with_structured_output.return_value.invoke.return_value = main.Trip(
            destination="Mumbai", days=2, departure_iata="DEL", arrival_iata="BOM")
        model.invoke.side_effect = [AIMessage(content="plan")]
        query = "DEL to BOM for two days"
        with patch("builtins.input", return_value=query), patch("builtins.print") as output:
            main.main()
        self.assertIn("plan", output.call_args.args[2])
        self.assertEqual(get.call_args.kwargs["params"]["dep_iata"], "DEL")
        self.assertEqual(get.call_args.kwargs["params"]["arr_iata"], "BOM")
        self.assertIn(query, model.invoke.call_args.args[0][-1].content)

    @patch.dict(os.environ, {"GROQ_API_KEY": "test", "TAVILY_API_KEY": "", "DATABASE_URL": ""})
    @patch("main.ChatGroq")
    def test_streamlit_export(self, groq):
        model = groq.return_value
        model.invoke.return_value = AIMessage(content="Paris itinerary")
        model.with_structured_output.return_value.invoke.return_value = main.Trip(
            destination="Paris", days=3, budget="₹50,000")
        page = AppTest.from_file("frontend.py").run(timeout=10)
        page.text_area[0].input("Paris, 3 days, ₹50,000")
        page.button(key="generate").click().run()
        self.assertFalse(page.exception)
        self.assertEqual(len(page.get("download_button")), 2)
        self.assertIn("₹50,000", " ".join(el.proto.body for el in page.get("html")))

    @patch.dict(os.environ, {"GROQ_API_KEY": "test", "TAVILY_API_KEY": "", "DATABASE_URL": ""})
    @patch("main.ChatGroq")
    def test_samples_and_history(self, groq):
        model = groq.return_value
        model.invoke.return_value = AIMessage(content="Paris itinerary")
        model.with_structured_output.return_value.invoke.return_value = main.Trip(
            destination="Paris", days=3, budget="₹50,000")
        from destinations import EXAMPLES
        page = AppTest.from_file("frontend.py").run(timeout=10)
        for city, (days, budget) in EXAMPLES.items():
            model.with_structured_output.return_value.invoke.return_value = main.Trip(
                destination=city, days=days, budget=budget)
            model.invoke.return_value = AIMessage(content=f"{city} itinerary")
            page.button(key=city).click().run()
            self.assertEqual(page.text_area[0].value, f"{city}, {days} days, {budget}")
            page.button(key="generate").click().run()
            self.assertFalse(page.exception)
            self.assertFalse(page.error)
            self.assertFalse(page.code)
            result = page.session_state["history"][0]
            self.assertEqual(f"{city} itinerary", result["final_response"])
            self.assertEqual(page.text_area[0].value, "")
            page.sidebar.button[0].click().run()
        page.button(key="history_2").click().run()
        self.assertIn("Paris", " ".join(el.proto.body for el in page.get("html")))
        model.invoke.return_value = AIMessage(content="₹35,000")
        model.with_structured_output.return_value.invoke.return_value = main.Trip(destination="Paris", days=3)
        page.text_area[0].input("Make it cheaper")
        page.button(key="generate").click().run()
        self.assertIn("₹35,000", page.session_state["history"][0]["final_response"])

    @patch.dict(os.environ, {"DATABASE_URL": "test"})
    @patch("storage.recent", return_value=[])
    @patch("storage.login", return_value=123)
    def test_ui_login(self, login, recent):
        page = AppTest.from_file("frontend.py").run(timeout=10)
        page.text_input[0].input("test")
        page.text_input[1].input("password")
        page.sidebar.button[0].click().run()
        self.assertFalse(page.exception)
        self.assertEqual(page.session_state["owner"], 123)
        recent.assert_called_once_with(123)
        page.sidebar.button[0].click().run()
        self.assertFalse(page.exception)
        self.assertNotIn("owner", page.session_state)
