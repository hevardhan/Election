"""Test: compare request headers between Selenium and requests to debug 403."""
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
import requests, time, json

options = Options()
options.add_argument('--headless')
options.add_argument('--disable-gpu')
options.add_argument('--no-sandbox')
options.add_argument('user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36')
options.set_capability('goog:loggingPrefs', {'performance': 'ALL'})

driver = webdriver.Chrome(options=options)
driver.get('https://affidavit.eci.gov.in/candidate-affidavit')
time.sleep(3)

# Get all cookies
cookies = {c['name']: c['value'] for c in driver.get_cookies()}
print("Cookies:", list(cookies.keys()))

# Now fetch a listing page with Selenium (this works)
url = 'https://affidavit.eci.gov.in/CandidateCustomFilter?electionType=32-AC-GENERAL-3-60&election=32-AC-GENERAL-3-60&page=1'
driver.get(url)
time.sleep(3)
print("\nSelenium page title:", driver.title)
print("Selenium has show-profile:", 'show-profile' in driver.page_source)

# Get the cookies AFTER visiting the listing page (they may have changed)
cookies_after = {c['name']: c['value'] for c in driver.get_cookies()}
print("\nCookies after listing page:", list(cookies_after.keys()))

# Now try with requests using the UPDATED cookies
s = requests.Session()
s.headers.update({
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8',
    'Accept-Language': 'en-US,en;q=0.5',
    'Accept-Encoding': 'gzip, deflate, br',
    'Referer': 'https://affidavit.eci.gov.in/candidate-affidavit',
    'Connection': 'keep-alive',
    'Sec-Fetch-Dest': 'document',
    'Sec-Fetch-Mode': 'navigate',
    'Sec-Fetch-Site': 'same-origin',
    'Sec-Fetch-User': '?1',
    'Upgrade-Insecure-Requests': '1',
})
for name, value in cookies_after.items():
    s.cookies.set(name, value)

r = s.get(url)
print(f"\nRequests status: {r.status_code}")
print(f"Requests has show-profile: {'show-profile' in r.text}")

# Try also a profile page with requests
profile_url = 'https://affidavit.eci.gov.in/show-profile/eyJpdiI6ImNwYUgzeis4THhTVVpPSEI5bUFpQkE9PSIsInZhbHVlIjoiWmwydi94SHNoamRFNndMUVNqY1hKUT09IiwibWFjIjoiMjViOGI3ZGJjM2Q2YTNiYTk3OGEzNTU2OGY3NDVjMDY2MjI5ZDg5NjQ3MTJmMjllNjg1MWI5MDU5MmRkOGU3ZCIsInRhZyI6IiJ9/eyJpdiI6IitLYTAxdEVxZVhMOGtuaDlFQXRaeVE9PSIsInZhbHVlIjoiK09Cb254bHU3SjdaRnE5bFdNZ3JPdz09IiwibWFjIjoiMWRjZTc1YjFjNGRhYjFjNzBmYjNjZTMwYjE2MjZlMmUxZGE4ZWM0ZjYzNjc3ZTA2Y2Q3Mzk0OWIzYmQzMWY0ZSIsInRhZyI6IiJ9/eyJpdiI6IjRoZFF3NisrVHlBZmhmSUIwWkxQTnc9PSIsInZhbHVlIjoiQkMrbmxJMjRVMEtOd3dqdmdZNFNBUT09IiwibWFjIjoiMjUxNDhmYjkwODI5M2FjYTczNDJmODMyZmFkNDNiOTdiYjI1NTg2MWU3YjcwOWVlY2UwNTRmN2I2MDE2ODhiYSIsInRhZyI6IiJ9/eyJpdiI6IjRtSm1qQnFoSW5iQ2J3NnZFaU1DZ1E9PSIsInZhbHVlIjoiZkEvSGcvdDdzZnZid014YXBHc0trdz09IiwibWFjIjoiNDcwMmVlZDlkM2M3ZGM2ZDlkZjA4YTEyNzE1Y2Y5YjY2MWRjNGQxNjkyYmRlNjNlOTNlZTg1ZGIyOGU3OGNiMSIsInRhZyI6IiJ9/eyJpdiI6ImpDMUprNjR6T1IrNHFhTjBsaVJmMUE9PSIsInZhbHVlIjoiM05La29VYWRLUUR3b0hKZkRsNDJ5Zz09IiwibWFjIjoiMjdlODU0YjNhZWRhN2M3MjZlNTcyMGVhM2JhY2M5ZjhhZDE3MjgyMjlkNzkzNjUyZmVhNGRhOWVlNmE3ZjE1MCIsInRhZyI6IiJ9'
r2 = s.get(profile_url)
print(f"\nProfile status: {r2.status_code}")
print(f"Profile has pdfUrl: {'pdfUrl' in r2.text}")

driver.quit()
