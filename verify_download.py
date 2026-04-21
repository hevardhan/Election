"""Quick test: verify we can download the PDF via requests using Selenium cookies."""
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait, Select
from selenium.webdriver.support import expected_conditions as EC
from bs4 import BeautifulSoup
import requests, time, re

options = Options()
options.add_argument('--headless')
options.add_argument('--disable-gpu')
options.add_argument('--no-sandbox')
options.add_argument('user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36')

driver = webdriver.Chrome(options=options)
driver.get('https://affidavit.eci.gov.in/candidate-affidavit')
time.sleep(3)

# Get cookies from Selenium
cookies = driver.get_cookies()
print("=== Selenium cookies ===")
for c in cookies:
    print(f"  {c['name']}={c['value'][:50]}...")

# Transfer cookies to requests session
session = requests.Session()
session.headers['User-Agent'] = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
for c in cookies:
    session.cookies.set(c['name'], c['value'])

# Test: can we fetch a listing page with requests?
url = 'https://affidavit.eci.gov.in/CandidateCustomFilter?electionType=32-AC-GENERAL-3-60&election=32-AC-GENERAL-3-60&page=1'
r = session.get(url)
print(f"\nListing page status: {r.status_code}")
print(f"Has 'show-profile' in response: {'show-profile' in r.text}")

# Extract candidate info from listing page
soup = BeautifulSoup(r.text, 'html.parser')
rows = soup.find_all('tr')
print(f"Table rows: {len(rows)}")

# Get first profile URL
profile_links = []
for row in rows:
    for a in row.find_all('a', href=re.compile('show-profile')):
        profile_links.append(a['href'])

print(f"Profile links found: {len(profile_links)}")
if profile_links:
    print(f"  First: {profile_links[0][:100]}...")

# Now fetch a profile page with requests
if profile_links:
    r2 = session.get(profile_links[0])
    print(f"\nProfile page status: {r2.status_code}")
    
    psoup = BeautifulSoup(r2.text, 'html.parser')
    
    # Get candidate name from page
    # Look for h2/h3/h4 with candidate name
    for tag in ['h1', 'h2', 'h3', 'h4', 'h5']:
        for h in psoup.find_all(tag):
            text = h.get_text(strip=True)
            if text and len(text) > 2:
                print(f"  {tag}: {text}")
    
    # Get hidden fields
    pdf_input = psoup.find('input', id=re.compile('pdfUrl'))
    if pdf_input:
        pdf_url_val = pdf_input.get('value', '')
        cand_id = pdf_input.get('id', '').replace('pdfUrl', '')
        print(f"\n  Candidate ID: {cand_id}")
        print(f"  pdfUrl value: {pdf_url_val[:80]}...")
        
        # Try downloading the PDF
        download_url = f"https://affidavit.eci.gov.in/affidavit-pdf-download/{pdf_url_val}"
        print(f"\n  Attempting download from: {download_url[:100]}...")
        
        r3 = session.get(download_url, allow_redirects=True)
        print(f"  Download status: {r3.status_code}")
        print(f"  Content-Type: {r3.headers.get('Content-Type', 'N/A')}")
        print(f"  Content-Length: {len(r3.content)} bytes")
        print(f"  Content-Disposition: {r3.headers.get('Content-Disposition', 'N/A')}")
        
        # Check if it's actually a PDF
        if r3.content[:4] == b'%PDF':
            print("  ✓ IT'S A VALID PDF!")
            with open('test_download.pdf', 'wb') as f:
                f.write(r3.content)
            print("  Saved as test_download.pdf")
        else:
            print(f"  First bytes: {r3.content[:100]}")

    # Also check: does profile page have candidate name in details-name div?
    details = psoup.find(class_='details-name')
    if details:
        print(f"\n  details-name: {details.get_text(strip=True)[:200]}")

    # Check how many pdfUrl inputs there are (some candidates have 2 affidavits)
    all_pdf_inputs = psoup.find_all('input', id=re.compile('pdfUrl'))
    print(f"\n  Number of pdfUrl inputs: {len(all_pdf_inputs)}")
    for inp in all_pdf_inputs:
        print(f"    id={inp.get('id')} value={inp.get('value', '')[:50]}...")

# Also extract candidate name + details from listing page row
print("\n\n=== Extracting candidate info from listing page ===")
for row in rows[1:3]:  # First 2 candidate rows
    # Name is usually in details-name div
    name_div = row.find(class_='details-name')
    if name_div:
        text = name_div.get_text('\n', strip=True)
        print(f"  Candidate details:\n    {text[:300]}")
    
    links = row.find_all('a', href=re.compile('show-profile'))
    if links:
        print(f"  Profile URL: {links[0]['href'][:80]}...")
    print()

driver.quit()
