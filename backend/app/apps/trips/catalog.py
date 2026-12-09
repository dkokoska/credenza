from typing import Any, Dict, List, Optional
from urllib.parse import quote_plus


US_CITIES: List[Dict[str, Any]] = [
    {
        "city": "New York",
        "state": "NY",
        "lat": 40.7128,
        "lon": -74.0060,
        "airport": "JFK",
        "timezone": "America/New_York",
        "mlb_teams": [
            {"team_id": 147, "name": "New York Yankees", "stadium": "Yankee Stadium", "lat": 40.8296, "lon": -73.9262},
            {"team_id": 121, "name": "New York Mets", "stadium": "Citi Field", "lat": 40.7571, "lon": -73.8458},
        ],
    },
    {
        "city": "Chicago",
        "state": "IL",
        "lat": 41.8781,
        "lon": -87.6298,
        "airport": "ORD",
        "timezone": "America/Chicago",
        "mlb_teams": [
            {"team_id": 112, "name": "Chicago Cubs", "stadium": "Wrigley Field", "lat": 41.9484, "lon": -87.6553},
            {"team_id": 145, "name": "Chicago White Sox", "stadium": "Rate Field", "lat": 41.8299, "lon": -87.6338},
        ],
    },
    {
        "city": "Boston",
        "state": "MA",
        "lat": 42.3601,
        "lon": -71.0589,
        "airport": "BOS",
        "timezone": "America/New_York",
        "mlb_teams": [
            {"team_id": 111, "name": "Boston Red Sox", "stadium": "Fenway Park", "lat": 42.3467, "lon": -71.0972},
        ],
    },
    {
        "city": "Washington",
        "state": "DC",
        "lat": 38.9072,
        "lon": -77.0369,
        "airport": "DCA",
        "timezone": "America/New_York",
        "mlb_teams": [
            {"team_id": 120, "name": "Washington Nationals", "stadium": "Nationals Park", "lat": 38.8730, "lon": -77.0074},
        ],
    },
    {
        "city": "Philadelphia",
        "state": "PA",
        "lat": 39.9526,
        "lon": -75.1652,
        "airport": "PHL",
        "timezone": "America/New_York",
        "mlb_teams": [
            {"team_id": 143, "name": "Philadelphia Phillies", "stadium": "Citizens Bank Park", "lat": 39.9061, "lon": -75.1665},
        ],
    },
    {
        "city": "Pittsburgh",
        "state": "PA",
        "lat": 40.4406,
        "lon": -79.9959,
        "airport": "PIT",
        "timezone": "America/New_York",
        "mlb_teams": [
            {"team_id": 134, "name": "Pittsburgh Pirates", "stadium": "PNC Park", "lat": 40.4469, "lon": -80.0057},
        ],
    },
    {
        "city": "Baltimore",
        "state": "MD",
        "lat": 39.2904,
        "lon": -76.6122,
        "airport": "BWI",
        "timezone": "America/New_York",
        "mlb_teams": [
            {"team_id": 110, "name": "Baltimore Orioles", "stadium": "Oriole Park at Camden Yards", "lat": 39.2838, "lon": -76.6217},
        ],
    },
    {
        "city": "Atlanta",
        "state": "GA",
        "lat": 33.7490,
        "lon": -84.3880,
        "airport": "ATL",
        "timezone": "America/New_York",
        "mlb_teams": [
            {"team_id": 144, "name": "Atlanta Braves", "stadium": "Truist Park", "lat": 33.8907, "lon": -84.4677},
        ],
    },
    {
        "city": "Miami",
        "state": "FL",
        "lat": 25.7617,
        "lon": -80.1918,
        "airport": "MIA",
        "timezone": "America/New_York",
        "mlb_teams": [
            {"team_id": 146, "name": "Miami Marlins", "stadium": "loanDepot park", "lat": 25.7781, "lon": -80.2197},
        ],
    },
    {
        "city": "Tampa",
        "state": "FL",
        "lat": 27.9506,
        "lon": -82.4572,
        "airport": "TPA",
        "timezone": "America/New_York",
        "mlb_teams": [
            {"team_id": 139, "name": "Tampa Bay Rays", "stadium": "Tropicana Field", "lat": 27.7682, "lon": -82.6534},
        ],
    },
    {
        "city": "Los Angeles",
        "state": "CA",
        "lat": 34.0522,
        "lon": -118.2437,
        "airport": "LAX",
        "timezone": "America/Los_Angeles",
        "mlb_teams": [
            {"team_id": 119, "name": "Los Angeles Dodgers", "stadium": "Dodger Stadium", "lat": 34.0739, "lon": -118.2400},
            {"team_id": 108, "name": "Los Angeles Angels", "stadium": "Angel Stadium", "lat": 33.8003, "lon": -117.8827},
        ],
    },
    {
        "city": "San Diego",
        "state": "CA",
        "lat": 32.7157,
        "lon": -117.1611,
        "airport": "SAN",
        "timezone": "America/Los_Angeles",
        "mlb_teams": [
            {"team_id": 135, "name": "San Diego Padres", "stadium": "Petco Park", "lat": 32.7076, "lon": -117.1570},
        ],
    },
    {
        "city": "San Francisco",
        "state": "CA",
        "lat": 37.7749,
        "lon": -122.4194,
        "airport": "SFO",
        "timezone": "America/Los_Angeles",
        "mlb_teams": [
            {"team_id": 137, "name": "San Francisco Giants", "stadium": "Oracle Park", "lat": 37.7786, "lon": -122.3893},
        ],
    },
    {
        "city": "Seattle",
        "state": "WA",
        "lat": 47.6062,
        "lon": -122.3321,
        "airport": "SEA",
        "timezone": "America/Los_Angeles",
        "mlb_teams": [
            {"team_id": 136, "name": "Seattle Mariners", "stadium": "T-Mobile Park", "lat": 47.5914, "lon": -122.3325},
        ],
    },
    {
        "city": "Denver",
        "state": "CO",
        "lat": 39.7392,
        "lon": -104.9903,
        "airport": "DEN",
        "timezone": "America/Denver",
        "mlb_teams": [
            {"team_id": 115, "name": "Colorado Rockies", "stadium": "Coors Field", "lat": 39.7559, "lon": -104.9942},
        ],
    },
    {
        "city": "Phoenix",
        "state": "AZ",
        "lat": 33.4484,
        "lon": -112.0740,
        "airport": "PHX",
        "timezone": "America/Phoenix",
        "mlb_teams": [
            {"team_id": 109, "name": "Arizona Diamondbacks", "stadium": "Chase Field", "lat": 33.4453, "lon": -112.0667},
        ],
    },
    {
        "city": "Dallas",
        "state": "TX",
        "lat": 32.7767,
        "lon": -96.7970,
        "airport": "DFW",
        "timezone": "America/Chicago",
        "mlb_teams": [
            {"team_id": 140, "name": "Texas Rangers", "stadium": "Globe Life Field", "lat": 32.7473, "lon": -97.0842},
        ],
    },
    {
        "city": "Houston",
        "state": "TX",
        "lat": 29.7604,
        "lon": -95.3698,
        "airport": "IAH",
        "timezone": "America/Chicago",
        "mlb_teams": [
            {"team_id": 117, "name": "Houston Astros", "stadium": "Daikin Park", "lat": 29.7573, "lon": -95.3555},
        ],
    },
    {
        "city": "Minneapolis",
        "state": "MN",
        "lat": 44.9778,
        "lon": -93.2650,
        "airport": "MSP",
        "timezone": "America/Chicago",
        "mlb_teams": [
            {"team_id": 142, "name": "Minnesota Twins", "stadium": "Target Field", "lat": 44.9817, "lon": -93.2776},
        ],
    },
    {
        "city": "St. Louis",
        "state": "MO",
        "lat": 38.6270,
        "lon": -90.1994,
        "airport": "STL",
        "timezone": "America/Chicago",
        "mlb_teams": [
            {"team_id": 138, "name": "St. Louis Cardinals", "stadium": "Busch Stadium", "lat": 38.6226, "lon": -90.1928},
        ],
    },
    {
        "city": "Kansas City",
        "state": "MO",
        "lat": 39.0997,
        "lon": -94.5786,
        "airport": "MCI",
        "timezone": "America/Chicago",
        "mlb_teams": [
            {"team_id": 118, "name": "Kansas City Royals", "stadium": "Kauffman Stadium", "lat": 39.0517, "lon": -94.4803},
        ],
    },
    {
        "city": "Cleveland",
        "state": "OH",
        "lat": 41.4993,
        "lon": -81.6944,
        "airport": "CLE",
        "timezone": "America/New_York",
        "mlb_teams": [
            {"team_id": 114, "name": "Cleveland Guardians", "stadium": "Progressive Field", "lat": 41.4962, "lon": -81.6852},
        ],
    },
    {
        "city": "Cincinnati",
        "state": "OH",
        "lat": 39.1031,
        "lon": -84.5120,
        "airport": "CVG",
        "timezone": "America/New_York",
        "mlb_teams": [
            {"team_id": 113, "name": "Cincinnati Reds", "stadium": "Great American Ball Park", "lat": 39.0979, "lon": -84.5082},
        ],
    },
    {
        "city": "Detroit",
        "state": "MI",
        "lat": 42.3314,
        "lon": -83.0458,
        "airport": "DTW",
        "timezone": "America/New_York",
        "mlb_teams": [
            {"team_id": 116, "name": "Detroit Tigers", "stadium": "Comerica Park", "lat": 42.3390, "lon": -83.0485},
        ],
    },
    {
        "city": "Milwaukee",
        "state": "WI",
        "lat": 43.0389,
        "lon": -87.9065,
        "airport": "MKE",
        "timezone": "America/Chicago",
        "mlb_teams": [
            {"team_id": 158, "name": "Milwaukee Brewers", "stadium": "American Family Field", "lat": 43.0280, "lon": -87.9712},
        ],
    },
    {
        "city": "Sacramento",
        "state": "CA",
        "lat": 38.5816,
        "lon": -121.4944,
        "airport": "SMF",
        "timezone": "America/Los_Angeles",
        "mlb_teams": [
            {"team_id": 133, "name": "Athletics", "stadium": "Sutter Health Park", "lat": 38.5804, "lon": -121.5138},
        ],
    },
    {
        "city": "Nashville",
        "state": "TN",
        "lat": 36.1627,
        "lon": -86.7816,
        "airport": "BNA",
        "timezone": "America/Chicago",
        "mlb_teams": [],
    },
    {
        "city": "New Orleans",
        "state": "LA",
        "lat": 29.9511,
        "lon": -90.0715,
        "airport": "MSY",
        "timezone": "America/Chicago",
        "mlb_teams": [],
    },
    {
        "city": "Austin",
        "state": "TX",
        "lat": 30.2672,
        "lon": -97.7431,
        "airport": "AUS",
        "timezone": "America/Chicago",
        "mlb_teams": [],
    },
    {
        "city": "Las Vegas",
        "state": "NV",
        "lat": 36.1699,
        "lon": -115.1398,
        "airport": "LAS",
        "timezone": "America/Los_Angeles",
        "mlb_teams": [],
    },
    {
        "city": "Indianapolis",
        "state": "IN",
        "lat": 39.7684,
        "lon": -86.1581,
        "airport": "IND",
        "timezone": "America/Indiana/Indianapolis",
        "mlb_teams": [],
    },
    {
        "city": "Louisville",
        "state": "KY",
        "lat": 38.2527,
        "lon": -85.7585,
        "airport": "SDF",
        "timezone": "America/New_York",
        "mlb_teams": [],
    },
    {
        "city": "Columbus",
        "state": "OH",
        "lat": 39.9612,
        "lon": -82.9988,
        "airport": "CMH",
        "timezone": "America/New_York",
        "mlb_teams": [],
    },
    {
        "city": "Charlotte",
        "state": "NC",
        "lat": 35.2271,
        "lon": -80.8431,
        "airport": "CLT",
        "timezone": "America/New_York",
        "mlb_teams": [],
    },
    {
        "city": "Memphis",
        "state": "TN",
        "lat": 35.1495,
        "lon": -90.0490,
        "airport": "MEM",
        "timezone": "America/Chicago",
        "mlb_teams": [],
    },
    {
        "city": "Omaha",
        "state": "NE",
        "lat": 41.2565,
        "lon": -95.9345,
        "airport": "OMA",
        "timezone": "America/Chicago",
        "mlb_teams": [],
    },
    {
        "city": "Orlando",
        "state": "FL",
        "lat": 28.5383,
        "lon": -81.3792,
        "airport": "MCO",
        "timezone": "America/New_York",
        "mlb_teams": [],
    },
    {
        "city": "Portland",
        "state": "OR",
        "lat": 45.5152,
        "lon": -122.6784,
        "airport": "PDX",
        "timezone": "America/Los_Angeles",
        "mlb_teams": [],
    },
    {
        "city": "Salt Lake City",
        "state": "UT",
        "lat": 40.7608,
        "lon": -111.8910,
        "airport": "SLC",
        "timezone": "America/Denver",
        "mlb_teams": [],
    },
    {
        "city": "Raleigh",
        "state": "NC",
        "lat": 35.7796,
        "lon": -78.6382,
        "airport": "RDU",
        "timezone": "America/New_York",
        "mlb_teams": [],
    },
]

