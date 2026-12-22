import re
from datetime import date

from groq import BadRequestError
from langchain_core.exceptions import OutputParserException
from pydantic import BaseModel, Field, field_validator, model_validator


EXTRACT_PROMPT = """Extract trip details from the user's request. Today is {today}.
Return only the structured JSON fields origin, destination, start_date, end_date,
days, travellers, budget_amount, budget_currency, interests and missing.
Use null for unknown scalar facts. Use empty arrays for unknown lists. Never guess. Use YYYY-MM-DD for dates.
Preserve explicit days even when conflicting with dates. Use inclusive calendar
days when deriving duration. Convert 2 lakh to 200000 and ₹ to INR.
Interests is a list, including food and accommodation preferences when supplied.
Missing is an array listing the null fields among origin, destination, days and budget_amount.
For a revision retain previous user constraints unless changed. Never treat a
generated suggestion as a fact supplied by the user. Preserve explicit IATA
codes in origin and destination."""

HOTEL_QUERY = "best areas and hotels to stay in {destination}, price per night"
PLACES_QUERY = "top things to do in {destination}{interests}, ticket prices and opening hours"
TRANSPORT_QUERY = "{destination} airport to city and local transport cost"


class Details(BaseModel):
    origin: str | None = None
    destination: str | None = None
    start_date: date | None = None
    end_date: date | None = None
    days: int | None = Field(None, gt=0)
    travellers: int | None = Field(None, gt=0)
    budget_amount: float | None = Field(None, ge=0, allow_inf_nan=False)
    budget_currency: str | None = None
    interests: list[str] = Field(default_factory=list)
    missing: list[str] = Field(default_factory=list)

    @field_validator("budget_amount", mode="before")
    @classmethod
    def parse_amount(cls, value):
        if isinstance(value, str):
            value = value.replace(",", "").replace("₹", "").strip()
            match = re.fullmatch(r"([0-9.]+)\s*(?:l|lakhs?)", value, re.I)
            if match:
                return float(match[1]) * 100000
        return value

    @model_validator(mode="after")
    def derive_fields(self):
        if self.start_date and self.end_date and self.days is None:
            self.days = (self.end_date - self.start_date).days + 1
        self.missing = [key for key in ("origin", "destination", "days", "budget_amount")
                        if getattr(self, key) is None]
        return self


class Trip(Details):
    departure_iata: str | None = None
    arrival_iata: str | None = None
    budget: str | None = None

    @model_validator(mode="before")
    @classmethod
    def load_legacy(cls, data):
        data = dict(data)
        for old in ("start", "end"):
            if old in data:
                data[old + "_date"] = data.pop(old)
        if data.get("budget") and data.get("budget_amount") is None:
            if re.fullmatch(r"₹\d[\d,]*", data["budget"]):
                data.update(budget_amount=data["budget"], budget_currency="INR")
        return data

    def summary(self):
        fields = self.model_dump(exclude_none=True, exclude={"missing", "budget_amount", "budget_currency"})
        if self.budget_amount is not None and not self.budget:
            fields["budget"] = f"{self.budget_amount:g} {self.budget_currency or ''}".strip()
        return ", ".join(f"{k}={v}" for k, v in fields.items() if v)


def extract(model, query):
    messages = [
        ("system", EXTRACT_PROMPT.format(today=date.today())),
        ("human", query),
    ]
    try:
        details = model.with_structured_output(Details, method="json_mode").invoke(messages)
    except (OutputParserException, BadRequestError):
        # Some deployed models only accept ordinary chat completions.
        reply = model.invoke(messages)
        text = reply.content.strip()
        details = Details.model_validate_json(text[text.index("{"):text.rindex("}") + 1])
    if not details:
        return None
    trip = Trip(**details.model_dump())
    for field, location in (("departure_iata", trip.origin), ("arrival_iata", trip.destination)):
        match = re.search(r"\b[A-Z]{3}\b", location or "")
        if match and match[0] in query:
            setattr(trip, field, match[0])
    return trip


def searches(trip):
    hotel = HOTEL_QUERY.format(destination=trip.destination)
    if trip.budget_amount is not None:
        currency = f" {trip.budget_currency}" if trip.budget_currency else ""
        hotel += f", {trip.budget_amount:g}{currency} total trip budget"
    if trip.start_date:
        hotel += f", from {trip.start_date}"
    if trip.end_date:
        hotel += f", until {trip.end_date}"
    if trip.travellers:
        hotel += f", {trip.travellers} travellers"
    interests = " ".join(trip.interests)
    return {
        "hotel_results": hotel,
        "places_results": PLACES_QUERY.format(destination=trip.destination,
                                               interests=" " + interests if interests else ""),
        "transport_results": TRANSPORT_QUERY.format(destination=trip.destination),
    }
