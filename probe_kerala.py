"""
Discover Kerala's state+phase+constituency IDs from the ECI filter dropdowns,
then build the correct filtered listing URL.
"""
from main import (
    create_driver, safe_quit_driver, wait_for_select_options,
    get_select_options, select_dropdown_value, TARGET_ELECTION_TEXT,
    OUTPUT_DIR, BASE_URL
)
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import Select
import json, time

download_dir = str(OUTPUT_DIR / "tmp" / "probe")
import os; os.makedirs(download_dir, exist_ok=True)

driver = create_driver(download_dir, headless=False)
try:
    driver.get(f"{BASE_URL}/candidate-affidavit")
    wait_for_select_options(driver, "electionType", minimum_options=2)

    # Pick the target election
    election_opts = get_select_options(driver, "electionType")
    target = next((o for o in election_opts if o["text"] == TARGET_ELECTION_TEXT), None)
    print("Elections:", [o["text"] for o in election_opts])
    print("Target:", target)

    select_dropdown_value(driver, "electionType", target["value"], minimum_options=2)
    wait_for_select_options(driver, "election", minimum_options=2)

    subtypes = get_select_options(driver, "election")
    print("\nSubtypes:", subtypes)

    # Use first subtype (AC-GENERAL)
    subtype = subtypes[0]
    select_dropdown_value(driver, "election", subtype["value"], minimum_options=2)
    wait_for_select_options(driver, "states", minimum_options=2)

    states = get_select_options(driver, "states")
    print("\nStates:", json.dumps(states, indent=2))

    # Find Kerala
    kerala = next((s for s in states if "kerala" in s["text"].lower()), None)
    print("\nKerala:", kerala)

    if kerala:
        select_dropdown_value(driver, "states", kerala["value"], minimum_options=1)
        wait_for_select_options(driver, "phase", minimum_options=1)
        phases = get_select_options(driver, "phase")
        print("Phases:", phases)

        # Pick first phase
        phase = phases[0]
        select_dropdown_value(driver, "phase", phase["value"], minimum_options=1)
        wait_for_select_options(driver, "constId", minimum_options=1)
        consts = get_select_options(driver, "constId")
        print(f"Constituencies ({len(consts)}):", consts[:5], "...")

        # Now submit and see the resulting URL / network request
        # Click the search button
        try:
            btn = driver.find_element(By.CSS_SELECTOR, "button[type='submit'], input[type='submit'], .btn-search, #searchBtn")
            print("Submit button found:", btn.text, btn.get_attribute("id"))
            btn.click()
            time.sleep(3)
            print("URL after submit:", driver.current_url)
            print("Page title:", driver.title)
        except Exception as e:
            print("No submit button found:", e)
            # Try finding any button
            buttons = driver.find_elements(By.TAG_NAME, "button")
            print("All buttons:", [(b.text, b.get_attribute("id"), b.get_attribute("class")) for b in buttons])

finally:
    input("Press Enter to close browser...")
    safe_quit_driver(driver)