_TEAM_CITY_INDEX: Dict[int, Dict[str, Any]] = {}
for _c in US_CITIES:
    for _t in _c["mlb_teams"]:
        _TEAM_CITY_INDEX[int(_t["team_id"])] = {
            "city": _c["city"],
            "state": _c["state"],
            "stadium": _t["stadium"],
            "lat": _t["lat"],
            "lon": _t["lon"],
        }


def lookup_us_city(query: str) -> Optional[Dict[str, Any]]:
    q = " ".join((query or "").strip().lower().split())
    if not q:
        return None
    q_city = q.split(",")[0].strip()
    for entry in US_CITIES:
        c_low = entry["city"].lower()
        st_low = entry["state"].lower()
        full_low = f"{c_low}, {st_low}"
        full_space = f"{c_low} {st_low}"
        if q in (c_low, full_low, full_space, entry["airport"].lower()) or q_city == c_low:
            return entry
    # Prefix / alias checks
    aliases = {"nyc": "New York", "dc": "Washington", "washington dc": "Washington", "sf": "San Francisco", "la": "Los Angeles", "nola": "New Orleans", "vegas": "Las Vegas"}
    if q_city in aliases:
        return lookup_us_city(aliases[q_city])
    for entry in US_CITIES:
        if entry["city"].lower() in q_city:
            return entry
    return None


