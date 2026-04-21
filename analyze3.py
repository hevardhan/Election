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

try:
    WebDriverWait(driver, 10).until(EC.presence_of_element_located((By.ID, 'electionType')))
    
    Select(driver.find_element(By.ID, 'electionType')).select_by_visible_text('Assembly GEN-BYE-Election-MAR-MAY-2026')
    time.sleep(2)
    Select(driver.find_element(By.ID, 'election')).select_by_visible_text('AC - GENERAL')
    time.sleep(1)
    
    for b in driver.find_elements(By.TAG_NAME, 'button'):
        if 'Filter' in b.text:
            b.click()
            break
    time.sleep(5)
    
    src = driver.page_source

    # Find pagination links
    print("=== Pagination links (href with page) ===")
    page_links = re.findall(r'href="([^"]*[?&]page=[^"]*)"', src)
    for pl in page_links[:20]:
        print(f"  {pl}")
    
    # Find any "Next" or ">" links
    print("\n=== Next/arrows ===")
    soup = BeautifulSoup(src, 'html.parser')
    for a in soup.find_all('a'):
        text = a.get_text(strip=True)
        if text in ['Next', '›', '»', '>', '>>'] or 'next' in str(a.get('rel', '')):
            print(f"  text='{text}' href='{a.get('href')}'")
    
    # Check the full form structure
    print("\n=== Forms ===")
    for form in soup.find_all('form'):
        print(f"  action={form.get('action')} method={form.get('method')}")
        for inp in form.find_all('input'):
            print(f"    input: name={inp.get('name')} value={inp.get('value')} type={inp.get('type')}")
    
    # Check for JavaScript that handles pagination
    print("\n=== Script blocks with 'page' ===")
    for script in soup.find_all('script'):
        if script.string:
            s = script.string
            if 'page' in s.lower() and len(s.strip()) > 20:
                # Print relevant lines
                for line in s.split('\n'):
                    if 'page' in line.lower():
                        print(f"  {line.strip()}")

    # Now navigate to the profile page
    print("\n\n=== PROFILE PAGE ANALYSIS ===")
    rows = driver.find_elements(By.CSS_SELECTOR, 'table tr')
    profile_url = None
    for row in rows[1:]:
        links = row.find_elements(By.TAG_NAME, 'a')
        if links:
            profile_url = links[0].get_attribute('href')
            break
    
    if profile_url:
        print(f"Opening: {profile_url[:120]}...")
        driver.execute_script(f"window.open(arguments[0], '_blank');", profile_url)
        time.sleep(3)
        driver.switch_to.window(driver.window_handles[-1])
        time.sleep(2)
        
        psrc = driver.page_source
        psoup = BeautifulSoup(psrc, 'html.parser')
        
        print("\n--- Links on profile ---")
        for a in psoup.find_all('a'):
            href = a.get('href', '')
            text = a.get_text(strip=True)
            onclick = a.get('onclick', '')
            data_attrs = {k:v for k,v in a.attrs.items() if k.startswith('data-')}
            print(f"  text='{text}' href='{href}' onclick='{onclick}' data={data_attrs}")
        
        print("\n--- Buttons on profile ---")
        for b in psoup.find_all('button'):
            text = b.get_text(strip=True)
            onclick = b.get('onclick', '')
            bid = b.get('id', '')
            data_attrs = {k:v for k,v in b.attrs.items() if k.startswith('data-')}
            print(f"  text='{text}' id='{bid}' onclick='{onclick}' data={data_attrs}")
        
        print("\n--- ALL inline scripts ---")
        for script in psoup.find_all('script'):
            if script.string and len(script.string.strip()) > 10:
                print(f"  SCRIPT:\n{script.string.strip()[:800]}")
                print("  ===END===")
        
        driver.close()
        driver.switch_to.window(driver.window_handles[0])

except Exception as e:
    print('Error:', e)
    import traceback; traceback.print_exc()
finally:
    driver.quit()
