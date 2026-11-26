"""U.S. location eligibility from a posting's own location fields (deterministic facts, no model).

``us_eligibility(location, extra)`` returns one of:

* ``us``: the location names a U.S. place (a state, a state abbreviation after a comma, a major U.S.
  city, or "United States"/"USA"/"US"). Multi-location postings count if any listed place is in the U.S.
* ``us_remote``: remote and explicitly open to U.S. applicants ("Remote - US", "Remote, United States",
  "US Remote", or a remote posting whose structured country is US).
* ``non_us``: only non-U.S. places are named (for example "London, UK", "Remote - Canada").
* ``unknown``: nothing decides it ("Remote", "Hybrid", empty). Unknown is shown to the user as unknown;
  it is never silently treated as U.S.

This is a product filter on the search (U.S. roles only), applied the same way to every posting. It
does not judge fit, and the Scout still chooses what to search and read.
"""

from __future__ import annotations

import re
from typing import Any

US_STATES = {
    "alabama", "alaska", "arizona", "arkansas", "california", "colorado", "connecticut", "delaware", "florida",
    "georgia", "hawaii", "idaho", "illinois", "indiana", "iowa", "kansas", "kentucky", "louisiana", "maine",
    "maryland", "massachusetts", "michigan", "minnesota", "mississippi", "missouri", "montana", "nebraska",
    "nevada", "new hampshire", "new jersey", "new mexico", "new york", "north carolina", "north dakota", "ohio",
    "oklahoma", "oregon", "pennsylvania", "rhode island", "south carolina", "south dakota", "tennessee", "texas",
    "utah", "vermont", "virginia", "washington", "west virginia", "wisconsin", "wyoming", "district of columbia",
}
US_ABBREV = {
    "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "FL", "GA", "HI", "ID", "IL", "IN", "IA", "KS", "KY", "LA", "ME",
    "MD", "MA", "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH", "NJ", "NM", "NY", "NC", "ND", "OH", "OK", "OR", "PA",
    "RI", "SC", "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV", "WI", "WY", "DC",
}
US_CITIES = {
    "new york city", "nyc", "san francisco", "los angeles", "chicago", "seattle", "boston", "austin", "denver",
    "atlanta", "dallas", "houston", "miami", "phoenix", "philadelphia", "columbus", "detroit", "minneapolis",
    "nashville", "portland", "san diego", "san jose", "salt lake city", "pittsburgh", "charlotte", "raleigh",
    "kansas city", "st. louis", "indianapolis", "baltimore", "washington, d.c.", "washington dc", "oakland",
    "palo alto", "mountain view", "menlo park", "sunnyvale", "brooklyn", "jersey city", "cincinnati", "cleveland",
}
US_WORDS = re.compile(r"\b(united states|u\.s\.a?\.?|usa|us|america|amer)\b", re.IGNORECASE)
NON_US = {
    "canada", "toronto", "vancouver", "montreal", "ottawa", "calgary", "mexico", "guadalajara", "monterrey",
    "united kingdom", "uk", "england", "london", "manchester", "edinburgh", "scotland", "ireland", "dublin",
    "germany", "berlin", "munich", "hamburg", "france", "paris", "spain", "madrid", "barcelona", "portugal",
    "lisbon", "porto", "netherlands", "amsterdam", "rotterdam", "belgium", "brussels", "poland", "warsaw",
    "krakow", "romania", "bucharest", "italy", "milan", "rome", "sweden", "stockholm", "denmark", "copenhagen",
    "norway", "oslo", "finland", "switzerland", "zurich", "austria", "vienna", "india", "bengaluru", "bangalore",
    "hyderabad", "mumbai", "pune", "delhi", "chennai", "singapore", "japan", "tokyo", "china", "shanghai",
    "beijing", "shenzhen", "hong kong", "taiwan", "taipei", "korea", "seoul", "australia", "sydney", "melbourne",
    "new zealand", "brazil", "são paulo", "sao paulo", "argentina", "buenos aires", "colombia", "bogota", "chile",
    "philippines", "manila", "vietnam", "israel", "tel aviv", "uae", "dubai", "south africa", "emea", "apac",
    "latam", "europe", "thailand", "bangkok", "indonesia", "jakarta", "malaysia", "kuala lumpur", "gurugram",
    "gurgaon", "noida", "ho chi minh", "hanoi", "guangzhou", "xiamen", "ningbo", "qingdao", "cambodia",
    "bangladesh", "pakistan", "sri lanka", "turkey", "istanbul", "egypt", "kenya", "nigeria", "peru", "lima",
    "costa rica", "ontario", "quebec", "british columbia", "alberta", "manitoba", "nova scotia", "puerto rico",
}


def _has_us(text: str) -> bool:
    low = text.casefold()
    if US_WORDS.search(text):
        return True
    if any(re.search(rf"\b{re.escape(s)}\b", low) for s in US_STATES | US_CITIES):
        return True
    # "Columbus, OH", "Remote - AZ", "Remote - CO; Remote - GA", "(NY)"
    return any(m in US_ABBREV for m in re.findall(r"(?:^|[,;/(]|\s[-–]\s?)\s*([A-Z]{2})(?=$|[\s,;)/])", text))


def _has_non_us(text: str) -> bool:
    low = text.casefold()
    return any(re.search(rf"(?<![a-z]){re.escape(w)}(?![a-z])", low) for w in NON_US)


def us_eligibility(location: str | None, extra: dict[str, Any] | None = None) -> str:
    text = (location or "").strip()
    extra = extra or {}
    country = str(extra.get("country") or "").upper()
    remote = bool(re.search(r"\bremote\b", text, re.IGNORECASE)) or str(extra.get("workplaceType") or "").lower() == "remote"
    if _has_us(text) or country == "US":
        # "Remote - US" style and remote postings with a US country are explicitly open to U.S. applicants
        return "us_remote" if remote else "us"
    if (text and _has_non_us(text)) or (country and country != "US"):
        return "non_us"
    return "unknown"


LABELS = {
    "us": "U.S. location",
    "us_remote": "Remote, open to U.S. applicants",
    "unknown": "Location eligibility unknown (check the posting)",
    "non_us": "Outside the U.S.",
}
