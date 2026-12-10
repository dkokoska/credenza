from __future__ import annotations

import math
from typing import List, Tuple

# Curated offline gazetteer of major US cities, national parks, and global destinations.
# Zero network lookups required for Darkroom map & EXIF location tagging.
_OFFLINE_PLACES: List[Tuple[float, float, str]] = [
    # Major US Cities & Regions
    (40.7128, -74.0060, "New York, NY"),
    (34.0522, -118.2437, "Los Angeles, CA"),
    (41.8781, -87.6298, "Chicago, IL"),
    (29.7604, -95.3698, "Houston, TX"),
    (33.4484, -112.0740, "Phoenix, AZ"),
    (39.9526, -75.1652, "Philadelphia, PA"),
    (29.4241, -98.4936, "San Antonio, TX"),
    (32.7157, -117.1611, "San Diego, CA"),
    (32.7767, -96.7970, "Dallas, TX"),
    (37.3382, -121.8863, "San Jose, CA"),
    (30.2672, -97.7431, "Austin, TX"),
    (30.3322, -81.6557, "Jacksonville, FL"),
    (37.7749, -122.4194, "San Francisco, CA"),
    (39.9612, -82.9988, "Columbus, OH"),
    (35.2271, -80.8431, "Charlotte, NC"),
    (39.7684, -86.1581, "Indianapolis, IN"),
    (47.6062, -122.3321, "Seattle, WA"),
    (39.7392, -104.9903, "Denver, CO"),
    (38.9072, -77.0369, "Washington, DC"),
    (42.3601, -71.0589, "Boston, MA"),
    (36.1627, -86.7816, "Nashville, TN"),
    (42.3314, -83.0458, "Detroit, MI"),
    (45.5152, -122.6784, "Portland, OR"),
    (36.1699, -115.1398, "Las Vegas, NV"),
    (35.1495, -90.0490, "Memphis, TN"),
    (38.2527, -85.7585, "Louisville, KY"),
    (39.2904, -76.6122, "Baltimore, MD"),
    (43.0389, -87.9065, "Milwaukee, WI"),
    (35.0844, -106.6504, "Albuquerque, NM"),
    (32.2226, -110.9747, "Tucson, AZ"),
    (38.5816, -121.4944, "Sacramento, CA"),
    (39.0997, -94.5786, "Kansas City, MO"),
    (33.7490, -84.3880, "Atlanta, GA"),
    (25.7617, -80.1918, "Miami, FL"),
    (28.5383, -81.3792, "Orlando, FL"),
    (27.9506, -82.4572, "Tampa, FL"),
    (44.9778, -93.2650, "Minneapolis, MN"),
    (29.9511, -90.0715, "New Orleans, LA"),
    (41.4993, -81.6944, "Cleveland, OH"),
    (40.4406, -79.9959, "Pittsburgh, PA"),
    (39.1031, -84.5120, "Cincinnati, OH"),
    (38.6270, -90.1994, "St. Louis, MO"),
    (40.7608, -111.8910, "Salt Lake City, UT"),
    (35.7796, -78.6382, "Raleigh, NC"),
    (32.7765, -79.9311, "Charleston, SC"),
    (32.0809, -81.0912, "Savannah, GA"),
    (21.3069, -157.8583, "Honolulu, HI"),
    (20.7984, -156.3319, "Maui, HI"),
    (61.2181, -149.9003, "Anchorage, AK"),
    (58.3019, -134.4197, "Juneau, AK"),
    (43.6150, -116.2023, "Boise, ID"),
    (41.2565, -95.9345, "Omaha, NE"),
    (43.0731, -89.4012, "Madison, WI"),
    (42.2808, -83.7430, "Ann Arbor, MI"),
    (42.8864, -78.8784, "Buffalo, NY"),
    (43.1566, -77.6088, "Rochester, NY"),
    (44.4759, -73.2121, "Burlington, VT"),
    (43.6591, -70.2568, "Portland, ME"),
    (41.8240, -71.4128, "Providence, RI"),
    (37.5407, -77.4360, "Richmond, VA"),
    (36.8529, -75.9780, "Virginia Beach, VA"),
    (35.5951, -82.5515, "Asheville, NC"),
    (30.4383, -84.2807, "Tallahassee, FL"),
    (24.5551, -81.7800, "Key West, FL"),
    (36.6002, -121.8947, "Monterey, CA"),
    (34.4208, -119.6982, "Santa Barbara, CA"),
    (33.8303, -116.5453, "Palm Springs, CA"),
    (34.8697, -111.7610, "Sedona, AZ"),
    (35.6870, -105.9378, "Santa Fe, NM"),
    (40.0150, -105.2705, "Boulder, CO"),
    (39.1911, -106.8175, "Aspen, CO"),
    (40.6461, -111.4980, "Park City, UT"),
    (45.6770, -111.0429, "Bozeman, MT"),
    (43.4799, -110.7624, "Jackson Hole, WY"),
    # US National Parks & Iconic Landscapes
    (37.8651, -119.5383, "Yosemite Valley, CA"),
    (36.1069, -112.1129, "Grand Canyon, AZ"),
    (44.4280, -110.5885, "Yellowstone, WY"),
    (37.2982, -113.0263, "Zion National Park, UT"),
    (37.5930, -112.1871, "Bryce Canyon, UT"),
    (38.7331, -109.5925, "Moab / Arches, UT"),
    (48.7596, -113.7870, "Glacier National Park, MT"),
    (44.3386, -68.2733, "Acadia National Park, ME"),
    (47.8021, -123.6044, "Olympic National Park, WA"),
    (46.8523, -121.7603, "Mount Rainier, WA"),
    (36.4864, -118.5658, "Sequoia National Park, CA"),
    (33.8734, -115.9010, "Joshua Tree, CA"),
    (36.5054, -117.0794, "Death Valley, CA"),
    (35.6118, -83.4895, "Great Smoky Mountains, TN"),
    (40.3428, -105.6836, "Rocky Mountain NP, CO"),
    (29.2498, -103.2502, "Big Bend NP, TX"),
    (38.2773, -78.6410, "Shenandoah NP, VA"),
    (39.0968, -120.0324, "Lake Tahoe, CA/NV"),
    (25.2866, -80.8987, "Everglades NP, FL"),
    # Canada, Mexico & Caribbean
    (43.6532, -79.3832, "Toronto, Canada"),
    (49.2827, -123.1207, "Vancouver, Canada"),
    (45.5017, -73.5673, "Montreal, Canada"),
    (46.8139, -71.2080, "Quebec City, Canada"),
    (51.1784, -115.5708, "Banff, Canada"),
    (19.4326, -99.1332, "Mexico City, Mexico"),
    (21.1619, -86.8515, "Cancun, Mexico"),
    (22.8905, -109.9167, "Cabo San Lucas, Mexico"),
    (18.4655, -66.1057, "San Juan, PR"),
    (25.0443, -77.3504, "Nassau, Bahamas"),
    # Europe
    (51.5074, -0.1278, "London, UK"),
    (55.9533, -3.1883, "Edinburgh, UK"),
    (53.3498, -6.2603, "Dublin, Ireland"),
    (48.8566, 2.3522, "Paris, France"),
    (43.7102, 7.2620, "Nice, France"),
    (41.9028, 12.4964, "Rome, Italy"),
    (43.7696, 11.2558, "Florence, Italy"),
    (45.4408, 12.3155, "Venice, Italy"),
    (45.4642, 9.1900, "Milan, Italy"),
    (40.6333, 14.6029, "Amalfi Coast, Italy"),
    (41.3851, 2.1734, "Barcelona, Spain"),
    (40.4168, -3.7038, "Madrid, Spain"),
    (38.7223, -9.1393, "Lisbon, Portugal"),
    (52.3676, 4.9041, "Amsterdam, Netherlands"),
    (52.5200, 13.4050, "Berlin, Germany"),
    (48.1351, 11.5820, "Munich, Germany"),
    (47.3769, 8.5417, "Zurich, Switzerland"),
    (46.6863, 7.8632, "Interlaken, Switzerland"),
    (48.2082, 16.3738, "Vienna, Austria"),
    (50.0755, 14.4378, "Prague, Czechia"),
    (37.9838, 23.7275, "Athens, Greece"),
    (36.3932, 25.4615, "Santorini, Greece"),
    (64.1466, -21.9426, "Reykjavik, Iceland"),
    (59.3293, 18.0686, "Stockholm, Sweden"),
    (55.6761, 12.5683, "Copenhagen, Denmark"),
    (59.9139, 10.7522, "Oslo, Norway"),
    (41.0082, 28.9784, "Istanbul, Turkey"),
    # Asia, Middle East, Oceania & South America
    (35.6762, 139.6503, "Tokyo, Japan"),
    (35.0116, 135.7681, "Kyoto, Japan"),
    (34.6937, 135.5023, "Osaka, Japan"),
    (37.5665, 126.9780, "Seoul, South Korea"),
    (22.3193, 114.1694, "Hong Kong"),
    (25.0330, 121.5654, "Taipei, Taiwan"),
    (1.3521, 103.8198, "Singapore"),
    (13.7563, 100.5018, "Bangkok, Thailand"),
    (-8.4095, 115.1889, "Bali, Indonesia"),
    (25.2048, 55.2708, "Dubai, UAE"),
    (-33.8688, 151.2093, "Sydney, Australia"),
    (-37.8136, 144.9631, "Melbourne, Australia"),
    (-36.8485, 174.7633, "Auckland, New Zealand"),
    (-45.0312, 168.6626, "Queenstown, New Zealand"),
    (-22.9068, -43.1729, "Rio de Janeiro, Brazil"),
    (-34.6037, -58.3816, "Buenos Aires, Argentina"),
    (-13.5319, -71.9675, "Cusco, Peru"),
    (-9.9292, -84.0907, "San Jose, Costa Rica"),
    (10.4806, -66.9036, "Caracas, Venezuela"),
    (30.0444, 31.2357, "Cairo, Egypt"),
    (-33.9249, 18.4241, "Cape Town, South Africa"),
]


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return 2.0 * r * math.asin(min(1.0, math.sqrt(max(0.0, a))))


def reverse_geocode_offline(lat: float, lon: float, max_km: float = 85.0) -> str:
    """Return nearest offline city/park label within max_km, or formatted lat/lon string."""
    best_dist = float("inf")
    best_name = ""
    for plat, plon, pname in _OFFLINE_PLACES:
        d = haversine_km(lat, lon, plat, plon)
        if d < best_dist:
            best_dist = d
            best_name = pname
    if best_name and best_dist <= max_km:
        return best_name
    ns = "N" if lat >= 0 else "S"
    ew = "E" if lon >= 0 else "W"
    return f"{abs(lat):.2f}°{ns}, {abs(lon):.2f}°{ew}"
