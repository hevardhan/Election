from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait, Select
from selenium.webdriver.support import expected_conditions as EC
import time

options = Options()
options.add_argument('--headless')
options.add_argument('--disable-gpu')
options.add_argument('--no-sandbox')
options.add_argument('user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36')

driver = webdriver.Chrome(options=options)
driver.get('https://affidavit.eci.gov.in/candidate-affidavit')

try:
    WebDriverWait(driver, 10).until(EC.presence_of_element_located((By.ID, 'electionType')))

    # The first dropdown is 'electionType'
    et = Select(driver.find_element(By.ID, 'electionType'))
    print('=== electionType options ===')
    for opt in et.options:
        v = opt.get_attribute("value")
        t = opt.text
        print(f'  value={v} | text={t}')

    # Select the election
    et.select_by_visible_text('Assembly GEN-BYE-Election-MAR-MAY-2026')
    time.sleep(2)

    # Now check 'election' dropdown
    el = Select(driver.find_element(By.ID, 'election'))
    print('\n=== election options ===')
    for opt in el.options:
        v = opt.get_attribute("value")
        t = opt.text
        print(f'  value={v} | text={t}')

    # Select AC-GENERAL
    el.select_by_visible_text('AC - GENERAL')
    time.sleep(2)

    # Check states
    st = Select(driver.find_element(By.ID, 'states'))
    print('\n=== states options ===')
    for opt in st.options:
        v = opt.get_attribute("value")
        t = opt.text
        print(f'  value={v} | text={t}')

    # Check phase
    ph = Select(driver.find_element(By.ID, 'phase'))
    print('\n=== phase options ===')
    for opt in ph.options:
        v = opt.get_attribute("value")
        t = opt.text
        print(f'  value={v} | text={t}')

    # Now click Filter without selecting state/phase to get ALL
    buttons = driver.find_elements(By.TAG_NAME, 'button')
    for b in buttons:
        if 'Filter' in b.text:
            print('\nClicking Filter button...')
            b.click()
            break
    time.sleep(5)

    # Check current URL after filter
    print(f'\nCurrent URL: {driver.current_url}')

    # Check table structure
    tables = driver.find_elements(By.TAG_NAME, 'table')
    print(f'\nFound {len(tables)} tables')
    if tables:
        rows = tables[0].find_elements(By.TAG_NAME, 'tr')
        print(f'Rows in first table: {len(rows)}')
        # Print first 3 rows HTML
        for i, row in enumerate(rows[:3]):
            print(f'\n--- Row {i} ---')
            print(row.get_attribute('outerHTML')[:1500])

    # Look for pagination
    print('\n=== Pagination ===')
    pag_links = driver.find_elements(By.CSS_SELECTOR, '.pagination a, .page-link, [aria-label*=\"Page\"]')
    for pl in pag_links[:10]:
        print(f'  text={pl.text} href={pl.get_attribute("href")}')

    # Look for total count
    print('\n=== Page source check for candidate count ===')
    src = driver.page_source
    for keyword in ['16225', 'total', 'showing', 'entries']:
        idx = src.lower().find(keyword.lower())
        if idx >= 0:
            print(f'  Found "{keyword}" at pos {idx}: ...{src[max(0,idx-30):idx+50]}...')

except Exception as e:
    print('Error:', e)
    import traceback; traceback.print_exc()
finally:
    driver.quit()
