# ECI Affidavit Bulk Downloader — Complete Specification

## 1. Objective

Build a Python script that **bulk-downloads all ~16,225 candidate affidavit PDFs** from the Election Commission of India's Affidavit portal for the **"Assembly GEN-BYE-Election-MAR-MAY-2026"** election.

The affidavits are public documents filed by candidates contesting elections. Each candidate has at least one affidavit PDF (some have two). The script must handle pagination, session management, file naming, deduplication, and resume-on-failure.

---

## 2. Website Overview

| Property          | Value |
|-------------------|-------|
| **Base URL**      | `https://affidavit.eci.gov.in` |
| **Framework**     | Laravel (PHP), server-side rendered HTML |
| **CDN / WAF**     | Akamai (TLS fingerprinting, bot detection) |
| **Session Cookies** | `XSRF-TOKEN`, `laravel_session`, `Affidavit`, `RT` |
| **JS Libraries**  | jQuery, Bootstrap, DataTables |

> [!IMPORTANT]
> The site is protected by **Akamai WAF** which blocks plain `requests` / `urllib` calls with 403 Forbidden — even with correct cookies and User-Agent. **Selenium (or Playwright) must be used** for all page navigation. The WAF performs TLS fingerprinting that Python HTTP libraries cannot replicate.

---

## 3. Website Architecture — Complete URL Map

### 3.1 Entry Page (Candidate Affidavit Search)

```
GET https://affidavit.eci.gov.in/candidate-affidavit
```

This page contains **five cascading dropdown filters** (selecting one populates the next):

| # | Dropdown ID     | Name           | Purpose                         | Example Values |
|---|----------------|----------------|----------------------------------|----------------|
| 1 | `electionType` | `electionType` | Top-level election selector      | `32-AC-GENERAL-3-60` = "Assembly GEN-BYE-Election-MAR-MAY-2026" |
| 2 | `election`     | `election`     | Sub-type (General vs Bye)        | `32-AC-GENERAL-3-60` = "AC - GENERAL", `32-AC-BYE-4-61` = "AC - BYE" |
| 3 | `states`       | `states`       | State filter                     | `S03` = Assam, `S11` = Kerala, `S22` = Tamil Nadu, `S25` = West Bengal, `U07` = Puducherry |
| 4 | `phase`        | `phase`        | Election phase                   | (dynamic, often empty) |
| 5 | `constId`      | `constId`      | Constituency                     | (dynamic, based on state) |

After selecting filters and clicking the **"Filter"** button, the page POSTs a form to:

```
POST https://affidavit.eci.gov.in/CandidateCustomFilter
     Form data: _token={csrf_token}   (hidden input)
```

The page also has **status filter buttons** showing counts:

| Button      | Count  |
|-------------|--------|
| All         | 16,225 |
| Accepted    | 12,237 |
| Rejected    | 3,117  |
| Withdrawn   | 871    |
| Contesting  | 8,848  |

### 3.2 Listing Page (Paginated Candidate List)

```
GET https://affidavit.eci.gov.in/CandidateCustomFilter
    ?electionType=32-AC-GENERAL-3-60
    &election=32-AC-GENERAL-3-60          ← or 32-AC-BYE-4-61
    &page={N}                              ← 1-indexed
```

- **10 candidates per page**
- For ~16,225 candidates, there are roughly **1,623 pages** (split across AC-GENERAL and AC-BYE)
- Each candidate row is a `<tr>` inside a `<table>` (first `<tr>` is the header "List of Candidates")
- Pagination is indicated by "Showing X to Y" text on the page

#### HTML Structure of a Candidate Row

```html
<tr>
  <td class="text-center">
    <div class="img-bx">
      <a href="https://affidavit.eci.gov.in/show-profile/{ENCRYPTED_TOKEN}" target="_blank">
        <img src="https://suvidha.eci.gov.in/ac/public/uploads2/candprofile/E32/2026/AC/s25/PHOTO.jpg" class="het-90">
      </a>
    </div>
  </td>
  <td>
    <div class="details-name">
      <!-- Contains candidate name, party, constituency, etc. as text lines -->
      TAPAS MONDAL
      AITC
      178 - Egra (SC)
      ...
    </div>
  </td>
</tr>
```

**Key data extractable from listing page:**
- **Profile URL**: from `<a href="...show-profile/{token}...">`  (each row has 2 identical links — image + name)
- **Candidate name**: first line of `.details-name` div
- **Party, constituency**: subsequent lines of `.details-name` div
- **Photo URL**: from `<img src="https://suvidha.eci.gov.in/...">`

### 3.3 Profile Page (Candidate Detail)

```
GET https://affidavit.eci.gov.in/show-profile/{ENCRYPTED_TOKEN}
```

