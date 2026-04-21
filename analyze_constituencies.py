from __future__ import annotations

import argparse
import time
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import Select, WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

BASE_URL = "https://affidavit.eci.gov.in"
TARGET_ELECTION_TEXT = "Assembly GEN-BYE-Election-MAR-MAY-2026"


def build_driver() -> webdriver.Chrome:
    options = Options()
    options.add_argument("--headless=new")
    options.add_argument("--disable-gpu")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--window-size=1440,2400")
    options.add_argument(
        "user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
    )
    return webdriver.Chrome(options=options)


def non_empty_options(driver: webdriver.Chrome, select_id: str) -> list[tuple[str, str]]:
    result = []
    for option in Select(driver.find_element(By.ID, select_id)).options:
        value = (option.get_attribute("value") or "").strip()
        text = option.text.strip()
        if value:
            result.append((value, text))
    return result


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Inspect constituencies for a subtype and state")
    parser.add_argument("--subtype", required=True, help="Subtype text, e.g. 'AC - GENERAL'")
    parser.add_argument("--state", required=True, help="State text, e.g. 'West Bengal'")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    driver = build_driver()
    try:
        driver.get(f"{BASE_URL}/candidate-affidavit")
        WebDriverWait(driver, 20).until(EC.presence_of_element_located((By.ID, "electionType")))

        Select(driver.find_element(By.ID, "electionType")).select_by_visible_text(TARGET_ELECTION_TEXT)
        time.sleep(2)
        Select(driver.find_element(By.ID, "election")).select_by_visible_text(args.subtype)
        time.sleep(2)
        Select(driver.find_element(By.ID, "states")).select_by_visible_text(args.state)
        time.sleep(2)

        phases = non_empty_options(driver, "phase")
        print(f"Subtype: {args.subtype}")
        print(f"State: {args.state}")
        print(f"Phase count: {len(phases)}")
        for phase_value, phase_text in phases:
            Select(driver.find_element(By.ID, "phase")).select_by_value(phase_value)
            time.sleep(2)
            constituencies = non_empty_options(driver, "constId")
            print(f"\nPhase {phase_text} ({len(constituencies)} constituencies)")
            for index, (_, constituency_text) in enumerate(constituencies, start=1):
                print(f"  {index}. {constituency_text}")
    finally:
        driver.quit()


if __name__ == "__main__":
    main()
