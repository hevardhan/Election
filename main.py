from __future__ import annotations

"""
ECI Affidavit Bulk Downloader
==============================
Downloads candidate affidavit PDFs from the ECI portal for
"Assembly GEN-BYE-Election-MAR-MAY-2026".

This version is designed for long-running bulk jobs:
- explicit waits instead of fixed sleeps
- browser self-recovery on Selenium transport failures
- page-sharded multiprocessing downloads
- per-shard progress and log files with aggregate merge

Usage:
    pip install selenium beautifulsoup4
    python main.py
    python main.py --workers 4 --shard-pages 25
    python main.py --collect-only
"""

import argparse
import csv
import hashlib
import json
import logging
import os
import re
import shutil
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup
from selenium import webdriver
from selenium.common.exceptions import NoSuchElementException, StaleElementReferenceException, TimeoutException, WebDriverException
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import Select, WebDriverWait

BASE_URL = "https://affidavit.eci.gov.in"
OUTPUT_DIR = Path("affidavits")
LOG_FILE = OUTPUT_DIR / "download_log.csv"
CANDIDATES_FILE = OUTPUT_DIR / "candidates.json"
SHARD_MANIFEST_FILE = OUTPUT_DIR / "page_shards.json"
RUNTIME_LOG = OUTPUT_DIR / "downloader.log"

ELECTION_TYPE = "32-AC-GENERAL-3-60"
ELECTION_SUBTYPES = [
    ("AC-GENERAL", "32-AC-GENERAL-3-60"),
    ("AC-BYE", "32-AC-BYE-4-61"),
]

DEFAULT_HEADLESS = True
DEFAULT_WORKERS = 4
DEFAULT_SHARD_PAGES = 25
DEFAULT_DOWNLOAD_WAIT = 90
DEFAULT_PAGE_TIMEOUT = 30
DEFAULT_PAGE_RETRIES = 3
DEFAULT_PROFILE_RETRIES = 3
DEFAULT_DRIVER_RECYCLE_EVERY = 250
POST_NAVIGATION_SETTLE = 0.35
PROGRESS_SAVE_EVERY = 20
TARGET_ELECTION_TEXT = "Assembly GEN-BYE-Election-MAR-MAY-2026"
SELECT_RETRY_COUNT = 5
WINDOWS_RESERVED_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9",
    "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9",
}

OUTPUT_DIR.mkdir(exist_ok=True)


def configure_logging() -> logging.Logger:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        handlers=[
            logging.StreamHandler(sys.stdout),
            logging.FileHandler(RUNTIME_LOG, encoding="utf-8"),
        ],
    )
    return logging.getLogger(__name__)


log = configure_logging()


def safe_filename(name: str) -> str:
    cleaned = re.sub(r'[\x00-\x1f<>:"/\\|?*]', '_', name).strip()
    cleaned = re.sub(r'[_ ]+', '_', cleaned).strip(' ._')
    cleaned = cleaned[:150].rstrip(' ._')

    if cleaned.upper() in WINDOWS_RESERVED_NAMES:
        cleaned = f"{cleaned}_file"

    return cleaned or "unknown_candidate"


def load_json(path: Path, default: Any = None) -> Any:
    if path.exists():
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    return default if default is not None else {}


