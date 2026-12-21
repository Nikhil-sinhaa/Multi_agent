import os

import requests

URL = "https://api.aviationstack.com/v1/flights"


def search_flight(trip):
    key = os.environ["AVIATION_STACK_API_KEY"]
    params = {
        "access_key": key,
        "dep_iata": trip.departure_iata,
        "arr_iata": trip.arrival_iata,
        "limit": 5,
    }
    response = requests.get(URL, params=params, timeout=10)
    response.raise_for_status()
    data = response.json()["data"]
    flights = [
        f"- {(flight.get('airline') or {}).get('name') or 'Unknown airline'} "
        f"({flight.get('flight_status') or 'unknown status'})"
        for flight in data[:5]
    ]
    if not flights:
        return "No current flight records found for this route."
    return f"Current status for {trip.departure_iata} to {trip.arrival_iata} (no fare or travel-date check)\n\n" + "\n".join(flights)
