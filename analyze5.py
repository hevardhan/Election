from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait, Select
from selenium.webdriver.support import expected_conditions as EC
from bs4 import BeautifulSoup
import time, re

options = Options()
options.add_argument('--headless')
options.add_argument('--disable-gpu')
options.add_argument('--no-sandbox')
options.add_argument('user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36')

driver = webdriver.Chrome(options=options)
driver.get('https://affidavit.eci.gov.in/candidate-affidavit')
time.sleep(3)

Select(driver.find_element(By.ID, 'electionType')).select_by_visible_text('Assembly GEN-BYE-Election-MAR-MAY-2026')
time.sleep(2)
Select(driver.find_element(By.ID, 'election')).select_by_visible_text('AC - GENERAL')
time.sleep(1)
for b in driver.find_elements(By.TAG_NAME, 'button'):
    if 'Filter' in b.text:
        b.click()
        break
time.sleep(5)

# Get 1st profile
rows = driver.find_elements(By.CSS_SELECTOR, 'table tr')
profile_url = None
for row in rows[1:]:
    links = row.find_elements(By.TAG_NAME, 'a')
    if links:
        profile_url = links[0].get_attribute('href')
        break

if profile_url:
    driver.get(profile_url)
    time.sleep(3)
    
    psrc = driver.page_source
    psoup = BeautifulSoup(psrc, 'html.parser')
    
    # Find all hidden inputs
    print("=== Hidden inputs ===")
    for inp in psoup.find_all('input', type='hidden'):
        print(f"  id={inp.get('id')} name={inp.get('name')} value={inp.get('value')}")
    
    # Find all inputs with id containing 'pdfUrl'
    print("\n=== pdfUrl inputs ===")
    for inp in psoup.find_all('input', id=re.compile('pdfUrl')):
        print(f"  id={inp.get('id')} value={inp.get('value')}")
    
    # Also search for pdfUrl in the raw source
    print("\n=== pdfUrl in source ===")
    matches = re.findall(r'id="pdfUrl\d*"\s+value="([^"]*)"', psrc)
    for m in matches:
        print(f"  pdfUrl value: {m}")
    
    # Search for all inputs
    print("\n=== ALL inputs ===")
    for inp in psoup.find_all('input'):
        iid = inp.get('id', '')
        iname = inp.get('name', '')
        ival = inp.get('value', '')
        itype = inp.get('type', '')
        print(f"  id={iid} name={iname} value={ival} type={itype}")
    
    # Check the modal body content
    print("\n=== Modal body full HTML ===")
    modal = psoup.find(id='affidavit')
    if modal:
        print(modal.prettify()[:3000])
    
    # Check meta tags
    print("\n=== Meta csrf ===")
    meta = psoup.find('meta', attrs={'name': 'csrf-token'})
    if meta:
        print(f"  csrf-token: {meta.get('content')}")

    # Now test pagination URL directly
    print("\n\n=== PAGINATION TEST ===")
    pag_url = f"https://affidavit.eci.gov.in/CandidateCustomFilter?electionType=32-AC-GENERAL-3-60&election=32-AC-GENERAL-3-60&page=2"
    driver.get(pag_url)
    time.sleep(3)
    
    print(f"Current URL: {driver.current_url}")
    # Check if we got candidates
    rows2 = driver.find_elements(By.CSS_SELECTOR, 'table tr')
    print(f"Rows on page 2: {len(rows2)}")
    if len(rows2) > 1:
        # Get links from first candidate row
        links2 = rows2[1].find_elements(By.TAG_NAME, 'a')
        if links2:
            print(f"  First candidate link: {links2[0].get_attribute('href')[:100]}")
    
    # Check showing text
    src2 = driver.page_source
    idx = src2.lower().find('showing')
    if idx >= 0:
        print(f"  Showing text: {src2[idx:idx+150]}")
    
    # Test page 3
    pag_url3 = f"https://affidavit.eci.gov.in/CandidateCustomFilter?electionType=32-AC-GENERAL-3-60&election=32-AC-GENERAL-3-60&page=3"
    driver.get(pag_url3)
    time.sleep(3)
    rows3 = driver.find_elements(By.CSS_SELECTOR, 'table tr')
    print(f"\nRows on page 3: {len(rows3)}")
    src3 = driver.page_source
    idx3 = src3.lower().find('showing')
    if idx3 >= 0:
        print(f"  Showing text: {src3[idx3:idx3+150]}")

driver.quit()
