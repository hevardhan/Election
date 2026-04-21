"""Test: Use Selenium for listing + profile pages, requests only for PDF download."""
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

# Step 1: Get listing page via Selenium
print("=== Step 1: Listing page via Selenium ===")
url = 'https://affidavit.eci.gov.in/CandidateCustomFilter?electionType=32-AC-GENERAL-3-60&election=32-AC-GENERAL-3-60&page=1'
driver.get(url)
time.sleep(3)

soup = BeautifulSoup(driver.page_source, 'html.parser')
rows = soup.find_all('tr')
print(f"Rows: {len(rows)}")

# Extract profile URLs
profile_urls = []
candidate_names = []
for row in rows[1:]:
    links = row.find_all('a', href=re.compile('show-profile'))
    name_div = row.find(class_='details-name')
    if links and name_div:
        purl = links[0]['href']
        if purl not in profile_urls:
            profile_urls.append(purl)
            lines = [l.strip() for l in name_div.get_text('\n').split('\n') if l.strip()]
            candidate_names.append(lines[0] if lines else 'unknown')

print(f"Profile URLs: {len(profile_urls)}")
for i, (u, n) in enumerate(zip(profile_urls[:3], candidate_names[:3])):
    print(f"  {i+1}. {n}: {u[:80]}...")

# Step 2: Visit first profile page via Selenium
if profile_urls:
    print(f"\n=== Step 2: Profile page via Selenium ===")
    driver.get(profile_urls[0])
    time.sleep(3)
    
    psoup = BeautifulSoup(driver.page_source, 'html.parser')
    
    pdf_inputs = psoup.find_all('input', id=re.compile('pdfUrl'))
    print(f"pdfUrl inputs: {len(pdf_inputs)}")
    
    if pdf_inputs:
        pdf_val = pdf_inputs[0].get('value', '')
        cand_id = pdf_inputs[0]['id'].replace('pdfUrl', '')
        print(f"Candidate ID: {cand_id}")
        print(f"pdfUrl: {pdf_val[:60]}...")
        
        # Step 3: Download PDF - try via Selenium's cookies + requests
        print(f"\n=== Step 3: Download PDF ===")
        cookies = {c['name']: c['value'] for c in driver.get_cookies()}
        
        s = requests.Session()
        s.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Referer': profile_urls[0],
        })
        for name, value in cookies.items():
            s.cookies.set(name, value)
        
        dl_url = f"https://affidavit.eci.gov.in/affidavit-pdf-download/{pdf_val}"
        r = s.get(dl_url)
        print(f"Requests download status: {r.status_code}")
        print(f"Content-Type: {r.headers.get('Content-Type')}")
        print(f"Size: {len(r.content)} bytes")
        
        if r.status_code == 403:
            # Fallback: use Selenium to navigate to the download URL
            print("\nFallback: trying Selenium for PDF download...")
            
            # Enable download in headless mode
            import json
            params = {
                'cmd': 'Page.setDownloadBehavior',
                'params': {'behavior': 'allow', 'downloadPath': r'd:\Election\affidavits_test'}
            }
            driver.execute_cdp_cmd('Page.setDownloadBehavior', {'behavior': 'allow', 'downloadPath': r'd:\Election\affidavits_test'})
            
            driver.get(dl_url)
            time.sleep(5)
            
            print(f"Current URL after download: {driver.current_url}")
            print(f"Page title: {driver.title}")
            
            # Check if file was downloaded
            import os
            dl_dir = r'd:\Election\affidavits_test'
            files = os.listdir(dl_dir) if os.path.exists(dl_dir) else []
            print(f"Files in download dir: {files}")
        elif r.content[:4] == b'%PDF':
            print("VALID PDF via requests!")
            import os
            os.makedirs(r'd:\Election\affidavits_test', exist_ok=True)
            with open(r'd:\Election\affidavits_test\test_selenium.pdf', 'wb') as f:
                f.write(r.content)
            print("Saved!")

driver.quit()
