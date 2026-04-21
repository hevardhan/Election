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

# Go to the main page to get the JS files
driver.get('https://affidavit.eci.gov.in/candidate-affidavit')
time.sleep(3)

# Get all JS source file URLs
src = driver.page_source
soup = BeautifulSoup(src, 'html.parser')
js_files = []
for script in soup.find_all('script', src=True):
    js_files.append(script['src'])
    
print("=== JS files loaded ===")
for js in js_files:
    print(f"  {js}")

# Now go to a profile page to find increaseDownloadCount
# First filter
Select(driver.find_element(By.ID, 'electionType')).select_by_visible_text('Assembly GEN-BYE-Election-MAR-MAY-2026')
time.sleep(2)
Select(driver.find_element(By.ID, 'election')).select_by_visible_text('AC - GENERAL')
time.sleep(1)
for b in driver.find_elements(By.TAG_NAME, 'button'):
    if 'Filter' in b.text:
        b.click()
        break
time.sleep(5)

# Get the profile URL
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
    
    # Get all JS files on profile page
    psrc = driver.page_source
    psoup = BeautifulSoup(psrc, 'html.parser')
    
    print("\n=== JS files on profile page ===")
    for script in psoup.find_all('script', src=True):
        print(f"  {script['src']}")
    
    # Try to find increaseDownloadCount in the page JS
    print("\n=== Looking for increaseDownloadCount ===")
    # Check inline scripts
    for script in psoup.find_all('script'):
        if script.string and 'increaseDownloadCount' in script.string:
            print(f"  FOUND in inline script:\n{script.string}")
    
    # Check if it exists in loaded JS - try to execute it
    try:
        result = driver.execute_script("return typeof increaseDownloadCount;")
        print(f"\n  typeof increaseDownloadCount = {result}")
        
        # Get the function source
        result = driver.execute_script("return increaseDownloadCount.toString();")
        print(f"\n  Function source:\n{result}")
    except Exception as e:
        print(f"  Error getting function: {e}")
    
    # Also check the full page for any download URL patterns
    print("\n=== Download URL patterns in page source ===")
    download_patterns = re.findall(r'(download[^"\']*\.pdf|/download/[^"\']*|download-affidavit[^"\']*)', psrc, re.IGNORECASE)
    for dp in download_patterns:
        print(f"  {dp}")
    
    # Check for modal content (Download button might trigger a modal)
    print("\n=== Modal elements ===")
    for modal in psoup.find_all(class_=re.compile('modal')):
        print(f"  Modal: id={modal.get('id')} class={modal.get('class')}")
        # Get content
        content = modal.get_text(strip=True)[:300]
        print(f"    Content: {content}")
        # Links in modal
        for a in modal.find_all('a'):
            print(f"    Link: href={a.get('href')} text={a.get_text(strip=True)}")

driver.quit()