def get_team_city_meta(team_id: int) -> Optional[Dict[str, Any]]:
    return _TEAM_CITY_INDEX.get(int(team_id))


def build_travel_links(
    home_city: str,
    home_airport: str,
    dest_city: str,
    dest_state: str,
    dest_airport: str,
    start_date: str,
    end_date: str,
) -> Dict[str, str]:
    dest_label = f"{dest_city}, {dest_state}".strip(", ")
    orig = quote_plus(home_airport or home_city or "")
    dst = quote_plus(dest_airport or dest_label)
    flights_q = (
        f"Flights from {home_airport or home_city} to {dest_airport or dest_label} on {start_date} returning {end_date}"
        if (home_airport or home_city)
        else f"Flights to {dest_airport or dest_label} {start_date} to {end_date}"
    )
    hotels_q = quote_plus(f"Hotels in {dest_label}")
    maps_dir = (
        f"https://www.google.com/maps/dir/?api=1&origin={quote_plus(home_city)}&destination={quote_plus(dest_label)}&travelmode=driving"
        if home_city
        else f"https://www.google.com/maps/search/?api=1&query={quote_plus(dest_label)}"
    )
    return {
        "google_flights": f"https://www.google.com/travel/flights?q={quote_plus(flights_q)}&curr=USD",
        "google_hotels": f"https://www.google.com/travel/hotels?q={hotels_q}&checkin={start_date}&checkout={end_date}",
        "google_maps_drive": maps_dir,
        "airbnb": f"https://www.airbnb.com/s/{dst}/homes?checkin={start_date}&checkout={end_date}",
        "rome2rio": f"https://www.rome2rio.com/map/{orig}/{quote_plus(dest_label)}" if orig else f"https://www.rome2rio.com/map/{quote_plus(dest_label)}",
    }


def build_ticket_links(query: str) -> Dict[str, str]:
    clean = " ".join((query or "").strip().split())
    if not clean:
        clean = "US live events"
    q = quote_plus(clean)
    return {
        "seatgeek": f"https://seatgeek.com/search?search={q}",
        "stubhub": f"https://www.stubhub.com/secure/search?q={q}",
    }