The `{ENCRYPTED_TOKEN}` is a **5-segment base64-encoded Laravel encrypted string** separated by `/`. Each segment is a JSON object with `iv`, `value`, `mac`, `tag` fields. These tokens are **session-specific** — a token generated in one session won't work in another (returns 500).

#### Hidden Form Fields on Profile Page

The profile page contains critical hidden `<input>` elements inside a modal (`#affidavit`):

```html
<input id="pdfUrl19527"                 name="pdfUrl"  type="hidden" value="{ENCRYPTED_PDF_TOKEN}">
<input id="candidate_affidavit_idHidden"               type="hidden" value="19527">
<input id="nomidHidden"                                type="hidden" value="18239">
<input id="consTypedHidden"                            type="hidden" value="AC">
<input id="electionTypehidden"                         type="hidden" value="3">
<input id="electionIdhidden"                           type="hidden" value="32">
<input id="db_name"                                    type="hidden" value="suvidha_ac_2026_05_e32">
```

| Field | Purpose |
|-------|---------|
| `pdfUrl{candidateId}` | **Encrypted token** for the PDF file — this is the key to downloading |
| `candidate_affidavit_idHidden` | Numeric candidate ID (e.g., `19527`) |
| `nomidHidden` | Nomination ID |
| `consTypedHidden` | Constituency type (`AC` for Assembly) |
| `electionIdhidden` | Election ID (`32`) |
| `db_name` | Database name (`suvidha_ac_2026_05_e32`) |

Also on the page:
```html
<meta name="csrf-token" content="{CSRF_TOKEN}">
```

And a JS variable:
```javascript
var APP_URL = "https:\/\/affidavit.eci.gov.in"
```

> [!NOTE]
> Some candidates may have **multiple** `pdfUrl` inputs (multiple affidavits). The input ID pattern is `pdfUrl{candidateId}` — there may be more than one if the candidate filed amended affidavits.

### 3.4 Download Mechanism — `increaseDownloadCount()` Function

The "Download" button on the profile page is:

```html
<button onclick="return increaseDownloadCount(19527);">Download</button>
```

The **complete JavaScript source** of this function (extracted from `/js/common.js`):

```javascript
function increaseDownloadCount(candidateid) {
  var nomid = $("#nomidHidden").val();
  var consType = $("#consTypedHidden").val();
  var electionId = $("#electionIdhidden").val();
  var db_name = $("#db_name").val();
  var pdfUrl = $("#pdfUrl" + candidateid).val();
  var csrf_token = $('meta[name="csrf-token"]').attr('content');
  
  jQuery.ajax({
    type: 'POST',
    url: APP_URL + "/increaseDownloadCount",
    data: {
      _token: csrf_token,
      nomid: nomid,
      candidateid: candidateid,
      db_name: db_name,
      electionId: electionId,
      consType: consType
    },
    success: function (data) {
      $('#updateCount' + candidateid).html(data);
      window.location.href = APP_URL + "/affidavit-pdf-download/" + pdfUrl;
    },
    error: function (data, textStatus, errorThrown) {
      // do nothing
    }
  });
}
```

**What happens when Download is clicked:**
1. JS collects hidden field values from the page
2. **POST** to `https://affidavit.eci.gov.in/increaseDownloadCount` with CSRF token and candidate metadata (this just increments a counter)
3. On success, **redirect** to `https://affidavit.eci.gov.in/affidavit-pdf-download/{pdfUrl}` which triggers the actual PDF file download

### 3.5 PDF Download URL

```
GET https://affidavit.eci.gov.in/affidavit-pdf-download/{ENCRYPTED_PDF_TOKEN}
```

- Returns `Content-Type: application/pdf`
- Returns `Content-Disposition: attachment; filename=Affidavit-{timestamp}.pdf`
- Typical file size: **5-10 MB** per PDF
- The `{ENCRYPTED_PDF_TOKEN}` is the value from the `pdfUrl{id}` hidden input on the profile page

> [!WARNING]
> This URL is **blocked by Akamai** when accessed via `requests`. It only works via Selenium browser navigation. The server responds with the PDF as a file download when navigated to by a real browser.

---

## 4. Election Sub-Types

The "Assembly GEN-BYE-Election-MAR-MAY-2026" election has **two sub-categories**:

| Sub-Type | Dropdown Value | Description |
|----------|---------------|-------------|
| AC - GENERAL | `32-AC-GENERAL-3-60` | General Assembly elections |
| AC - BYE | `32-AC-BYE-4-61` | Bye-elections |

Both must be scraped to get all 16,225 candidates.

### States Covered

| Code | State |
|------|-------|
| `S03` | Assam |
| `S11` | Kerala |
| `U07` | Puducherry |
| `S22` | Tamil Nadu |
| `S25` | West Bengal |

---