def save_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_suffix(path.suffix + ".tmp")
    with open(temp_path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
    os.replace(temp_path, path)


def safe_quit_driver(driver: webdriver.Chrome | None) -> None:
    if not driver:
        return
    try:
        driver.quit()
    except Exception:
        pass


def create_driver(download_dir: str, headless: bool = DEFAULT_HEADLESS) -> webdriver.Chrome:
    opts = Options()
    if headless:
        opts.add_argument("--headless=new")
    opts.add_argument("--disable-gpu")
    opts.add_argument("--no-sandbox")
    opts.add_argument("--disable-dev-shm-usage")
    opts.add_argument("--window-size=1440,2400")
    opts.add_argument("--disable-blink-features=AutomationControlled")
    opts.add_argument(
        "user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36"
    )
    opts.page_load_strategy = "eager"

    prefs = {
        "download.default_directory": download_dir,
        "download.prompt_for_download": False,
        "download.directory_upgrade": True,
        "plugins.always_open_pdf_externally": True,
        "safebrowsing.enabled": True,
    }
    opts.add_experimental_option("prefs", prefs)

    driver = webdriver.Chrome(options=opts)
    driver.set_page_load_timeout(DEFAULT_PAGE_TIMEOUT)
    driver.execute_cdp_cmd(
        "Page.setDownloadBehavior",
        {"behavior": "allow", "downloadPath": download_dir},
    )
    return driver


def set_download_dir(driver: webdriver.Chrome, download_dir: str) -> None:
    driver.execute_cdp_cmd(
        "Page.setDownloadBehavior",
        {"behavior": "allow", "downloadPath": download_dir},
    )


def wait_for_body(driver: webdriver.Chrome, timeout: int = DEFAULT_PAGE_TIMEOUT) -> None:
    WebDriverWait(driver, timeout).until(EC.presence_of_element_located((By.TAG_NAME, "body")))
    time.sleep(POST_NAVIGATION_SETTLE)


def wait_for_select_options(driver: webdriver.Chrome, select_id: str, minimum_options: int = 2, timeout: int = DEFAULT_PAGE_TIMEOUT) -> None:
    WebDriverWait(driver, timeout).until(
        lambda current_driver: _get_select_option_count(current_driver, select_id) >= minimum_options
    )
    time.sleep(POST_NAVIGATION_SETTLE)


def _get_select_option_count(driver: webdriver.Chrome, select_id: str) -> int:
    try:
        return sum(
            1
            for option in Select(driver.find_element(By.ID, select_id)).options
            if (option.get_attribute("value") or "").strip()
        )
    except (NoSuchElementException, StaleElementReferenceException):
        return 0


def _read_select_options(driver: webdriver.Chrome, select_id: str) -> list[dict[str, str]]:
    select_element = Select(driver.find_element(By.ID, select_id))
    options: list[dict[str, str]] = []
    for option in select_element.options:
        value = (option.get_attribute("value") or "").strip()
        text = option.text.strip()
        if value:
            options.append({"value": value, "text": text})
    return options


def select_dropdown_value(driver: webdriver.Chrome, select_id: str, value: str, minimum_options: int = 1) -> None:
    if minimum_options > 1:
        wait_for_select_options(driver, select_id, minimum_options=minimum_options)
    normalized_target = value.strip()
    last_error: Exception | None = None

    for _ in range(SELECT_RETRY_COUNT):
        try:
            options = _read_select_options(driver, select_id)
            matching_value = next((item["value"] for item in options if item["value"] == normalized_target), None)
            if matching_value is None:
                raise RuntimeError(f"Cannot locate option with value '{value}' in #{select_id}")

            select_element = driver.find_element(By.ID, select_id)
            changed = driver.execute_script(
                """
                const select = arguments[0];
                const targetValue = arguments[1];
                for (const option of select.options) {
                    if ((option.value || '').trim() === targetValue) {
                        select.value = option.value;
                        select.dispatchEvent(new Event('change', { bubbles: true }));
                        return true;
                    }
                }
                return false;
                """,
                select_element,
                normalized_target,
            )
            if changed:
                time.sleep(POST_NAVIGATION_SETTLE)
                return
        except (NoSuchElementException, StaleElementReferenceException, WebDriverException, RuntimeError) as exc:
            last_error = exc
            time.sleep(POST_NAVIGATION_SETTLE)

    if last_error:
        raise RuntimeError(f"Cannot locate option with value '{value}' in #{select_id}: {last_error}")
    raise RuntimeError(f"Cannot locate option with value '{value}' in #{select_id}")


def get_select_options(driver: webdriver.Chrome, select_id: str) -> list[dict[str, str]]:
    last_error: Exception | None = None
    for _ in range(SELECT_RETRY_COUNT):
        try:
            return _read_select_options(driver, select_id)
        except (NoSuchElementException, StaleElementReferenceException, WebDriverException) as exc:
            last_error = exc
            time.sleep(POST_NAVIGATION_SETTLE)

    raise RuntimeError(f"Failed to read options from #{select_id}: {last_error}")


def get_listing_url(subtype_value: str, page: int) -> str:
    return (
        f"{BASE_URL}/CandidateCustomFilter"
        f"?electionType={ELECTION_TYPE}"
        f"&election={subtype_value}"
        f"&page={page}"
    )


def get_listing_url_filtered(
    subtype_value: str,
    page: int,
    state_code: str = "",
    phase: str = "",
    const_id: str = "",
) -> str:
    """Return a listing URL pre-filtered by state/phase/constituency.

    The ECI site accepts GET params ``states``, ``phase``, and ``constId``
    in addition to the standard params, returning only matching candidates.
    This avoids scanning all 16 000+ candidates across every state.
    """
    return (
        f"{BASE_URL}/CandidateCustomFilter"
        f"?electionType={ELECTION_TYPE}"
        f"&election={subtype_value}"
        f"&states={state_code}"
        f"&phase={phase}"
        f"&constId={const_id}"
        f"&page={page}"
    )


def lookup_state_code(state_name: str, headless: bool) -> str | None:
    """Use the ECI filter dropdown to resolve a state name to its code.

    Returns the value attribute (e.g. ``'S11'`` for Kerala) or *None* if
    the name does not appear in the dropdown for the target election.
    """
    download_dir = OUTPUT_DIR / "tmp" / "lookup"
    download_dir.mkdir(parents=True, exist_ok=True)
    driver: webdriver.Chrome | None = None
    try:
        driver = create_driver(str(download_dir), headless=headless)
        driver.get(f"{BASE_URL}/candidate-affidavit")
        wait_for_select_options(driver, "electionType", minimum_options=2)

        election_opts = get_select_options(driver, "electionType")
        target = next(
            (o for o in election_opts if o["text"] == TARGET_ELECTION_TEXT), None
        )
        if not target:
            return None

        select_dropdown_value(driver, "electionType", target["value"], minimum_options=2)
        wait_for_select_options(driver, "election", minimum_options=2)

        subtypes = get_select_options(driver, "election")
        if not subtypes:
            return None

        select_dropdown_value(driver, "election", subtypes[0]["value"], minimum_options=2)
        wait_for_select_options(driver, "states", minimum_options=2)

        states = get_select_options(driver, "states")
        query = normalize_text(state_name)
        match = next(
            (s for s in states if query in normalize_text(s["text"])), None
        )
        return match["value"] if match else None
    finally:
        safe_quit_driver(driver)


def parse_label_value_pairs(lines: list[str]) -> dict[str, str]:
    """Parse label-value pairs from a list of text lines.

    Handles both ``Key:`` and ``Key :`` (space before colon) formats, which
    is what the ECI listing page renders (e.g. ``State : West Bengal``).
    """
    parsed: dict[str, str] = {}
    index = 0
    while index < len(lines):
        line = lines[index]
        # Match lines that end with ":" or " :" after stripping
        stripped = line.rstrip()
        if stripped.endswith(":"):
            key = stripped.rstrip(":").strip().lower().replace(" ", "_")
            value = lines[index + 1].strip() if index + 1 < len(lines) else ""
            parsed[key] = value
            index += 2
            continue
        index += 1
    return parsed


def extract_detail_value(details: str, label: str) -> str:
    pattern = rf"{re.escape(label)}\s*:\s*\|\s*(.*?)\s*(?=\|\s*[A-Za-z ]+\s*:\s*\||$)"
    match = re.search(pattern, details)
    if not match:
        return ""
    return match.group(1).strip()


def fetch_filter_metadata(headless: bool) -> dict[str, Any]:
    download_dir = OUTPUT_DIR / "tmp" / "metadata"
    download_dir.mkdir(parents=True, exist_ok=True)
    driver: webdriver.Chrome | None = None

    try:
        driver = create_driver(str(download_dir), headless=headless)
        driver.get(f"{BASE_URL}/candidate-affidavit")
        wait_for_select_options(driver, "electionType", minimum_options=2)

        election_options = get_select_options(driver, "electionType")
        target = next((item for item in election_options if item["text"] == TARGET_ELECTION_TEXT), None)
        if not target:
            raise RuntimeError(f"Target election not found: {TARGET_ELECTION_TEXT}")

        select_dropdown_value(driver, "electionType", target["value"], minimum_options=2)
        wait_for_select_options(driver, "election", minimum_options=2)

        subtypes = get_select_options(driver, "election")
        metadata = {"election": target, "subtypes": []}

        for subtype in subtypes:
            select_dropdown_value(driver, "election", subtype["value"], minimum_options=2)
            wait_for_select_options(driver, "states", minimum_options=2)

            states = []
            for state in get_select_options(driver, "states"):
                select_dropdown_value(driver, "states", state["value"], minimum_options=2)
                wait_for_select_options(driver, "phase", minimum_options=1)

                phases = []
                for phase in get_select_options(driver, "phase"):
                    select_dropdown_value(driver, "phase", phase["value"], minimum_options=1)
                    wait_for_select_options(driver, "constId", minimum_options=1)
                    constituencies = get_select_options(driver, "constId")
                    phases.append({
                        "value": phase["value"],
                        "text": phase["text"],
                        "constituencies": constituencies,
                    })

                states.append({
                    "value": state["value"],
                    "text": state["text"],
                    "phases": phases,
                })

            metadata["subtypes"].append({
                "value": subtype["value"],
                "text": subtype["text"],
                "states": states,
            })

        return metadata
    finally:
        safe_quit_driver(driver)


def prepare_filter_driver(headless: bool) -> webdriver.Chrome:
    download_dir = OUTPUT_DIR / "tmp" / "metadata"
    download_dir.mkdir(parents=True, exist_ok=True)
    driver = create_driver(str(download_dir), headless=headless)
    driver.get(f"{BASE_URL}/candidate-affidavit")
    wait_for_select_options(driver, "electionType", minimum_options=2)

    election_options = get_select_options(driver, "electionType")
    target = next((item for item in election_options if item["text"] == TARGET_ELECTION_TEXT), None)
    if not target:
        safe_quit_driver(driver)
        raise RuntimeError(f"Target election not found: {TARGET_ELECTION_TEXT}")

    select_dropdown_value(driver, "electionType", target["value"], minimum_options=2)
    wait_for_select_options(driver, "election", minimum_options=2)
    return driver


def fetch_subtype_options(driver: webdriver.Chrome) -> list[dict[str, str]]:
    return get_select_options(driver, "election")


def fetch_state_options(driver: webdriver.Chrome, subtype_value: str) -> list[dict[str, str]]:
    select_dropdown_value(driver, "election", subtype_value, minimum_options=2)
    wait_for_select_options(driver, "states", minimum_options=1)
    return get_select_options(driver, "states")


def fetch_phase_options(driver: webdriver.Chrome, subtype_value: str, state_value: str) -> list[dict[str, str]]:
    select_dropdown_value(driver, "election", subtype_value, minimum_options=2)
    wait_for_select_options(driver, "states", minimum_options=1)
    select_dropdown_value(driver, "states", state_value, minimum_options=1)
    wait_for_select_options(driver, "phase", minimum_options=1)
    return get_select_options(driver, "phase")


def fetch_constituency_options(
    driver: webdriver.Chrome,
    subtype_value: str,
    state_value: str,
    phase_value: str,
) -> list[dict[str, str]]:
    select_dropdown_value(driver, "election", subtype_value, minimum_options=2)
    wait_for_select_options(driver, "states", minimum_options=1)
    select_dropdown_value(driver, "states", state_value, minimum_options=1)
    wait_for_select_options(driver, "phase", minimum_options=1)
    select_dropdown_value(driver, "phase", phase_value, minimum_options=1)
    wait_for_select_options(driver, "constId", minimum_options=1)
    return get_select_options(driver, "constId")


def build_download_key(candidate: dict[str, Any], candidate_id: str, affidavit_index: int, token: str) -> str:
    token_hash = hashlib.sha1(token.encode("utf-8")).hexdigest()[:16]
    return (
        f"{candidate['election_subtype']}|p{candidate['page']}|r{candidate['row_index']}"
        f"|id{candidate_id}|a{affidavit_index}|{token_hash}"
    )


def snapshot_files(directory: Path) -> set[str]:
    try:
        return set(os.listdir(directory))
    except OSError:
        return set()


def wait_for_download(download_dir: Path, files_before: set[str], timeout: int) -> Path | None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        time.sleep(1)
        files_now = snapshot_files(download_dir)
        new_files = files_now - files_before
        completed = [download_dir / name for name in new_files if name.lower().endswith(".pdf")]
        if completed:
            completed.sort(key=lambda item: item.stat().st_mtime if item.exists() else 0, reverse=True)
            return completed[0]
    return None


def extract_listing_candidates(page_source: str, subtype_name: str, subtype_value: str, page: int) -> list[dict[str, Any]]:
    soup = BeautifulSoup(page_source, "html.parser")
    rows = soup.find_all("tr")
    candidates: list[dict[str, Any]] = []
    seen_urls: set[str] = set()

    for row_index, row in enumerate(rows[1:], start=1):
        profile_links = row.find_all("a", href=re.compile(r"show-profile"))
        if not profile_links:
            continue

        profile_url = profile_links[0].get("href", "")
        if not profile_url or profile_url in seen_urls:
            continue
        seen_urls.add(profile_url)

        name_div = row.find(class_="details-name")
        if name_div:
            lines = [line.strip() for line in name_div.get_text("\n").split("\n") if line.strip()]
            name = lines[0] if lines else f"unknown_{page}_{row_index}"
            details = " | ".join(lines[1:]) if len(lines) > 1 else ""
            parsed_details = parse_label_value_pairs(lines[1:])
            constituency = parsed_details.get("constituency", next((line for line in lines[1:] if re.search(r"\b\d+\s*-\s*", line)), ""))
            # State: prefer parsed label, fall back to raw details text search
            state = parsed_details.get("state", "")
        else:
            name = f"unknown_{page}_{row_index}"
            details = ""
            constituency = ""
            state = ""

        candidates.append(
            {
                "name": name,
                "details": details,
                "state": state,
                "constituency": constituency,
                "profile_url": profile_url,
                "election_subtype": subtype_name,
                "subtype_value": subtype_value,
                "page": page,
                "row_index": row_index,
            }
        )

    return candidates


def extract_profile_downloads(page_source: str) -> list[dict[str, str]]:
    soup = BeautifulSoup(page_source, "html.parser")
    downloads: list[dict[str, str]] = []

    for index, pdf_input in enumerate(soup.find_all("input", id=re.compile(r"^pdfUrl")), start=1):
        token = (pdf_input.get("value") or "").strip()
        if not token:
            continue

        input_id = pdf_input.get("id", "")
        candidate_id = input_id.replace("pdfUrl", "") or "unknown"
        downloads.append(
            {
                "candidate_id": candidate_id,
                "pdf_token": token,
                "affidavit_index": str(index),
                "download_url": f"{BASE_URL}/affidavit-pdf-download/{token}",
            }
        )

    return downloads


def with_recovered_driver(
    driver: webdriver.Chrome | None,
    download_dir: Path,
    headless: bool,
) -> webdriver.Chrome:
    if driver is None:
        return create_driver(str(download_dir), headless=headless)
    return driver


def navigate_with_retries(
    driver: webdriver.Chrome | None,
    url: str,
    download_dir: Path,
    headless: bool,
    retries: int,
    timeout: int,
) -> webdriver.Chrome:
    last_error: Exception | None = None
    current = driver

    for attempt in range(1, retries + 1):
        current = with_recovered_driver(current, download_dir, headless)
        try:
            current.set_page_load_timeout(timeout)
            current.get(url)
            wait_for_body(current, timeout)
            return current
        except Exception as exc:  # noqa: BLE001 – includes urllib3 MaxRetryError, OSError, WebDriverException
            last_error = exc
            safe_quit_driver(current)
            current = None
            time.sleep(min(2 * attempt, 5))

    raise RuntimeError(f"Failed to load {url}: {last_error}")


def collect_candidates(
    headless: bool,
    force_recollect: bool,
    max_candidates: int | None,
    state_code: str = "",
    phase: str = "1",
    const_id: str = "",
    subtype_values: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Collect candidates from ECI listing pages.

    When *state_code* is given (e.g. ``'S11'`` for Kerala), uses the ECI's
    own state-filter GET params so only that state's pages are fetched.
    This is dramatically faster than scanning the full unfiltered listing.
    """
    if CANDIDATES_FILE.exists() and not force_recollect:
        cached = load_json(CANDIDATES_FILE, [])
        if cached:
            log.info("Found existing candidates file with %d entries.", len(cached))
            return cached[:max_candidates] if max_candidates else cached

    candidates: list[dict[str, Any]] = []
    download_dir = OUTPUT_DIR / "tmp" / "collector"
    download_dir.mkdir(parents=True, exist_ok=True)
    driver: webdriver.Chrome | None = None

    use_filter = bool(state_code)

    try:
        selected_subtypes = [
            (subtype_name, subtype_value)
            for subtype_name, subtype_value in ELECTION_SUBTYPES
            if subtype_values is None or subtype_value in subtype_values
        ]

        for subtype_name, subtype_value in selected_subtypes:
            log.info("=== Collecting candidates for %s ===", subtype_name)
            page = 1

            while True:
                if use_filter:
                    listing_url = get_listing_url_filtered(
                        subtype_value, page,
                        state_code=state_code,
                        phase=phase,
                        const_id=const_id,
                    )
                else:
                    listing_url = get_listing_url(subtype_value, page)

                try:
                    driver = navigate_with_retries(
                        driver,
                        listing_url,
                        download_dir,
                        headless,
                        DEFAULT_PAGE_RETRIES,
                        DEFAULT_PAGE_TIMEOUT,
                    )
                except RuntimeError as exc:
                    log.error("  Failed to load page %d for %s: %s", page, subtype_name, exc)
                    break

                page_candidates = extract_listing_candidates(
                    driver.page_source, subtype_name, subtype_value, page
                )
                if not page_candidates:
                    log.info("  No candidates on page %d -- done with %s.", page, subtype_name)
                    break

                candidates.extend(page_candidates)
                log.info(
                    "  Page %d: +%d candidates (total: %d)",
                    page, len(page_candidates), len(candidates),
                )

                if max_candidates and len(candidates) >= max_candidates:
                    candidates = candidates[:max_candidates]
                    save_json(CANDIDATES_FILE, candidates)
                    return candidates

                page += 1

        save_json(CANDIDATES_FILE, candidates)
        log.info("Saved %d candidates to %s", len(candidates), CANDIDATES_FILE)
        return candidates
    finally:
        safe_quit_driver(driver)


def build_page_shards(candidates: list[dict[str, Any]], shard_pages: int) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, str, int], list[dict[str, Any]]] = {}
    for candidate in candidates:
        key = (
            candidate["election_subtype"],
            candidate["subtype_value"],
            int(candidate["page"]),
        )
        grouped.setdefault(key, []).append(candidate)

    shards: list[dict[str, Any]] = []
    shard_id = 1
    subtype_pages: dict[tuple[str, str], list[int]] = {}
    for subtype_name, subtype_value, page in grouped:
        subtype_pages.setdefault((subtype_name, subtype_value), []).append(page)

    for (subtype_name, subtype_value), pages in subtype_pages.items():
        ordered_pages = sorted(set(pages))
        for start in range(0, len(ordered_pages), shard_pages):
            shard_pages_slice = ordered_pages[start:start + shard_pages]
            shard_candidates: list[dict[str, Any]] = []
            for page in shard_pages_slice:
                shard_candidates.extend(
                    sorted(
                        grouped[(subtype_name, subtype_value, page)],
                        key=lambda item: int(item["row_index"]),
                    )
                )

            shard = {
                "shard_id": shard_id,
                "election_subtype": subtype_name,
                "subtype_value": subtype_value,
                "pages": shard_pages_slice,
                "candidates": shard_candidates,
            }
            shards.append(shard)
            shard_id += 1

    save_json(SHARD_MANIFEST_FILE, shards)
    return shards


def open_shard_writer(shard_log_file: Path) -> tuple[Any, csv.writer]:
    shard_log_file.parent.mkdir(parents=True, exist_ok=True)
    file_handle = open(shard_log_file, "a", newline="", encoding="utf-8")
    writer = csv.writer(file_handle)
    if shard_log_file.stat().st_size == 0:
        writer.writerow(
            [
                "candidate_name",
                "details",
                "election_subtype",
                "page",
                "row_index",
                "candidate_id",
                "affidavit_index",
                "filename",
                "file_size_bytes",
                "profile_url",
                "status",
                "timestamp",
                "download_key",
            ]
        )
        file_handle.flush()
    return file_handle, writer


def next_available_path(path: Path) -> Path:
    if not path.exists():
        return path

    stem = path.stem
    suffix = path.suffix
    counter = 1
    while True:
        candidate = path.with_name(f"{stem}_dup{counter}{suffix}")
        if not candidate.exists():
            return candidate
        counter += 1


def final_affidavit_path(output_dir: Path, candidate: dict[str, Any], candidate_id: str, affidavit_index: int, total_affidavits: int) -> Path:
    subtype_dir = output_dir / candidate["election_subtype"]
    subtype_dir.mkdir(parents=True, exist_ok=True)

    details = candidate.get("details", "")
    filename_parts = [safe_filename(candidate["name"])]
    party = extract_detail_value(details, "Party")
    status = extract_detail_value(details, "Status")
    if party:
        filename_parts.append(safe_filename(party))
    if status:
        filename_parts.append(safe_filename(status))
    if candidate.get("state"):
        filename_parts.append(safe_filename(candidate["state"]))
    if candidate.get("constituency"):
        filename_parts.append(safe_filename(candidate["constituency"]))

    filename_parts.append(f"id{candidate_id}")
    if total_affidavits > 1:
        filename_parts.append(str(affidavit_index))
    base_name = "--".join(filename_parts)
    return subtype_dir / f"{base_name}.pdf"


def fallback_click_download(
    driver: webdriver.Chrome | None,
    candidate: dict[str, Any],
    affidavit_position: int,
    temp_download_dir: Path,
    headless: bool,
    timeout: int,
) -> tuple[webdriver.Chrome | None, Path | None]:
    try:
        driver = navigate_with_retries(
            driver,
            candidate["profile_url"],
            temp_download_dir,
            headless,
            DEFAULT_PROFILE_RETRIES,
            timeout,
        )
    except RuntimeError:
        return driver, None

    buttons = driver.find_elements(By.CSS_SELECTOR, "button[onclick*='increaseDownloadCount']")
    if not buttons or affidavit_position > len(buttons):
        return driver, None

    set_download_dir(driver, str(temp_download_dir))
    files_before = snapshot_files(temp_download_dir)
    try:
        buttons[affidavit_position - 1].click()
    except WebDriverException:
        return driver, None

    return driver, wait_for_download(temp_download_dir, files_before, timeout)


def process_candidate_downloads(
    driver: webdriver.Chrome | None,
    candidate: dict[str, Any],
    output_dir: Path,
    temp_download_dir: Path,
    completed_keys: set[str],
    writer: csv.writer,
    headless: bool,
    download_wait: int,
) -> tuple[webdriver.Chrome | None, int, int, list[str]]:
    downloaded = 0
    skipped = 0
    errors: list[str] = []

    try:
        driver = navigate_with_retries(
            driver,
            candidate["profile_url"],
            temp_download_dir,
            headless,
            DEFAULT_PROFILE_RETRIES,
            DEFAULT_PAGE_TIMEOUT,
        )
    except RuntimeError as exc:
        writer.writerow(
            [
                candidate["name"],
                candidate["details"],
                candidate["election_subtype"],
                candidate["page"],
                candidate["row_index"],
                "",
                "",
                "",
                "",
                candidate["profile_url"],
                "LOAD_FAILED",
                datetime.now().isoformat(),
                "",
            ]
        )
        errors.append(str(exc))
        return driver, downloaded, skipped, errors

    downloads = extract_profile_downloads(driver.page_source)
    if not downloads:
        writer.writerow(
            [
                candidate["name"],
                candidate["details"],
                candidate["election_subtype"],
                candidate["page"],
                candidate["row_index"],
                "",
                "",
                "",
                "",
                candidate["profile_url"],
                "NO_PDF",
                datetime.now().isoformat(),
                "",
            ]
        )
        return driver, downloaded, skipped, errors

    total_affidavits = len(downloads)
    for position, item in enumerate(downloads, start=1):
        candidate_id = item["candidate_id"]
        affidavit_index = int(item["affidavit_index"])
        download_key = build_download_key(candidate, candidate_id, affidavit_index, item["pdf_token"])

        if download_key in completed_keys:
            skipped += 1
            continue

        target_path = final_affidavit_path(output_dir, candidate, candidate_id, affidavit_index, total_affidavits)
        if target_path.exists():
            completed_keys.add(download_key)
            skipped += 1
            writer.writerow(
                [
                    candidate["name"],
                    candidate["details"],
                    candidate["election_subtype"],
                    candidate["page"],
                    candidate["row_index"],
                    candidate_id,
                    affidavit_index,
                    target_path.name,
                    target_path.stat().st_size,
                    candidate["profile_url"],
                    "SKIPPED_EXISTS",
                    datetime.now().isoformat(),
                    download_key,
                ]
            )
            continue

        set_download_dir(driver, str(temp_download_dir))
        files_before = snapshot_files(temp_download_dir)
        downloaded_file: Path | None = None
        status = "OK"

        try:
            driver = navigate_with_retries(
                driver,
                item["download_url"],
                temp_download_dir,
                headless,
                2,
                DEFAULT_PAGE_TIMEOUT,
            )
            downloaded_file = wait_for_download(temp_download_dir, files_before, download_wait)
        except RuntimeError:
            downloaded_file = None

        if downloaded_file is None:
            driver, downloaded_file = fallback_click_download(
                driver,
                candidate,
                position,
                temp_download_dir,
                headless,
                download_wait,
            )

        if downloaded_file is None:
            status = "TIMEOUT"
            writer.writerow(
                [
                    candidate["name"],
                    candidate["details"],
                    candidate["election_subtype"],
                    candidate["page"],
                    candidate["row_index"],
                    candidate_id,
                    affidavit_index,
                    "",
                    "",
                    candidate["profile_url"],
                    status,
                    datetime.now().isoformat(),
                    download_key,
                ]
            )
            errors.append(f"download timeout for {download_key}")
            continue

        final_path = next_available_path(target_path)
        shutil.move(str(downloaded_file), final_path)
        file_size = final_path.stat().st_size
        completed_keys.add(download_key)
        downloaded += 1
        writer.writerow(
            [
                candidate["name"],
                candidate["details"],
                candidate["election_subtype"],
                candidate["page"],
                candidate["row_index"],
                candidate_id,
                affidavit_index,
                final_path.name,
                file_size,
                candidate["profile_url"],
                status,
                datetime.now().isoformat(),
                download_key,
            ]
        )

    return driver, downloaded, skipped, errors


def process_shard(shard: dict[str, Any], settings: dict[str, Any]) -> dict[str, Any]:
    output_dir = Path(settings["output_dir"])
    logs_dir = output_dir / "logs"
    progress_dir = output_dir / "progress"
    temp_root = output_dir / "tmp"
    logs_dir.mkdir(parents=True, exist_ok=True)
    progress_dir.mkdir(parents=True, exist_ok=True)
    temp_root.mkdir(parents=True, exist_ok=True)

    shard_id = int(shard["shard_id"])
    shard_log_file = logs_dir / f"download_log_shard_{shard_id:04d}.csv"
    shard_progress_file = progress_dir / f"shard_{shard_id:04d}.json"
    temp_download_dir = temp_root / f"shard_{shard_id:04d}"
    temp_download_dir.mkdir(parents=True, exist_ok=True)

    completed_keys = set(load_json(shard_progress_file, []))
    file_handle, writer = open_shard_writer(shard_log_file)

    driver: webdriver.Chrome | None = None
    downloaded = 0
    skipped = 0
    errors: list[str] = []
    processed_since_recycle = 0

    try:
        candidates_by_page: dict[int, list[dict[str, Any]]] = {}
        for candidate in shard["candidates"]:
            candidates_by_page.setdefault(int(candidate["page"]), []).append(candidate)

        for page in shard["pages"]:
            state_code = settings.get("state_code", "")
            phase = settings.get("phase", "1")
            const_id = settings.get("const_id", "")
            if state_code:
                page_url = get_listing_url_filtered(
                    shard["subtype_value"], int(page),
                    state_code=state_code,
                    phase=phase,
                    const_id=const_id,
                )
            else:
                page_url = get_listing_url(shard["subtype_value"], int(page))
            try:
                driver = navigate_with_retries(
                    driver,
                    page_url,
                    temp_download_dir,
                    bool(settings["headless"]),
                    int(settings["page_retries"]),
                    int(settings["page_timeout"]),
                )
            except RuntimeError as exc:
                errors.append(str(exc))
                continue

            page_candidates = extract_listing_candidates(
                driver.page_source,
                shard["election_subtype"],
                shard["subtype_value"],
                int(page),
            )
            page_candidates_by_row = {int(item["row_index"]): item for item in page_candidates}

            for manifest_candidate in candidates_by_page.get(int(page), []):
                candidate = page_candidates_by_row.get(int(manifest_candidate["row_index"]))
                if candidate is None:
                    errors.append(
                        f"missing row {manifest_candidate['row_index']} on page {page} for {manifest_candidate['name']}"
                    )
                    writer.writerow(
                        [
                            manifest_candidate["name"],
                            manifest_candidate["details"],
                            manifest_candidate["election_subtype"],
                            manifest_candidate["page"],
                            manifest_candidate["row_index"],
                            "",
                            "",
                            "",
                            "",
                            manifest_candidate.get("profile_url", ""),
                            "ROW_MISSING",
                            datetime.now().isoformat(),
                            "",
                        ]
                    )
                    continue

                driver, got, skipped_here, candidate_errors = process_candidate_downloads(
                    driver,
                    candidate,
                    output_dir,
                    temp_download_dir,
                    completed_keys,
                    writer,
                    bool(settings["headless"]),
                    int(settings["download_wait"]),
                )
                downloaded += got
                skipped += skipped_here
                errors.extend(candidate_errors)
                processed_since_recycle += 1
                file_handle.flush()

                if processed_since_recycle % int(settings["progress_save_every"]) == 0:
                    save_json(shard_progress_file, sorted(completed_keys))

                if processed_since_recycle >= int(settings["driver_recycle_every"]):
                    safe_quit_driver(driver)
                    driver = None
                    processed_since_recycle = 0

        save_json(shard_progress_file, sorted(completed_keys))
    finally:
        file_handle.close()
        safe_quit_driver(driver)

    return {
        "shard_id": shard_id,
        "downloaded": downloaded,
        "skipped": skipped,
        "errors": len(errors),
        "error_samples": errors[:10],
        "log_file": str(shard_log_file),
        "progress_file": str(shard_progress_file),
    }


def merge_worker_logs(output_dir: Path) -> None:
    logs_dir = output_dir / "logs"
    shard_logs = sorted(logs_dir.glob("download_log_shard_*.csv"))
    if not shard_logs:
        return

    with open(LOG_FILE, "w", newline="", encoding="utf-8") as out_handle:
        writer = None
        for shard_log in shard_logs:
            with open(shard_log, "r", newline="", encoding="utf-8") as in_handle:
                reader = csv.reader(in_handle)
                header = next(reader, None)
                if header is None:
                    continue
                if writer is None:
                    writer = csv.writer(out_handle)
                    writer.writerow(header)
                for row in reader:
                    writer.writerow(row)


def run_parallel_downloads(shards: list[dict[str, Any]], settings: dict[str, Any]) -> list[dict[str, Any]]:
    if not shards:
        return []

    if int(settings["workers"]) <= 1:
        results: list[dict[str, Any]] = []
        for shard in shards:
            result = process_shard(shard, settings)
            results.append(result)
        return results

    results: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=int(settings["workers"])) as pool:
        future_map = {pool.submit(process_shard, shard, settings): shard for shard in shards}
        for future in as_completed(future_map):
            shard = future_map[future]
            result = future.result()
            results.append(result)
            log.info(
                "Shard %s complete: downloaded=%d skipped=%d errors=%d",
                shard["shard_id"],
                result["downloaded"],
                result["skipped"],
                result["errors"],
            )
    return sorted(results, key=lambda item: item["shard_id"])


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Bulk download ECI affidavits")
    parser.add_argument("--workers", type=int, default=DEFAULT_WORKERS, help="parallel browser workers")
    parser.add_argument("--shard-pages", type=int, default=DEFAULT_SHARD_PAGES, help="listing pages per shard")
    parser.add_argument("--download-wait", type=int, default=DEFAULT_DOWNLOAD_WAIT, help="seconds to wait for each PDF")
    parser.add_argument("--page-timeout", type=int, default=DEFAULT_PAGE_TIMEOUT, help="seconds for page load timeout")
    parser.add_argument("--page-retries", type=int, default=DEFAULT_PAGE_RETRIES, help="retries for listing/profile loads")
    parser.add_argument("--driver-recycle-every", type=int, default=DEFAULT_DRIVER_RECYCLE_EVERY, help="recreate Chrome after N candidates per shard")
    parser.add_argument("--max-candidates", type=int, default=None, help="limit candidates collected from listings")
    parser.add_argument("--state", type=str, default=None, help="filter by state name (case-insensitive substring)")
    parser.add_argument("--constituency", type=str, default=None, help="filter by constituency name (case-insensitive substring)")
    parser.add_argument("--collect-only", action="store_true", help="only build candidates.json and exit")
    parser.add_argument("--download-only", action="store_true", help="skip collection and reuse candidates.json")
    parser.add_argument("--force-recollect", action="store_true", help="ignore cached candidates.json")
    parser.add_argument("--headful", action="store_true", help="show browser windows")
    parser.add_argument("--skip-prompts", action="store_true", help="run without interactive numeric filters")
    return parser.parse_args()


def normalize_text(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip().lower()


def prompt_numeric_choice(
    prompt: str,
    max_choice: int,
    allow_zero: bool = True,
    default_choice: int | None = None,
) -> int:
    minimum = 0 if allow_zero else 1
    while True:
        raw_value = input(prompt).strip()
        if raw_value == "" and default_choice is not None and minimum <= default_choice <= max_choice:
            return default_choice
        if raw_value.isdigit():
            numeric_value = int(raw_value)
            if minimum <= numeric_value <= max_choice:
                return numeric_value
        allowed_text = f"{minimum}-{max_choice}"
        print(f"  Please enter a number in the range {allowed_text}.")


def choose_from_menu(
    title: str,
    options: list[dict[str, Any]],
    allow_all: bool = True,
    default_choice: int | None = None,
) -> dict[str, Any] | None:
    print(f"\n{title}")
    if allow_all:
        print("  0) All")
    for index, option in enumerate(options, start=1):
        print(f"  {index}) {option['text']}")
    if default_choice is not None:
        print(f"  Press Enter for default: {default_choice}")

    choice = prompt_numeric_choice("> ", len(options), allow_zero=allow_all, default_choice=default_choice)
    if choice == 0:
        return None
    return options[choice - 1]


def ask_user_filters(
    skip_prompts: bool,
    headless: bool,
    cli_state: str | None = None,
    cli_constituency: str | None = None,
    cli_max_candidates: int | None = None,
) -> dict[str, Any]:
    # Non-interactive path: CLI args provided, or not a real TTY
    if skip_prompts or not sys.stdin.isatty() or cli_state is not None or cli_max_candidates is not None:
        state_filter = {"text": cli_state, "value": cli_state} if cli_state else None
        const_filter = {"text": cli_constituency, "value": cli_constituency} if cli_constituency else None
        return {
            "max_candidates": cli_max_candidates,
            "subtype": None,
            "state": state_filter,
            "phase": None,
            "constituency": const_filter,
        }

    print("\nEnter numeric filters. Use 0 for ALL where available.")
    while True:
        raw_total = input("1) Total candidates to collect (0 = all): ").strip()
        if raw_total == "0":
            max_candidates = None
            break
        if raw_total.isdigit() and int(raw_total) > 0:
            max_candidates = int(raw_total)
            break
        print("  Please enter 0 for all or a positive whole number.")

    driver: webdriver.Chrome | None = None
    try:
        print("\nFetching live filter menus from the website...")
        driver = prepare_filter_driver(headless=headless)
        subtypes = fetch_subtype_options(driver)
        subtype = choose_from_menu(
            "2) Election subtype (default: 1)",
            subtypes,
            allow_all=False,
            default_choice=1,
        )
        state = None
        phase = None
        constituency = None

        states = fetch_state_options(driver, subtype["value"])
        state = choose_from_menu("3) State", states, allow_all=True)
        if state:
            phases = fetch_phase_options(driver, subtype["value"], state["value"])
            if len(phases) == 1:
                phase = phases[0]
                print(f"\n4) Phase\n  1) {phase['text']} (auto-selected)")
            else:
                phase = choose_from_menu("4) Phase", phases, allow_all=True)
            if phase:
                constituencies = fetch_constituency_options(
                    driver,
                    subtype["value"],
                    state["value"],
                    phase["value"],
                )
                constituency = choose_from_menu("5) Constituency", constituencies, allow_all=True)

        return {
            "max_candidates": max_candidates,
            "subtype": subtype,
            "state": state,
            "phase": phase,
            "constituency": constituency,
        }
    finally:
        safe_quit_driver(driver)


def filter_candidates(
    candidates: list[dict[str, Any]],
    subtype_filter: dict[str, Any] | None,
    state_filter: dict[str, Any] | None,
    constituency_filter: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    filtered = candidates

    if subtype_filter:
        filtered = [
            item
            for item in filtered
            if item.get("subtype_value") == subtype_filter["value"]
        ]

    if state_filter:
        state_query = normalize_text(state_filter["text"])
        filtered = [
            item
            for item in filtered
            if state_query in normalize_text(item.get("state", ""))
            or state_query in normalize_text(item.get("constituency", ""))
            or state_query in normalize_text(item.get("details", ""))
        ]

    if constituency_filter:
        constituency_query = normalize_text(constituency_filter["text"])
        filtered = [
            item
            for item in filtered
            if constituency_query in normalize_text(item.get("constituency", ""))
            or constituency_query in normalize_text(item.get("details", ""))
        ]

    return filtered


def main() -> None:
    args = parse_args()
    start_time = datetime.now()
    user_filters = ask_user_filters(
        args.skip_prompts,
        headless=not args.headful,
        cli_state=args.state,
        cli_constituency=args.constituency,
        cli_max_candidates=args.max_candidates,
    )

    log.info("=" * 60)
    log.info("ECI Affidavit Downloader")
    log.info("Election: Assembly GEN-BYE-Election-MAR-MAY-2026")
    log.info("Output:   %s", OUTPUT_DIR.resolve())
    log.info("Workers:  %d", args.workers)
    log.info("Headless: %s", not args.headful)
    log.info("=" * 60)

    selected_subtype = user_filters["subtype"]
    selected_state = user_filters["state"]
    selected_phase = user_filters["phase"]
    selected_constituency = user_filters["constituency"]

    selected_subtype_values = None if selected_subtype is None else {selected_subtype["value"]}
    effective_max_candidates = user_filters["max_candidates"]
    effective_phase = "1"
    effective_const_id = ""
    state_code = ""  # resolved below when a state filter is given

    has_collection_filters = any(
        item is not None
        for item in (selected_subtype, selected_state, selected_phase, selected_constituency)
    )

    if args.download_only:
        candidates = load_json(CANDIDATES_FILE, [])
        if not candidates:
            raise SystemExit(f"No candidates file found at {CANDIDATES_FILE}")
    else:
        log.info("\n--- Phase 1: Collecting candidate list ---")

        if selected_state and selected_state.get("value") and selected_state["value"].startswith("S"):
            state_code = selected_state["value"]
            log.info("Using interactive state filter '%s' -> state code '%s'.", selected_state["text"], state_code)
        elif args.state:
            log.info("Resolving state code for '%s'...", args.state)
            state_code = lookup_state_code(args.state, headless=not args.headful) or ""
            if state_code:
                log.info("  Resolved '%s' -> state code '%s' (filtered collection).", args.state, state_code)
            else:
                log.warning("  Could not resolve state code for '%s'; collecting all states.", args.state)

        if selected_phase and selected_phase.get("value"):
            effective_phase = selected_phase["value"]

        if selected_constituency and selected_constituency.get("value"):
            effective_const_id = selected_constituency["value"]

        candidates = collect_candidates(
            headless=not args.headful,
            force_recollect=args.force_recollect or has_collection_filters or effective_max_candidates is not None,
            max_candidates=effective_max_candidates,
            state_code=state_code,
            phase=effective_phase,
            const_id=effective_const_id,
            subtype_values=selected_subtype_values,
        )

    if not candidates:
        raise SystemExit("No candidates found. Check connectivity or the target site.")

    candidates = filter_candidates(
        candidates,
        subtype_filter=user_filters["subtype"],
        state_filter=user_filters["state"],
        constituency_filter=user_filters["constituency"],
    )
    if not candidates:
        raise SystemExit("No candidates match the provided state/constituency filters.")

    log.info("Total candidates after filters: %d", len(candidates))
    if args.collect_only:
        log.info("Collect-only mode complete.")
        return

    log.info("\n--- Phase 2: Building page shards ---")
    shards = build_page_shards(candidates, max(1, args.shard_pages))
    log.info("Prepared %d shards.", len(shards))

    settings = {
        "output_dir": str(OUTPUT_DIR.resolve()),
        "workers": max(1, args.workers),
        "headless": not args.headful,
        "download_wait": max(10, args.download_wait),
        "page_timeout": max(10, args.page_timeout),
        "page_retries": max(1, args.page_retries),
        "driver_recycle_every": max(25, args.driver_recycle_every),
        "progress_save_every": PROGRESS_SAVE_EVERY,
        # Filtered URL params for process_shard re-fetching pages
        "state_code": state_code if not args.download_only else "",
        "phase": effective_phase,
        "const_id": effective_const_id,
    }

    log.info("\n--- Phase 3: Downloading affidavits ---")
    results = run_parallel_downloads(shards, settings)
    merge_worker_logs(OUTPUT_DIR)

    total_downloaded = sum(item["downloaded"] for item in results)
    total_skipped = sum(item["skipped"] for item in results)
    total_errors = sum(item["errors"] for item in results)

    elapsed = datetime.now() - start_time
    log.info("\n" + "=" * 60)
    log.info("DONE")
    log.info("  Candidates indexed : %d", len(candidates))
    log.info("  Page shards        : %d", len(shards))
    log.info("  Downloaded PDFs    : %d", total_downloaded)
    log.info("  Skipped            : %d", total_skipped)
    log.info("  Errors             : %d", total_errors)
    log.info("  Elapsed time       : %s", str(elapsed).split('.')[0])
    log.info("  Aggregate log      : %s", LOG_FILE.resolve())
    log.info("  Candidates file    : %s", CANDIDATES_FILE.resolve())
    log.info("=" * 60)

    for result in results:
        if result["error_samples"]:
            log.info("Shard %d sample errors: %s", result["shard_id"], " | ".join(result["error_samples"][:3]))


if __name__ == "__main__":
    from multiprocessing import freeze_support

    freeze_support()
    main()