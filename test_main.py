"""
Comprehensive unit tests for main.py – covers every pure-logic helper
without requiring a real browser, network, or Selenium driver.

Run with:
    python -m pytest test_main.py -v
or:
    python test_main.py
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import sys
import io
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch, mock_open, call

# ── Ensure main.py is importable even if OUTPUT_DIR can't be created ──────────
# main.py runs `OUTPUT_DIR.mkdir(exist_ok=True)` at import time.
# That's fine; the dir will exist after first import.
sys.path.insert(0, str(Path(__file__).parent))
import main  # noqa: E402  (after sys.path manipulation)


class TestSafeFilename(unittest.TestCase):
    def test_basic_clean(self):
        self.assertEqual(main.safe_filename("Hello World"), "Hello_World")

    def test_strips_special_chars(self):
        result = main.safe_filename("foo<bar>baz:qux")
        self.assertNotIn("<", result)
        self.assertNotIn(">", result)
        self.assertNotIn(":", result)

    def test_newlines_replaced(self):
        result = main.safe_filename("Line1\nLine2\r\nLine3")
        self.assertNotIn("\n", result)
        self.assertNotIn("\r", result)

    def test_truncated_to_150(self):
        long_name = "A" * 200
        self.assertEqual(len(main.safe_filename(long_name)), 150)

    def test_empty_string_fallback(self):
        self.assertEqual(main.safe_filename(""), "unknown_candidate")
        self.assertEqual(main.safe_filename("   "), "unknown_candidate")
        self.assertEqual(main.safe_filename("___"), "unknown_candidate")

    def test_collapses_repeated_underscores(self):
        result = main.safe_filename("a___b")
        self.assertEqual(result, "a_b")

    def test_strips_leading_trailing_underscores(self):
        result = main.safe_filename("_Hello_")
        self.assertFalse(result.startswith("_"))
        self.assertFalse(result.endswith("_"))

    def test_reserved_windows_name_is_avoided(self):
        self.assertEqual(main.safe_filename("CON"), "CON_file")
        self.assertEqual(main.safe_filename("nul"), "nul_file")

    def test_trailing_dots_and_spaces_are_removed(self):
        self.assertEqual(main.safe_filename("Report. "), "Report")

    def test_control_characters_are_removed(self):
        result = main.safe_filename("bad\x00name\x1ffile")
        self.assertEqual(result, "bad_name_file")


class TestLoadSaveJson(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_load_missing_file_returns_default(self):
        path = self.tmp / "nonexistent.json"
        self.assertEqual(main.load_json(path, []), [])

    def test_load_missing_file_returns_empty_dict_without_default(self):
        path = self.tmp / "nonexistent.json"
        self.assertEqual(main.load_json(path), {})

    def test_save_and_load_roundtrip(self):
        path = self.tmp / "data.json"
        data = {"key": [1, 2, 3], "name": "test"}
        main.save_json(path, data)
        loaded = main.load_json(path)
        self.assertEqual(loaded, data)

    def test_save_creates_parent_dirs(self):
        path = self.tmp / "nested" / "dir" / "data.json"
        main.save_json(path, {"x": 1})
        self.assertTrue(path.exists())

    def test_save_is_atomic_via_tmp(self):
        """save_json must write to a .tmp file first, then rename."""
        path = self.tmp / "atomic.json"
        main.save_json(path, [1, 2, 3])
        tmp_path = path.with_suffix(path.suffix + ".tmp")
        self.assertFalse(tmp_path.exists(), "Temp file should be gone after save")
        self.assertTrue(path.exists())

    def test_unicode_preserved(self):
        path = self.tmp / "unicode.json"
        data = {"name": "महाराष्ट्र"}
        main.save_json(path, data)
        loaded = main.load_json(path)
        self.assertEqual(loaded["name"], "महाराष्ट्र")


class TestParseLabelValuePairs(unittest.TestCase):
    def test_basic_pairs(self):
        lines = ["Name:", "Alice", "Party:", "ABC"]
        result = main.parse_label_value_pairs(lines)
        self.assertEqual(result["name"], "Alice")
        self.assertEqual(result["party"], "ABC")

    def test_non_label_line_skipped(self):
        lines = ["just a sentence", "Name:", "Bob"]
        result = main.parse_label_value_pairs(lines)
        self.assertEqual(result["name"], "Bob")
        self.assertNotIn("just a sentence", result)

    def test_trailing_label_no_value(self):
        lines = ["Age:"]
        result = main.parse_label_value_pairs(lines)
        self.assertEqual(result["age"], "")

    def test_spaces_in_key_become_underscores(self):
        lines = ["Candidate Name:", "John Doe"]
        result = main.parse_label_value_pairs(lines)
        self.assertIn("candidate_name", result)

    def test_empty_list(self):
        self.assertEqual(main.parse_label_value_pairs([]), {})


class TestGetListingUrl(unittest.TestCase):
    def test_url_format(self):
        url = main.get_listing_url("32-AC-GENERAL-3-60", 1)
        self.assertIn("CandidateCustomFilter", url)
        self.assertIn("electionType=32-AC-GENERAL-3-60", url)
        self.assertIn("election=32-AC-GENERAL-3-60", url)
        self.assertIn("page=1", url)

    def test_page_2(self):
        url = main.get_listing_url("32-AC-BYE-4-61", 2)
        self.assertIn("page=2", url)

    def test_base_url_prefix(self):
        url = main.get_listing_url("X", 1)
        self.assertTrue(url.startswith(main.BASE_URL))


class TestExtractListingCandidates(unittest.TestCase):
    def _make_row(self, name: str, profile_href: str, details: str = "") -> str:
        return f"""
        <tr>
          <td>
            <a href="{profile_href}">Profile</a>
            <div class="details-name">
              {name}
              {details}
            </div>
          </td>
        </tr>
        """

    def test_extracts_single_candidate(self):
        html = "<table><thead><tr><th>H</th></tr></thead><tbody>" + \
               self._make_row("Alice Kumar", "/show-profile?id=1") + \
               "</tbody></table>"
        results = main.extract_listing_candidates(html, "AC-GENERAL", "32-AC-GENERAL-3-60", 1)
        self.assertEqual(len(results), 1)
        self.assertIn("Alice", results[0]["name"])

    def test_deduplicates_by_profile_url(self):
        row = self._make_row("Bob", "/show-profile?id=2")
        html = f"<table><tr><th>H</th></tr>{row}{row}</table>"
        results = main.extract_listing_candidates(html, "AC-GENERAL", "val", 1)
        self.assertEqual(len(results), 1)

    def test_skips_rows_without_show_profile(self):
        html = """<table>
            <tr><th>Header</th></tr>
            <tr><td><a href="/other-link">Link</a></td></tr>
        </table>"""
        results = main.extract_listing_candidates(html, "AC-GENERAL", "val", 1)
        self.assertEqual(len(results), 0)

    def test_metadata_attached(self):
        row = self._make_row("Candidate X", "/show-profile?id=99")
        html = f"<table><tr><th>H</th></tr>{row}</table>"
        results = main.extract_listing_candidates(html, "AC-BYE", "32-AC-BYE-4-61", 5)
        self.assertEqual(results[0]["election_subtype"], "AC-BYE")
        self.assertEqual(results[0]["page"], 5)

    def test_empty_table_returns_empty_list(self):
        results = main.extract_listing_candidates("<table></table>", "T", "V", 1)
        self.assertEqual(results, [])


class TestExtractProfileDownloads(unittest.TestCase):
    def _make_page(self, tokens: list[str]) -> str:
        inputs = "".join(
            f'<input id="pdfUrl{i+1}" value="{tok}" />'
            for i, tok in enumerate(tokens)
        )
        return f"<html><body>{inputs}</body></html>"

    def test_single_affidavit(self):
        page = self._make_page(["abc123"])
        results = main.extract_profile_downloads(page)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["pdf_token"], "abc123")
        self.assertIn("abc123", results[0]["download_url"])

    def test_multiple_affidavits(self):
        page = self._make_page(["tok1", "tok2", "tok3"])
        results = main.extract_profile_downloads(page)
        self.assertEqual(len(results), 3)

    def test_skips_empty_tokens(self):
        page = '<html><body><input id="pdfUrl1" value="" /><input id="pdfUrl2" value="real" /></body></html>'
        results = main.extract_profile_downloads(page)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["pdf_token"], "real")

    def test_candidate_id_extracted(self):
        page = self._make_page(["tok"])
        results = main.extract_profile_downloads(page)
        self.assertEqual(results[0]["candidate_id"], "1")

    def test_empty_page(self):
        results = main.extract_profile_downloads("<html></html>")
        self.assertEqual(results, [])

    def test_affidavit_index_is_one_indexed(self):
        page = self._make_page(["a", "b"])
        results = main.extract_profile_downloads(page)
        self.assertEqual(results[0]["affidavit_index"], "1")
        self.assertEqual(results[1]["affidavit_index"], "2")


class TestBuildDownloadKey(unittest.TestCase):
    def test_key_includes_subtype(self):
        candidate = {"election_subtype": "AC-GENERAL", "page": 1, "row_index": 2}
        key = main.build_download_key(candidate, "cand42", 1, "token123")
        self.assertIn("AC-GENERAL", key)

    def test_key_includes_page_and_row(self):
        candidate = {"election_subtype": "T", "page": 7, "row_index": 3}
        key = main.build_download_key(candidate, "id1", 1, "tok")
        self.assertIn("p7", key)
        self.assertIn("r3", key)

    def test_key_includes_token_hash(self):
        candidate = {"election_subtype": "T", "page": 1, "row_index": 1}
        token = "mytoken"
        expected_hash = hashlib.sha1(token.encode()).hexdigest()[:16]
        key = main.build_download_key(candidate, "id1", 1, token)
        self.assertIn(expected_hash, key)

    def test_different_tokens_produce_different_keys(self):
        candidate = {"election_subtype": "T", "page": 1, "row_index": 1}
        key1 = main.build_download_key(candidate, "id1", 1, "token_A")
        key2 = main.build_download_key(candidate, "id1", 1, "token_B")
        self.assertNotEqual(key1, key2)


class TestSnapshotFiles(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_returns_filenames(self):
        (self.tmp / "a.pdf").touch()
        (self.tmp / "b.txt").touch()
        names = main.snapshot_files(self.tmp)
        self.assertIn("a.pdf", names)
        self.assertIn("b.txt", names)

    def test_missing_dir_returns_empty_set(self):
        result = main.snapshot_files(self.tmp / "nonexistent")
        self.assertEqual(result, set())


class TestWaitForDownload(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    @patch("main.time.sleep")
    @patch("main.time.time")
    def test_finds_new_pdf(self, mock_time, mock_sleep):
        pdf_path = self.tmp / "result.pdf"
        mock_time.side_effect = [0, 0.5, 1.5]  # start, check 1, check 2

        def create_pdf_on_second_sleep(_):
            pdf_path.write_bytes(b"%PDF-1.4")

        mock_sleep.side_effect = create_pdf_on_second_sleep

        files_before = set()
        result = main.wait_for_download(self.tmp, files_before, timeout=5)
        self.assertIsNotNone(result)
        self.assertEqual(result, pdf_path)

    @patch("main.time.sleep")
    @patch("main.time.time")
    def test_returns_none_on_timeout(self, mock_time, mock_sleep):
        # Simulate time always being past deadline
        mock_time.side_effect = [0, 100]
        result = main.wait_for_download(self.tmp, set(), timeout=1)
        self.assertIsNone(result)

    @patch("main.time.sleep")
    @patch("main.time.time")
    def test_ignores_non_pdf_files(self, mock_time, mock_sleep):
        (self.tmp / "partial.crdownload").touch()
        mock_time.side_effect = [0, 100]
        result = main.wait_for_download(self.tmp, set(), timeout=1)
        self.assertIsNone(result)


class TestNextAvailablePath(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_returns_original_if_not_exists(self):
        path = self.tmp / "file.pdf"
        self.assertEqual(main.next_available_path(path), path)

    def test_adds_dup1_suffix(self):
        path = self.tmp / "file.pdf"
        path.touch()
        result = main.next_available_path(path)
        self.assertEqual(result.name, "file_dup1.pdf")

    def test_increments_dup_counter(self):
        path = self.tmp / "file.pdf"
        path.touch()
        (self.tmp / "file_dup1.pdf").touch()
        result = main.next_available_path(path)
        self.assertEqual(result.name, "file_dup2.pdf")


class TestFinalAffidavitPath(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_single_affidavit_no_index_suffix(self):
        candidate = {
            "election_subtype": "AC-GENERAL",
            "name": "Alice",
            "details": "Party : | Gana Suraksha Party | Status : | Accepted | State : | Assam | Constituency : | BISWANATH | View more",
            "state": "Assam",
            "constituency": "BISWANATH",
        }
        path = main.final_affidavit_path(self.tmp, candidate, "42", 1, 1)
        self.assertNotIn("--1.pdf", path.name)
        self.assertTrue(path.name.endswith(".pdf"))
        self.assertEqual(
            path.name,
            "Alice--Gana_Suraksha_Party--Accepted--Assam--BISWANATH--id42.pdf",
        )

    def test_multiple_affidavits_adds_index(self):
        candidate = {
            "election_subtype": "AC-GENERAL",
            "name": "Alice",
            "details": "Party : | Gana Suraksha Party | Status : | Accepted | State : | Assam | Constituency : | BISWANATH | View more",
            "state": "Assam",
            "constituency": "BISWANATH",
        }
        path = main.final_affidavit_path(self.tmp, candidate, "42", 2, 3)
        self.assertEqual(
            path.name,
            "Alice--Gana_Suraksha_Party--Accepted--Assam--BISWANATH--id42--2.pdf",
        )

    def test_subtype_dir_created(self):
        candidate = {
            "election_subtype": "AC-GENERAL",
            "name": "Bob",
            "details": "Party : | Bharatiya Janata Party | Status : | Accepted | State : | Kerala | Constituency : | KATTAKKADA | View more",
            "state": "Kerala",
            "constituency": "KATTAKKADA",
        }
        path = main.final_affidavit_path(self.tmp, candidate, "7", 1, 1)
        self.assertTrue(path.parent.exists())
        self.assertEqual(path.parent.name, "AC-GENERAL")

    def test_missing_state_and_constituency_keep_name_only(self):
        candidate = {"election_subtype": "AC-GENERAL", "name": "Bob", "details": "", "state": "", "constituency": ""}
        path = main.final_affidavit_path(self.tmp, candidate, "7", 1, 1)
        self.assertEqual(path.name, "Bob--id7.pdf")


class TestExtractDetailValue(unittest.TestCase):
    def test_extracts_party(self):
        details = "Party : | Gana Suraksha Party | Status : | Accepted | State : | Assam"
        self.assertEqual(main.extract_detail_value(details, "Party"), "Gana Suraksha Party")

    def test_extracts_status(self):
        details = "Party : | Independent | Status : | Rejected | State : | Assam"
        self.assertEqual(main.extract_detail_value(details, "Status"), "Rejected")

    def test_missing_label_returns_empty(self):
        self.assertEqual(main.extract_detail_value("State : | Assam", "Party"), "")


class TestNormalizeText(unittest.TestCase):
    def test_lowercase(self):
        self.assertEqual(main.normalize_text("Hello World"), "hello world")

    def test_collapses_spaces(self):
        self.assertEqual(main.normalize_text("a  b   c"), "a b c")

    def test_strips(self):
        self.assertEqual(main.normalize_text("  foo  "), "foo")


class TestFilterCandidates(unittest.TestCase):
    def _make_candidates(self):
        return [
            {
                "name": "Alice",
                "election_subtype": "AC-GENERAL",
                "subtype_value": "32-AC-GENERAL-3-60",
                "state": "Maharashtra",
                "constituency": "12 - Pune",
                "details": "Maharashtra | 12 - Pune",
            },
            {
                "name": "Bob",
                "election_subtype": "AC-BYE",
                "subtype_value": "32-AC-BYE-4-61",
                "state": "Karnataka",
                "constituency": "5 - Bangalore",
                "details": "Karnataka | 5 - Bangalore",
            },
        ]

    def test_no_filters_returns_all(self):
        candidates = self._make_candidates()
        result = main.filter_candidates(candidates, None, None, None)
        self.assertEqual(len(result), 2)

    def test_subtype_filter(self):
        candidates = self._make_candidates()
        subtype_filter = {"value": "32-AC-GENERAL-3-60"}
        result = main.filter_candidates(candidates, subtype_filter, None, None)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["name"], "Alice")

    def test_state_filter(self):
        candidates = self._make_candidates()
        state_filter = {"text": "Karnataka"}
        result = main.filter_candidates(candidates, None, state_filter, None)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["name"], "Bob")

    def test_constituency_filter(self):
        candidates = self._make_candidates()
        const_filter = {"text": "Pune"}
        result = main.filter_candidates(candidates, None, None, const_filter)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["name"], "Alice")

    def test_combined_filters(self):
        candidates = self._make_candidates()
        subtype_filter = {"value": "32-AC-BYE-4-61"}
        const_filter = {"text": "Bangalore"}
        result = main.filter_candidates(candidates, subtype_filter, None, const_filter)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["name"], "Bob")

    def test_no_match_returns_empty(self):
        candidates = self._make_candidates()
        result = main.filter_candidates(candidates, {"value": "NOTHING"}, None, None)
        self.assertEqual(result, [])


class TestBuildPageShards(unittest.TestCase):
    def _make_candidates(self, subtype_name, subtype_value, pages_and_rows):
        """pages_and_rows: list of (page, row_index) tuples"""
        return [
            {
                "name": f"cand_{p}_{r}",
                "election_subtype": subtype_name,
                "subtype_value": subtype_value,
                "page": p,
                "row_index": r,
                "profile_url": f"/show-profile?p={p}&r={r}",
            }
            for p, r in pages_and_rows
        ]

    def setUp(self):
        # Redirect SHARD_MANIFEST_FILE writes to a temp dir
        self.tmp = Path(tempfile.mkdtemp())
        self._orig_manifest = main.SHARD_MANIFEST_FILE
        main.SHARD_MANIFEST_FILE = self.tmp / "page_shards.json"

    def tearDown(self):
        main.SHARD_MANIFEST_FILE = self._orig_manifest
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_single_shard_when_pages_fit(self):
        candidates = self._make_candidates("AC-G", "val1", [(1, 1), (1, 2), (2, 1)])
        shards = main.build_page_shards(candidates, shard_pages=10)
        self.assertEqual(len(shards), 1)

    def test_multiple_shards_when_pages_exceed_shard_size(self):
        pages_and_rows = [(p, 1) for p in range(1, 11)]  # 10 pages
        candidates = self._make_candidates("AC-G", "val1", pages_and_rows)
        shards = main.build_page_shards(candidates, shard_pages=3)
        self.assertEqual(len(shards), 4)  # ceil(10/3) = 4

    def test_candidates_sorted_by_row_within_shard(self):
        candidates = self._make_candidates("AC-G", "val1", [(1, 3), (1, 1), (1, 2)])
        shards = main.build_page_shards(candidates, shard_pages=10)
        rows = [c["row_index"] for c in shards[0]["candidates"]]
        self.assertEqual(rows, sorted(rows))

    def test_saves_manifest(self):
        candidates = self._make_candidates("AC-G", "val1", [(1, 1)])
        main.build_page_shards(candidates, shard_pages=10)
        self.assertTrue(main.SHARD_MANIFEST_FILE.exists())

    def test_shard_ids_are_sequential(self):
        pages_and_rows = [(p, 1) for p in range(1, 7)]
        candidates = self._make_candidates("AC-G", "val1", pages_and_rows)
        shards = main.build_page_shards(candidates, shard_pages=2)
        ids = [s["shard_id"] for s in shards]
        self.assertEqual(ids, list(range(1, len(shards) + 1)))


class TestOpenShardWriter(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_creates_file_with_header(self):
        log_file = self.tmp / "logs" / "shard_0001.csv"
        fh, writer = main.open_shard_writer(log_file)
        fh.close()
        with open(log_file, newline="", encoding="utf-8") as f:
            reader = csv.reader(f)
            header = next(reader)
        self.assertIn("candidate_name", header)
        self.assertIn("status", header)

    def test_appends_without_duplicate_header(self):
        log_file = self.tmp / "logs" / "shard_dup.csv"
        # First open: should write header
        fh1, w1 = main.open_shard_writer(log_file)
        w1.writerow(["Alice", "details", "AC-G", 1, 1, "id1", 1, "f.pdf", 1024, "url", "OK", "now", "key"])
        fh1.close()
        # Second open: should NOT write header again
        fh2, w2 = main.open_shard_writer(log_file)
        fh2.close()
        with open(log_file, newline="", encoding="utf-8") as f:
            rows = list(csv.reader(f))
        # Should be: 1 header + 1 data row = 2 rows total
        self.assertEqual(len(rows), 2)


class TestParseArgs(unittest.TestCase):
    def test_default_values(self):
        with patch("sys.argv", ["main.py"]):
            args = main.parse_args()
        self.assertEqual(args.workers, main.DEFAULT_WORKERS)
        self.assertEqual(args.shard_pages, main.DEFAULT_SHARD_PAGES)
        self.assertEqual(args.download_wait, main.DEFAULT_DOWNLOAD_WAIT)
        self.assertFalse(args.collect_only)
        self.assertFalse(args.download_only)
        self.assertFalse(args.force_recollect)
        self.assertFalse(args.headful)
        self.assertFalse(args.skip_prompts)

    def test_workers_flag(self):
        with patch("sys.argv", ["main.py", "--workers", "8"]):
            args = main.parse_args()
        self.assertEqual(args.workers, 8)

    def test_collect_only_flag(self):
        with patch("sys.argv", ["main.py", "--collect-only"]):
            args = main.parse_args()
        self.assertTrue(args.collect_only)

    def test_download_only_flag(self):
        with patch("sys.argv", ["main.py", "--download-only"]):
            args = main.parse_args()
        self.assertTrue(args.download_only)

    def test_headful_flag(self):
        with patch("sys.argv", ["main.py", "--headful"]):
            args = main.parse_args()
        self.assertTrue(args.headful)

    def test_skip_prompts_flag(self):
        with patch("sys.argv", ["main.py", "--skip-prompts"]):
            args = main.parse_args()
        self.assertTrue(args.skip_prompts)

    def test_max_candidates_default_none(self):
        with patch("sys.argv", ["main.py"]):
            args = main.parse_args()
        self.assertIsNone(args.max_candidates)

    def test_max_candidates_set(self):
        with patch("sys.argv", ["main.py", "--max-candidates", "10"]):
            args = main.parse_args()
        self.assertEqual(args.max_candidates, 10)

    def test_shard_pages(self):
        with patch("sys.argv", ["main.py", "--shard-pages", "50"]):
            args = main.parse_args()
        self.assertEqual(args.shard_pages, 50)

    def test_driver_recycle_every(self):
        with patch("sys.argv", ["main.py", "--driver-recycle-every", "100"]):
            args = main.parse_args()
        self.assertEqual(args.driver_recycle_every, 100)


class TestAskUserFilters(unittest.TestCase):
    def test_skip_prompts_returns_all_none(self):
        result = main.ask_user_filters(skip_prompts=True, headless=True)
        self.assertIsNone(result["max_candidates"])
        self.assertIsNone(result["subtype"])
        self.assertIsNone(result["state"])
        self.assertIsNone(result["phase"])
        self.assertIsNone(result["constituency"])

    def test_non_tty_returns_all_none(self):
        with patch("sys.stdin") as mock_stdin:
            mock_stdin.isatty.return_value = False
            result = main.ask_user_filters(skip_prompts=False, headless=True)
        self.assertIsNone(result["max_candidates"])


class TestPromptNumericChoice(unittest.TestCase):
    def test_valid_input(self):
        with patch("builtins.input", return_value="3"):
            result = main.prompt_numeric_choice("> ", 5)
        self.assertEqual(result, 3)

    def test_zero_allowed(self):
        with patch("builtins.input", return_value="0"):
            result = main.prompt_numeric_choice("> ", 5, allow_zero=True)
        self.assertEqual(result, 0)

    def test_below_range_retries(self):
        # First call returns invalid (if allow_zero=False, min is 1), second returns valid
        with patch("builtins.input", side_effect=["0", "1"]):
            result = main.prompt_numeric_choice("> ", 5, allow_zero=False)
        self.assertEqual(result, 1)

    def test_above_range_retries(self):
        with patch("builtins.input", side_effect=["10", "3"]):
            result = main.prompt_numeric_choice("> ", 5)
        self.assertEqual(result, 3)

    def test_non_digit_retries(self):
        with patch("builtins.input", side_effect=["abc", "2"]):
            result = main.prompt_numeric_choice("> ", 5)
        self.assertEqual(result, 2)


class TestChooseFromMenu(unittest.TestCase):
    OPTIONS = [
        {"text": "Option A", "value": "a"},
        {"text": "Option B", "value": "b"},
    ]

    def test_zero_returns_none(self):
        with patch("builtins.input", return_value="0"):
            result = main.choose_from_menu("Pick one", self.OPTIONS, allow_all=True)
        self.assertIsNone(result)

    def test_pick_first(self):
        with patch("builtins.input", return_value="1"):
            result = main.choose_from_menu("Pick one", self.OPTIONS)
        self.assertEqual(result["value"], "a")

    def test_pick_second(self):
        with patch("builtins.input", return_value="2"):
            result = main.choose_from_menu("Pick one", self.OPTIONS)
        self.assertEqual(result["value"], "b")

    def test_default_choice_used_on_empty_input(self):
        with patch("builtins.input", return_value=""):
            result = main.choose_from_menu("Pick one", self.OPTIONS, allow_all=False, default_choice=1)
        self.assertEqual(result["value"], "a")


class TestMergeWorkerLogs(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self._orig_log = main.LOG_FILE
        main.LOG_FILE = self.tmp / "download_log.csv"

    def tearDown(self):
        main.LOG_FILE = self._orig_log
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _write_shard_log(self, name: str, rows: list[list[str]], header: list[str]) -> Path:
        logs_dir = self.tmp / "logs"
        logs_dir.mkdir(parents=True, exist_ok=True)
        path = logs_dir / name
        with open(path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(header)
            for row in rows:
                writer.writerow(row)
        return path

    def test_merges_two_shard_logs(self):
        header = ["candidate_name", "status"]
        self._write_shard_log("download_log_shard_0001.csv", [["Alice", "OK"]], header)
        self._write_shard_log("download_log_shard_0002.csv", [["Bob", "OK"]], header)
        main.merge_worker_logs(self.tmp)
        with open(main.LOG_FILE, newline="", encoding="utf-8") as f:
            rows = list(csv.reader(f))
        # 1 header + 2 data rows
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0], header)

    def test_no_shard_logs_does_nothing(self):
        (self.tmp / "logs").mkdir(parents=True, exist_ok=True)
        main.merge_worker_logs(self.tmp)
        # LOG_FILE should not be created
        self.assertFalse(main.LOG_FILE.exists())

    def test_header_not_duplicated(self):
        header = ["candidate_name", "status"]
        self._write_shard_log("download_log_shard_0001.csv", [["A", "OK"]], header)
        self._write_shard_log("download_log_shard_0002.csv", [["B", "SKIP"]], header)
        main.merge_worker_logs(self.tmp)
        with open(main.LOG_FILE, newline="", encoding="utf-8") as f:
            rows = list(csv.reader(f))
        # Should have exactly 1 header row
        header_rows = [r for r in rows if r == header]
        self.assertEqual(len(header_rows), 1)


class TestSafeQuitDriver(unittest.TestCase):
    def test_none_driver_does_not_raise(self):
        main.safe_quit_driver(None)  # should not raise

    def test_quit_called_on_driver(self):
        mock_driver = MagicMock()
        main.safe_quit_driver(mock_driver)
        mock_driver.quit.assert_called_once()

    def test_exception_in_quit_suppressed(self):
        mock_driver = MagicMock()
        mock_driver.quit.side_effect = Exception("Session crashed")
        main.safe_quit_driver(mock_driver)  # should not raise


class TestCollectCandidatesCached(unittest.TestCase):
    """Test collect_candidates returns cached data when file exists."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self._orig_candidates_file = main.CANDIDATES_FILE
        main.CANDIDATES_FILE = self.tmp / "candidates.json"

    def tearDown(self):
        main.CANDIDATES_FILE = self._orig_candidates_file
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_returns_cached_when_file_exists(self):
        cached = [
            {"name": "Alice", "page": 1, "row_index": 1,
             "election_subtype": "AC-G", "subtype_value": "val",
             "profile_url": "/p1", "state": "", "constituency": "", "details": ""}
        ]
        main.save_json(main.CANDIDATES_FILE, cached)
        result = main.collect_candidates(headless=True, force_recollect=False, max_candidates=None)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["name"], "Alice")

    def test_max_candidates_limits_cached_results(self):
        cached = [
            {"name": f"C{i}", "page": 1, "row_index": i,
             "election_subtype": "AC-G", "subtype_value": "val",
             "profile_url": f"/p{i}", "state": "", "constituency": "", "details": ""}
            for i in range(10)
        ]
        main.save_json(main.CANDIDATES_FILE, cached)
        result = main.collect_candidates(headless=True, force_recollect=False, max_candidates=3)
        self.assertEqual(len(result), 3)


class TestRunParallelDownloads(unittest.TestCase):
    """Test the serial (workers=1) path without a real browser."""

    def test_empty_shards_returns_empty(self):
        result = main.run_parallel_downloads([], {"workers": 1})
        self.assertEqual(result, [])

    def test_serial_calls_process_shard_per_shard(self):
        fake_result = {"shard_id": 1, "downloaded": 2, "skipped": 0,
                       "errors": 0, "error_samples": [], "log_file": "", "progress_file": ""}
        shards = [{"shard_id": 1}, {"shard_id": 2}]
        settings = {"workers": 1}

        with patch.object(main, "process_shard", return_value=fake_result) as mock_ps:
            results = main.run_parallel_downloads(shards, settings)

        self.assertEqual(mock_ps.call_count, 2)
        self.assertEqual(len(results), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