## 5. Verified Working Approach (Tested and Confirmed)

### What Works

| Step | Method | Status |
|------|--------|--------|
| Listing pages | Selenium `driver.get(URL)` | Works |
| Profile pages | Selenium `driver.get(URL)` | Works |
| PDF download (button click) | Selenium `button.click()` | **Works — 8MB PDF downloaded in ~5s** |
| PDF download (direct URL) | Selenium `driver.get(download_url)` | Works (via CDP download behavior) |
| Listing pages | Python `requests` | 403 Forbidden (Akamai blocks) |
| Profile pages | Python `requests` | 500 / 403 |
| PDF download | Python `requests` | 403 Forbidden |

### Selenium Configuration Required

```python
from selenium import webdriver
from selenium.webdriver.chrome.options import Options

options = Options()
options.add_argument('--headless')
options.add_argument('--disable-gpu')
options.add_argument('--no-sandbox')
options.add_argument('user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                     'AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36')

# Configure download directory
prefs = {
    'download.default_directory': DOWNLOAD_DIR,
    'download.prompt_for_download': False,
    'download.directory_upgrade': True,
    'plugins.always_open_pdf_externally': True,
}
options.add_experimental_option('prefs', prefs)

driver = webdriver.Chrome(options=options)

# Enable downloads in headless mode (REQUIRED)
driver.execute_cdp_cmd('Page.setDownloadBehavior', {
    'behavior': 'allow',
    'downloadPath': DOWNLOAD_DIR
})
```

### Verified Download Flow (Code)

```python
# 1. Navigate to profile page
driver.get(profile_url)
time.sleep(3)

# 2. Find the download button
buttons = driver.find_elements(By.TAG_NAME, 'button')
for btn in buttons:
    onclick = btn.get_attribute('onclick') or ''
    if 'increaseDownloadCount' in onclick:
        # 3. Record files before download
        files_before = set(os.listdir(DOWNLOAD_DIR))
        
        # 4. Click download
        btn.click()
        
        # 5. Wait for new PDF file to appear
        for _ in range(30):
            time.sleep(1)
            files_now = set(os.listdir(DOWNLOAD_DIR))
            new_files = [f for f in (files_now - files_before)
                        if f.endswith('.pdf')]
            if new_files:
                # 6. Rename file
                old_path = os.path.join(DOWNLOAD_DIR, new_files[0])
                new_path = os.path.join(DOWNLOAD_DIR, f"{candidate_name}.pdf")
                os.rename(old_path, new_path)
                break
```

---

## 6. Implementation Plan

### Phase 1: Collect All Candidate Profile URLs

**Goal:** Iterate through all paginated listing pages and extract every candidate's profile URL + metadata.

```
For each election sub-type in [AC-GENERAL, AC-BYE]:
    page = 1
    while True:
        url = BASE_URL/CandidateCustomFilter?electionType=32-AC-GENERAL-3-60
                       &election={subtype_value}&page={page}
        driver.get(url)
        
        Parse HTML -> extract from each <tr>:
            - profile_url  (from <a href="...show-profile/...">)
            - candidate_name (from .details-name div, first line)
            - party, constituency (from .details-name div, subsequent lines)
        
        If no candidate rows found -> break (last page reached)
        page += 1
```

**Output:** A JSON/CSV file with all ~16,225 entries: `{profile_url, name, party, constituency, election_subtype}`

**Estimated time:** ~1,623 pages x 3 seconds = **~80 minutes**

### Phase 2: Download All Affidavits

**Goal:** For each candidate, visit their profile page, click the Download button, and save the PDF.

```
For each candidate in collected list:
    If already downloaded (check progress file) -> skip
    
    driver.get(candidate.profile_url)
    Wait for page load
    
    Find button with onclick containing "increaseDownloadCount"
    Record files in download directory
    Click button
    Wait for new .pdf file to appear (timeout 30s)
    
    Rename file: Affidavit-{timestamp}.pdf -> {safe_candidate_name}_id{candidate_id}.pdf
    
    Save progress checkpoint every N candidates
```

**Estimated time:** ~16,225 candidates x 8 seconds = **~36 hours**

### Phase 3 (Optional): Parallel Browsers

To speed up Phase 2, run **multiple Selenium browser instances** in parallel using Python's `ThreadPoolExecutor` or `multiprocessing`. Each browser handles a slice of the candidate list.

**With 5 parallel browsers:** ~36 hours / 5 = **~7 hours**

---

## 7. Key Technical Considerations

### File Naming

Downloaded PDFs are named `Affidavit-{unix_timestamp}.pdf` by the server. Must be renamed to identify the candidate. Suggested format:

```
{CandidateName}_id{CandidateID}.pdf
```

Example: `TAPAS_MONDAL_id19527.pdf`

