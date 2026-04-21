from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait, Select
from selenium.webdriver.support import expected_conditions as EC
import time, json

options = Options()
options.add_argument('--headless')
options.add_argument('--disable-gpu')
options.add_argument('--no-sandbox')
options.add_argument('user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36')
options.set_capability('goog:loggingPrefs', {'performance': 'ALL'})

driver = webdriver.Chrome(options=options)
driver.get('https://affidavit.eci.gov.in/candidate-affidavit')

try:
    WebDriverWait(driver, 10).until(EC.presence_of_element_located((By.ID, 'electionType')))
    
    # Select election
    Select(driver.find_element(By.ID, 'electionType')).select_by_visible_text('Assembly GEN-BYE-Election-MAR-MAY-2026')
    time.sleep(2)
    Select(driver.find_element(By.ID, 'election')).select_by_visible_text('AC - GENERAL')
    time.sleep(1)
    
    # Click Filter
    for b in driver.find_elements(By.TAG_NAME, 'button'):
        if 'Filter' in b.text:
            b.click()
            break
    time.sleep(5)
    
    # Check the "Showing" text - look for pagination info
    src = driver.page_source
    idx = src.lower().find('showing')
    if idx >= 0:
        print("SHOWING TEXT:", src[idx:idx+200])
    
    # Find the pagination / page controls
    print("\n=== Looking for pagination form or links ===")
    # Check for form with page info
    forms = driver.find_elements(By.TAG_NAME, 'form')
    for i, f in enumerate(forms):
        action = f.get_attribute('action')
        method = f.get_attribute('method')
        print(f"Form {i}: action={action}, method={method}")
        # Check hidden inputs
        inputs = f.find_elements(By.TAG_NAME, 'input')
        for inp in inputs:
            name = inp.get_attribute('name')
            val = inp.get_attribute('value')
            typ = inp.get_attribute('type')
            print(f"  Input: name={name}, value={val}, type={typ}")
    
    # Check for next/prev buttons
    print("\n=== Next/Prev ===")
    next_btns = driver.find_elements(By.CSS_SELECTOR, '[rel=next], .next, a:has-text(Next), a:has-text(»)')
    for n in next_btns:
        print(f"Next: text={n.text}, href={n.get_attribute('href')}")
    
    # Check buttons that might be for status filtering (All, Accepted, etc.)
    print("\n=== Status buttons ===")
    for b in driver.find_elements(By.TAG_NAME, 'button'):
        txt = b.text.strip()
        if txt:
            print(f"  Button: '{txt}' onclick={b.get_attribute('onclick')}")
    
    # Check spans for pagination info
    print("\n=== Showing/pagination spans ===")
    for span in driver.find_elements(By.TAG_NAME, 'span'):
        txt = span.text.strip()
        if 'showing' in txt.lower() or 'page' in txt.lower() or 'of' in txt.lower():
            print(f"  Span: '{txt}'")
    
    # Look for next page link patterns in the full HTML
    print("\n=== Pagination links ===")
    # Look for ?page= or /page/ patterns
    import re
    page_links = re.findall(r'href="([^"]*(?:page|Page)[^"]*)"', src)
    for pl in page_links[:20]:
        print(f"  Page link: {pl}")

    # Now navigate to a profile page and analyze the download mechanism
    print("\n\n=== PROFILE PAGE ANALYSIS ===")
    rows = driver.find_elements(By.CSS_SELECTOR, 'table tbody tr')
    if len(rows) > 1:
        links = rows[1].find_elements(By.TAG_NAME, 'a')
        if links:
            profile_url = links[0].get_attribute('href')
            print(f"Opening profile: {profile_url[:100]}...")
            
            driver.execute_script(f"window.open('{profile_url}', '_blank');")
            time.sleep(3)
            
            # Switch to new tab
            driver.switch_to.window(driver.window_handles[-1])
            time.sleep(2)
            
            profile_src = driver.page_source
            
            # Find all script tags that contain download logic
            from bs4 import BeautifulSoup
            soup = BeautifulSoup(profile_src, 'html.parser')
            
            print("\n--- All links on profile page ---")
            for a in soup.find_all('a'):
                href = a.get('href', '')
                text = a.get_text(strip=True)
                onclick = a.get('onclick', '')
                print(f"  Link: text='{text}', href='{href}', onclick='{onclick}'")
            
            print("\n--- All buttons on profile page ---")
            for b in soup.find_all('button'):
                text = b.get_text(strip=True)
                onclick = b.get('onclick', '')
                bid = b.get('id', '')
                print(f"  Button: text='{text}', onclick='{onclick}', id='{bid}'")
            
            print("\n--- Script blocks with 'download' ---")
            for script in soup.find_all('script'):
                if script.string and 'download' in script.string.lower():
                    print(f"  Script: {script.string[:500]}")
            
            print("\n--- Script blocks with 'pdf' ---")
            for script in soup.find_all('script'):
                if script.string and 'pdf' in script.string.lower():
                    print(f"  Script: {script.string[:500]}")
            
            print("\n--- ALL script blocks ---")
            for script in soup.find_all('script'):
                if script.string and len(script.string.strip()) > 20:
                    content = script.string.strip()[:300]
                    print(f"  Script: {content}")
                    print("  ---")
            
            driver.close()
            driver.switch_to.window(driver.window_handles[0])

except Exception as e:
    print('Error:', e)
    import traceback; traceback.print_exc()
finally:
    driver.quit()
