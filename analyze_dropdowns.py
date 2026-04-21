from __future__ import annotations

import json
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


def wait_for_select(driver: webdriver.Chrome, select_id: str, min_options: int = 2) -> None:
    WebDriverWait(driver, 20).until(
        lambda current_driver: len(Select(current_driver.find_element(By.ID, select_id)).options) >= min_options
    )
    time.sleep(0.35)


def non_empty_options(driver: webdriver.Chrome, select_id: str) -> list[dict[str, str]]:
    result = []
    for option in Select(driver.find_element(By.ID, select_id)).options:
        value = (option.get_attribute("value") or "").strip()
        text = option.text.strip()
        if value:
            result.append({"value": value, "text": text})
    return result


def main() -> None:
    driver = build_driver()
    try:
        driver.get(f"{BASE_URL}/candidate-affidavit")
        WebDriverWait(driver, 20).until(EC.presence_of_element_located((By.ID, "electionType")))
        wait_for_select(driver, "electionType", 2)

        election = next(
            option for option in non_empty_options(driver, "electionType") if option["text"] == TARGET_ELECTION_TEXT
        )
        Select(driver.find_element(By.ID, "electionType")).select_by_value(election["value"])
        time.sleep(2)
        wait_for_select(driver, "election", 2)

        payload = {"election": election, "subtypes": []}
        for subtype in non_empty_options(driver, "election"):
            Select(driver.find_element(By.ID, "election")).select_by_value(subtype["value"])
            time.sleep(2)
            wait_for_select(driver, "states", 2)

            subtype_payload = {"value": subtype["value"], "text": subtype["text"], "states": []}
            for state in non_empty_options(driver, "states"):
                Select(driver.find_element(By.ID, "states")).select_by_value(state["value"])
                time.sleep(2)

                state_payload = {"value": state["value"], "text": state["text"], "phases": []}
                for phase in non_empty_options(driver, "phase"):
                    Select(driver.find_element(By.ID, "phase")).select_by_value(phase["value"])
                    time.sleep(2)
                    constituencies = non_empty_options(driver, "constId")
                    state_payload["phases"].append(
                        {
                            "value": phase["value"],
                            "text": phase["text"],
                            "constituency_count": len(constituencies),
                            "constituencies": constituencies,
                        }
                    )

                subtype_payload["states"].append(state_payload)
            payload["subtypes"].append(subtype_payload)

        print(json.dumps(payload, indent=2, ensure_ascii=False))
    finally:
        driver.quit()


if __name__ == "__main__":
    main()