### Resume / Checkpoint Support

- Maintain a `progress.json` file with the set of already-processed profile URLs
- On restart, skip any candidate whose profile URL is in the progress set
- Save progress every 50 candidates

### Multiple Affidavits Per Candidate

Some candidates have **multiple** `<input id="pdfUrl{id}">` elements. Each represents a separate affidavit. The script should:
- Check for multiple `pdfUrl` inputs
- Download buttons may also be multiple (one per affidavit)
- Name files with a suffix: `{name}_id{id}_1.pdf`, `{name}_id{id}_2.pdf`

### Session Expiry

Laravel sessions expire after ~2 hours of inactivity. For long runs:
- Periodically refresh the session by navigating to the main page
- Every ~500 candidates, do a fresh page load of `/candidate-affidavit`

### Error Handling

| Error | Cause | Recovery |
|-------|-------|----------|
| No download button found | Page structure changed or load timeout | Log and skip |
| Download timeout (30s+) | Large file or slow server | Retry once, then skip |
| Page load error | Network issue | Retry 3 times with backoff |
| Stale profile URL | Session expired | Refresh session, re-collect URL from listing page |

### Rate Limiting / Politeness

- Add 0.5-1 second delay between page loads
- Add 0.5 second delay between downloads
- The site has no robots.txt restriction on these pages
- Total estimated bandwidth: 16,225 x 8 MB = **~127 GB**

---

## 8. Output Structure

```
affidavits/
  AC-GENERAL/
    TAPAS_MONDAL_id19527.pdf
    TAPAN_MAITY_id19528.pdf
    MUNSURA_BEGUM_id19530.pdf
    ... (~15,000+ files)
  AC-BYE/
    CANDIDATE_NAME_id12345.pdf
    ...
  download_log.csv          <- full log of all downloads
  progress.json             <- resume checkpoint
  downloader.log            <- runtime logs
```

### download_log.csv Columns

| Column | Description |
|--------|-------------|
| `candidate_name` | Full name |
| `party` | Political party |
| `constituency` | Constituency name + number |
| `election_subtype` | AC-GENERAL or AC-BYE |
| `candidate_id` | Numeric ID from profile page |
| `filename` | Saved PDF filename |
| `file_size_bytes` | Downloaded file size |
| `profile_url` | Full show-profile URL |
| `status` | OK, FAILED, NO_PDF, SKIPPED |
| `timestamp` | ISO timestamp of download |

---

## 9. Dependencies

```
pip install selenium beautifulsoup4 webdriver-manager
```

- **Python 3.10+**
- **Google Chrome** (installed on system)
- **ChromeDriver** (auto-managed by webdriver-manager, or manually matched to Chrome version)
- **Disk space:** ~130 GB for all PDFs
- **Time:** 7-36 hours depending on parallelism

---

## 10. Quick Reference — All URLs

| Purpose | URL Pattern |
|---------|-------------|
| Main page | `https://affidavit.eci.gov.in/candidate-affidavit` |
| Filtered listing | `https://affidavit.eci.gov.in/CandidateCustomFilter?electionType={EL_TYPE}&election={SUB_TYPE}&page={N}` |
| Candidate profile | `https://affidavit.eci.gov.in/show-profile/{5_SEGMENT_ENCRYPTED_TOKEN}` |
| Download counter POST | `POST https://affidavit.eci.gov.in/increaseDownloadCount` |
| PDF download | `https://affidavit.eci.gov.in/affidavit-pdf-download/{ENCRYPTED_PDF_TOKEN}` |
| Common JS file | `https://affidavit.eci.gov.in/js/common.js` |

---

## 11. Quick Reference — All IDs and Selectors

| Element | Selector | Purpose |
|---------|----------|---------|
| Election dropdown | `#electionType` | Select "Assembly GEN-BYE-Election-MAR-MAY-2026" |
| Sub-type dropdown | `#election` | Select "AC - GENERAL" or "AC - BYE" |
| State dropdown | `#states` | Filter by state (optional) |
| Phase dropdown | `#phase` | Filter by phase (optional) |
| Constituency dropdown | `#constId` | Filter by constituency (optional) |
| Filter button | `button` with text "Filter" | Submit filters |
| Candidate row | `table tr` (skip first header row) | Each candidate |
| Profile link | `a[href*="show-profile"]` | Link to candidate detail page |
| Candidate name | `.details-name` div | First line = name |
| PDF URL token | `input[id^="pdfUrl"]` | Hidden input with encrypted PDF path |
| Candidate ID | `#candidate_affidavit_idHidden` | Numeric candidate ID |
| Download button | `button[onclick*="increaseDownloadCount"]` | Triggers PDF download |
| CSRF token | `meta[name="csrf-token"]` | Laravel CSRF token |
