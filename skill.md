# ECI Affidavit Bulk Downloader — Skill

## What this skill does
You are an expert at downloading candidate affidavit PDFs from the Election Commission of India (ECI) portal at https://affidavit.eci.gov.in for the **Assembly GEN-BYE-Election-MAR-MAY-2026**.

When the user asks you to download affidavits, run the downloader or check results, follow the steps below exactly.

---

## Project location
All code lives in: `d:\Election\`
- `main.py` — core downloader (Selenium + requests)
- `streamlit_app.py` — web UI (run with `streamlit run streamlit_app.py`)
- `clear_cache.py` — wipe all output files
- `affidavits/` — all output (PDFs, logs, progress)

Python executable: use the venv at `d:/Election/.venv/Scripts/python.exe` if it exists, otherwise `python`.

---

## Common user requests → exact commands

### "Download N affidavits from [State]"
```powershell
cd d:\Election
python main.py --state "Kerala" --max-affidavits 10 --workers 1 --skip-prompts --headful --page-timeout 45 --download-wait 60 --shard-pages 5 --force-recollect
```
Replace `Kerala` with any of: Assam, Kerala, Puducherry, Tamil Nadu, West Bengal.
Replace `10` with the desired count.

### "Download all Kerala affidavits"
```powershell
python main.py --state Kerala --workers 2 --skip-prompts --headful --page-timeout 45 --download-wait 60
```

### "Just collect candidates, don't download"
```powershell
python main.py --state Kerala --collect-only --skip-prompts --headful
```

### "Skip collection, just download from existing candidates.json"
```powershell
python main.py --download-only --max-affidavits 20 --workers 1 --skip-prompts --headful --download-wait 60
```

### "Clear all cache and downloaded files"
```powershell
python clear_cache.py
```

### "Show what would be deleted without deleting"
```powershell
python clear_cache.py --dry-run
```

### "Open the web UI"
```powershell
streamlit run streamlit_app.py
```

### "Run tests"
```powershell
python -m pytest test_main.py -v
```

---

## CLI flags reference

| Flag | Default | Description |
|------|---------|-------------|
| `--state TEXT` | (all) | Filter by state name, e.g. `Kerala` |
| `--max-affidavits N` | unlimited | Stop after downloading N PDFs |
| `--max-candidates N` | unlimited | Limit candidates collected |
| `--workers N` | 4 | Parallel Chrome browser instances |
| `--shard-pages N` | 25 | Listing pages per shard |
| `--download-wait N` | 90 | Seconds to wait for each PDF download |
| `--page-timeout N` | 30 | Seconds for page load timeout |
| `--page-retries N` | 3 | Retries for failed page loads |
| `--driver-recycle-every N` | 250 | Recycle Chrome after N candidates |
| `--collect-only` | false | Only collect candidates.json, don't download |
| `--download-only` | false | Skip collection, use existing candidates.json |
| `--force-recollect` | false | Re-scrape even if candidates.json exists |
| `--headful` | false | Show Chrome windows (needed on Windows without VDisplay) |
| `--skip-prompts` | false | Non-interactive: skip TTY filter menus |
| `--constituency TEXT` | (all) | Further filter by constituency |

---

## Output structure
```
affidavits/
  candidates.json          ← all collected candidate metadata
  page_shards.json         ← page shard assignments
  download_log.csv         ← per-PDF download record (name, status, size, key)
  downloader.log           ← runtime log
  AC-GENERAL/              ← affidavit PDFs (general election)
    CANDIDATE_NAME_idXXX.pdf
  AC-BYE/                  ← affidavit PDFs (bye-election)
  logs/
    download_log_shard_NNNN.csv  ← per-shard logs (merged into download_log.csv)
  progress/
    shard_NNNN.json        ← resumable download keys per shard
  tmp/                     ← Chrome temp download dirs
```

---

## How state filtering works (important)
- The ECI portal does NOT filter by state in the default listing URL
- `main.py` resolves the state name to an ECI state code (e.g. Kerala → `S11`)  
  via the filter dropdown using Selenium
- It then uses `?states=S11&phase=1` GET params on the listing URL
- This returns **only Kerala candidates** — no scanning all 16,000+ records

State codes discovered in this election:
| State | Code |
|-------|------|
| Assam | S03 |
| Kerala | S11 |
| Puducherry | U07 |
| Tamil Nadu | S22 |
| West Bengal | S25 |

---

## How to check results

### Count downloaded PDFs
```powershell
(Get-ChildItem -Recurse d:\Election\affidavits\AC-GENERAL -Filter "*.pdf").Count
```

### List PDF names and sizes
```powershell
Get-ChildItem -Recurse d:\Election\affidavits\AC-GENERAL -Filter "*.pdf" | Select-Object Name, @{n='SizeKB';e={[math]::Round($_.Length/1KB,1)}}
```

### View download log
```powershell
Import-Csv d:\Election\affidavits\download_log.csv | Format-Table candidate_name, status, filename -AutoSize
```

### Check candidates count in cache
```powershell
python -c "import json; d=json.load(open('affidavits/candidates.json')); print(len(d), 'candidates')"
```

---

## Troubleshooting

| Problem | Fix |
|---------|-----|
| `SessionNotCreatedException: DevToolsActivePort` | Kill all Chrome: `Get-Process chrome,chromedriver -EA SilentlyContinue \| Stop-Process -Force` |
| `Kerala matched: 0` on every page | State label parsing broken — check `parse_label_value_pairs` handles `"State :"` format |
| Download timeout for every PDF | Increase `--download-wait` to 120+ and `--page-timeout` to 60 |
| Re-running skips all files | Delete progress dir: `Remove-Item -Recurse affidavits\progress` |
| clear_cache.py can't delete downloader.log | Normal — file locked by logging. Script truncates it to 0 bytes automatically |
| `No candidates match` error | Wrong state spelling or state not in this election cycle |

---

## Prerequisites check
```powershell
# Python packages
python -m pip show selenium beautifulsoup4 streamlit
# Chrome + ChromeDriver must be installed and on PATH
chromedriver --version
```

---

## Architecture summary
1. **Phase 1 – Collection**: Selenium opens ECI listing pages with `?states=S11` filter. `extract_listing_candidates()` parses `<div class="details-name">` for name/state/constituency/profile_url.
2. **Phase 2 – Sharding**: `build_page_shards()` groups candidates by listing page into worker-sized chunks.
3. **Phase 3 – Download**: `process_shard()` navigates each candidate's profile, finds `<input id="pdfUrlN">` token, constructs `affidavit-pdf-download/{token}` URL, and waits for PDF to land in the temp dir. Falls back to clicking the download button if URL navigation fails.
4. **Resumability**: progress keys (SHA1 of token) are saved per shard in `affidavits/progress/`. Re-running skips already-downloaded files.
