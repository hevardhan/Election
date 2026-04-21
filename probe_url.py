"""
Probe: discover the exact POST body for the Kerala filter submission.
Intercepts the network request made when the Filter button is clicked.
"""
from main import (
    create_driver, safe_quit_driver, wait_for_select_options,
    get_select_options, select_dropdown_value, TARGET_ELECTION_TEXT,
    OUTPUT_DIR, BASE_URL
)
from selenium.webdriver.common.by import By
import time, json

download_dir = str(OUTPUT_DIR / "tmp" / "probe")
import os; os.makedirs(download_dir, exist_ok=True)

driver = create_driver(download_dir, headless=True)
try:
    # Enable CDP network logging
    driver.execute_cdp_cmd("Network.enable", {})

    requests_seen = []
    driver.execute_cdp_cmd("Network.enable", {})

    driver.get(f"{BASE_URL}/candidate-affidavit")
    wait_for_select_options(driver, "electionType", minimum_options=2)

    election_opts = get_select_options(driver, "electionType")
    target = next(o for o in election_opts if o["text"] == TARGET_ELECTION_TEXT)
    select_dropdown_value(driver, "electionType", target["value"], minimum_options=2)
    wait_for_select_options(driver, "election", minimum_options=2)

    subtypes = get_select_options(driver, "election")
    subtype = subtypes[0]  # AC-GENERAL
    select_dropdown_value(driver, "election", subtype["value"], minimum_options=2)
    wait_for_select_options(driver, "states", minimum_options=2)

    states = get_select_options(driver, "states")
    kerala = next(s for s in states if "kerala" in s["text"].lower())
    select_dropdown_value(driver, "states", kerala["value"], minimum_options=1)
    wait_for_select_options(driver, "phase", minimum_options=1)

    phases = get_select_options(driver, "phase")
    phase = phases[0]
    select_dropdown_value(driver, "phase", phase["value"], minimum_options=1)
    time.sleep(1)

    # Get the form element to inspect its action and method
    form = driver.find_element(By.TAG_NAME, "form")
    print("Form action:", form.get_attribute("action"))
    print("Form method:", form.get_attribute("method"))

    # Get all form inputs/selects
    inputs = driver.find_elements(By.CSS_SELECTOR, "form input, form select")
    print("\nForm fields:")
    for inp in inputs:
        name = inp.get_attribute("name")
        val = inp.get_attribute("value")
        tag = inp.tag_name
        if name:
            print(f"  [{tag}] {name} = {repr(val)}")

    # Try building a GET URL directly with these params
    print("\n\nTesting GET URL approach:")
    test_url = (
        f"{BASE_URL}/CandidateCustomFilter"
        f"?electionType={target['value']}"
        f"&election={subtype['value']}"
        f"&states={kerala['value']}"
        f"&phase={phase['value']}"
        f"&constId="
        f"&page=1"
    )
    print("Test URL:", test_url)
    driver.get(test_url)
    time.sleep(3)
    print("Landed at:", driver.current_url)

    # Count rows
    from bs4 import BeautifulSoup
    import re
    soup = BeautifulSoup(driver.page_source, "html.parser")
    rows = [r for r in soup.find_all("tr") if r.find("a", href=re.compile(r"show-profile"))]
    print(f"Candidate rows found: {len(rows)}")
    if rows:
        # Check state of first candidate
        name_div = rows[0].find(class_="details-name")
        if name_div:
            print("First candidate text:", name_div.get_text(" | ", strip=True)[:150])

finally:
    safe_quit_driver(driver)
