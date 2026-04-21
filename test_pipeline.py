"""Test: full pipeline with fresh URLs from same session."""
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from bs4 import BeautifulSoup
import requests, time, re

options = Options()
options.add_argument('--headless')
options.add_argument('--disable-gpu')
options.add_argument('--no-sandbox')
options.add_argument('user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36')

driver = webdriver.Chrome(options=options)

# Visit the site to get cookies, then also visit a listing page to warm them
driver.get('https://affidavit.eci.gov.in/candidate-affidavit')
time.sleep(3)
driver.get('https://affidavit.eci.gov.in/CandidateCustomFilter?electionType=32-AC-GENERAL-3-60&election=32-AC-GENERAL-3-60&page=1')
time.sleep(3)

cookies = {c['name']: c['value'] for c in driver.get_cookies()}
driver.quit()

# Build requests session
s = requests.Session()
s.headers.update({
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
    'Accept-Language': 'en-US,en;q=0.5',
    'Referer': 'https://affidavit.eci.gov.in/candidate-affidavit',
    'Connection': 'keep-alive',
})
for name, value in cookies.items():
    s.cookies.set(name, value)

# Step 1: Fetch listing page with requests
print("=== Step 1: Listing page ===")
r = s.get('https://affidavit.eci.gov.in/CandidateCustomFilter?electionType=32-AC-GENERAL-3-60&election=32-AC-GENERAL-3-60&page=1')
print(f"Status: {r.status_code}")

soup = BeautifulSoup(r.text, 'html.parser')
rows = soup.find_all('tr')

# Extract fresh profile URLs
profile_urls = []
for row in rows[1:]:
    links = row.find_all('a', href=re.compile('show-profile'))
    if links:
        url = links[0]['href']
        if url not in profile_urls:
            profile_urls.append(url)

print(f"Fresh profile URLs: {len(profile_urls)}")

# Step 2: Fetch the FIRST fresh profile page
if profile_urls:
    print(f"\n=== Step 2: Profile page ===")
    print(f"URL: {profile_urls[0][:100]}...")
    r2 = s.get(profile_urls[0])
    print(f"Status: {r2.status_code}")

    if r2.status_code == 200:
        psoup = BeautifulSoup(r2.text, 'html.parser')
        
        # Get candidate name
        for h in psoup.find_all(['h3', 'h4']):
            print(f"  {h.name}: {h.get_text(strip=True)}")
        
        # Get pdfUrl
        pdf_inputs = psoup.find_all('input', id=re.compile('pdfUrl'))
        print(f"\n  pdfUrl inputs: {len(pdf_inputs)}")
        
        if pdf_inputs:
            pdf_val = pdf_inputs[0].get('value', '')
            cand_id = pdf_inputs[0]['id'].replace('pdfUrl', '')
            print(f"  Candidate ID: {cand_id}")
            print(f"  pdfUrl: {pdf_val[:60]}...")
            
            # Step 3: Download the PDF
            print(f"\n=== Step 3: Download PDF ===")
            dl_url = f"https://affidavit.eci.gov.in/affidavit-pdf-download/{pdf_val}"
            r3 = s.get(dl_url)
            print(f"Status: {r3.status_code}")
            print(f"Content-Type: {r3.headers.get('Content-Type')}")
            print(f"Size: {len(r3.content)} bytes")
            
            if r3.content[:4] == b'%PDF':
                print("VALID PDF!")
                with open('d:/Election/affidavits_test/test.pdf', 'wb') as f:
                    f.write(r3.content)
                print("Saved to affidavits_test/test.pdf")
            else:
                print(f"First bytes: {r3.content[:200]}")
    else:
        print(f"Response body: {r2.text[:500]}")

# Step 4: Test page 2 of listings
print(f"\n=== Step 4: Page 2 ===")
r4 = s.get('https://affidavit.eci.gov.in/CandidateCustomFilter?electionType=32-AC-GENERAL-3-60&election=32-AC-GENERAL-3-60&page=2')
print(f"Status: {r4.status_code}")
soup4 = BeautifulSoup(r4.text, 'html.parser')
rows4 = soup4.find_all('tr')
print(f"Rows: {len(rows4)}")

# Check the "Showing" text for total pages
showing = re.search(r'Showing.*?(\d+).*?to.*?(\d+)', r4.text, re.DOTALL)
if showing:
    print(f"Showing: {showing.group(1)} to {showing.group(2)}")
