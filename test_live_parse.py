"""Quick live test to verify state parsing on the real ECI page."""
import requests
from main import extract_listing_candidates

url = ("https://affidavit.eci.gov.in/CandidateCustomFilter"
       "?electionType=32-AC-GENERAL-3-60&election=32-AC-GENERAL-3-60&page=1")
headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
r = requests.get(url, headers=headers, timeout=30)

candidates = extract_listing_candidates(r.text, "AC-GENERAL", "32-AC-GENERAL-3-60", 1)
print(f"Extracted {len(candidates)} candidates from page 1")
for c in candidates[:5]:
    print(f"  Name:  {c['name']}")
    print(f"  State: {repr(c['state'])}")
    print(f"  Const: {repr(c['constituency'])}")
    print(f"  Details: {repr(c['details'][:80])}")
    print()
