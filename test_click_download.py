"""Test: Click the actual Download button via Selenium for PDF download."""
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from bs4 import BeautifulSoup
import time, re, os, glob

DL_DIR = r'd:\Election\affidavits_test'
os.makedirs(DL_DIR, exist_ok=True)

# Clean up previous test files
for f in glob.glob(os.path.join(DL_DIR, '*.pdf')):
    os.remove(f)
for f in glob.glob(os.path.join(DL_DIR, '*.crdownload')):
    os.remove(f)

options = Options()
options.add_argument('--headless')
options.add_argument('--disable-gpu')
options.add_argument('--no-sandbox')
options.add_argument('user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36')

# Set download preferences
prefs = {
    'download.default_directory': DL_DIR,
    'download.prompt_for_download': False,
    'download.directory_upgrade': True,
    'plugins.always_open_pdf_externally': True,
}
options.add_experimental_option('prefs', prefs)

driver = webdriver.Chrome(options=options)

# Enable downloads in headless mode
driver.execute_cdp_cmd('Page.setDownloadBehavior', {
    'behavior': 'allow',
    'downloadPath': DL_DIR
})

# Step 1: Go to listing page
print("=== Step 1: Listing page ===")
driver.get('https://affidavit.eci.gov.in/CandidateCustomFilter?electionType=32-AC-GENERAL-3-60&election=32-AC-GENERAL-3-60&page=1')
time.sleep(3)

soup = BeautifulSoup(driver.page_source, 'html.parser')
profile_urls = []
for row in soup.find_all('tr')[1:]:
    links = row.find_all('a', href=re.compile('show-profile'))
    if links:
        purl = links[0]['href']
        if purl not in profile_urls:
            profile_urls.append(purl)

print(f"Found {len(profile_urls)} candidates on page 1")

# Step 2: Visit profile and click Download button
if profile_urls:
    print(f"\n=== Step 2: Profile page ===")
    driver.get(profile_urls[0])
    time.sleep(3)
    
    # Find the Download button (the one with onclick=increaseDownloadCount)
    buttons = driver.find_elements(By.TAG_NAME, 'button')
    download_btn = None
    for btn in buttons:
        onclick = btn.get_attribute('onclick') or ''
        if 'increaseDownloadCount' in onclick:
            download_btn = btn
            print(f"Found download button: onclick={onclick}")
            break
    
    if download_btn:
        print("Clicking Download button...")
        
        # List files before
        files_before = set(os.listdir(DL_DIR))
        
        download_btn.click()
        
        # Wait for download to complete
        print("Waiting for download...")
        for i in range(30):  # wait up to 30 seconds
            time.sleep(1)
            files_now = set(os.listdir(DL_DIR))
            new_files = files_now - files_before
            
            # Check if we have new complete files (not .crdownload)
            complete_new = [f for f in new_files if not f.endswith('.crdownload')]
            if complete_new:
                for f in complete_new:
                    fpath = os.path.join(DL_DIR, f)
                    fsize = os.path.getsize(fpath)
                    print(f"  Downloaded: {f} ({fsize} bytes)")
                break
            
            if i % 5 == 0:
                print(f"  Waiting... ({i}s) new_files={new_files}")
        
        print(f"\nAll files in download dir: {os.listdir(DL_DIR)}")
    else:
        print("No download button found!")
        # Show all buttons for debugging
        for btn in buttons:
            print(f"  Button: text='{btn.text}' onclick='{btn.get_attribute('onclick')}'")

    # Also try the anchor tag with Download text
    print("\n=== Also check anchor tags ===")
    anchors = driver.find_elements(By.TAG_NAME, 'a')
    for a in anchors:
        if a.text.strip() == 'Download':
            print(f"  Download anchor: href={a.get_attribute('href')}, onclick={a.get_attribute('onclick')}")
            data_toggle = a.get_attribute('data-toggle')
            data_target = a.get_attribute('data-target')
            print(f"    data-toggle={data_toggle}, data-target={data_target}")

driver.quit()
