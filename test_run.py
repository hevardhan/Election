"""Quick test of the downloader with just 3 candidates."""
import sys
sys.path.insert(0, r'd:\Election')

# Patch the config before importing
import main as m
m.MAX_CANDIDATES = 3
m.OUTPUT_DIR = m.Path("affidavits_test")
m.LOG_FILE = m.OUTPUT_DIR / "download_log.csv"
m.PROGRESS_FILE = m.OUTPUT_DIR / "progress.json"
m.OUTPUT_DIR.mkdir(exist_ok=True)

m.main()
