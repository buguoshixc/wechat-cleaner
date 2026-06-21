"""Tests for scanner.py — WeChat duplicate pattern detection."""

from pathlib import Path
from wechat_dedup.scanner import (
    parse_filename,
    scan_directory,
    determine_keep_and_candidates,
    discover_wechat_paths,
)


class TestParseFilename:
    """Tests for the parse_filename function."""

    def test_standard_duplicate(self):
        """Standard pattern: name(N).ext"""
        result = parse_filename(Path("report(1).pdf"))
        assert result is not None
        assert result["base"] == "report"
        assert result["index"] == 1
        assert result["ext"] == ".pdf"
        assert result["canonical"] == "report.pdf"

    def test_no_extension(self):
        """File without extension: name(N)"""
        result = parse_filename(Path("file(3)"))
        assert result is not None
        assert result["base"] == "file"
        assert result["index"] == 3
        assert result["ext"] == ""
        assert result["canonical"] == "file"

    def test_chinese_filename(self):
        """Chinese characters in filename."""
        result = parse_filename(Path("报告(5).pdf"))
        assert result is not None
        assert result["base"] == "报告"
        assert result["index"] == 5
        assert result["canonical"] == "报告.pdf"

    def test_multiple_digits(self):
        """Multi-digit index like (123)."""
        result = parse_filename(Path("photo(123).jpg"))
        assert result is not None
        assert result["index"] == 123
        assert result["canonical"] == "photo.jpg"

    def test_nested_parentheses(self):
        """Nested: name(1)(2).ext should parse correctly."""
        result = parse_filename(Path("报告(1)(2).pdf"))
        assert result is not None
        assert result["base"] == "报告(1)"  # (1) becomes part of base
        assert result["index"] == 2
        assert result["canonical"] == "报告(1).pdf"

    def test_non_duplicate_no_parens(self):
        """Plain filename without (N) should not match."""
        result = parse_filename(Path("report.pdf"))
        assert result is None

    def test_non_duplicate_with_year(self):
        """Filename with year like archive_2024.pdf should not match."""
        result = parse_filename(Path("archive_2024.pdf"))
        assert result is None

    def test_non_duplicate_parentheses_in_base(self):
        """Filename with parentheses but no digits should not match."""
        result = parse_filename(Path("file(test).pdf"))
        assert result is None


class TestDetermineKeepAndCandidates:
    """Tests for retention rule logic."""

    def test_keep_original_exists(self):
        """When the canonical file exists, it should be kept."""
        group = [
            Path("report.pdf"),
            Path("report(1).pdf"),
            Path("report(2).pdf"),
        ]
        keep, candidates = determine_keep_and_candidates(
            group, "report.pdf", "keep_original"
        )
        assert keep.name == "report.pdf"
        assert len(candidates) == 2
        assert all(p.name in ("report(1).pdf", "report(2).pdf") for p in candidates)

    def test_keep_smallest_index_no_original(self):
        """When no original, keep the smallest index."""
        group = [
            Path("report(3).pdf"),
            Path("report(1).pdf"),
            Path("report(2).pdf"),
        ]
        keep, candidates = determine_keep_and_candidates(
            group, "report.pdf", "keep_smallest_index"
        )
        assert keep.name == "report(1).pdf"
        assert len(candidates) == 2

    def test_keep_newest(self):
        """Keep the most recently modified file."""
        import tempfile
        import time
        import os

        with tempfile.TemporaryDirectory() as td:
            p1 = Path(td) / "a(1).txt"
            p2 = Path(td) / "a(2).txt"

            p1.write_text("same content")
            time.sleep(0.1)
            p2.write_text("same content")

            # p2 should be newer
            keep, candidates = determine_keep_and_candidates(
                [p1, p2], "a.txt", "keep_newest"
            )
            assert keep == p2

    def test_keep_largest(self):
        """Keep the largest file."""
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            p1 = Path(td) / "a(1).txt"
            p2 = Path(td) / "a(2).txt"

            p1.write_text("short")
            p2.write_text("much longer content here")

            keep, candidates = determine_keep_and_candidates(
                [p1, p2], "a.txt", "keep_largest"
            )
            assert keep == p2


class TestScanDirectory:
    """Integration tests for scan_directory."""

    def test_finds_wechat_duplicates(self, temp_wechat_dir):
        """Scan should find and group WeChat duplicate files."""
        groups = scan_directory(temp_wechat_dir)

        # Should find groups for 报告.pdf and budget.xlsx
        assert "报告.pdf" in groups
        assert "budget.xlsx" in groups

        # 报告.pdf group should have the original + 3 numbered files
        report_paths = [p.name for p in groups["报告.pdf"]]
        assert "报告.pdf" in report_paths
        assert "报告(1).pdf" in report_paths
        assert "报告(2).pdf" in report_paths
        assert "报告(3).pdf" in report_paths

        # budget.xlsx group should have original + 1 duplicate
        budget_paths = [p.name for p in groups["budget.xlsx"]]
        assert "budget.xlsx" in budget_paths
        assert "budget(1).xlsx" in budget_paths

    def test_no_duplicates_found(self, tmp_path):
        """Empty directory should return empty dict."""
        empty_dir = tmp_path / "empty"
        empty_dir.mkdir()
        groups = scan_directory(empty_dir)
        assert groups == {}

    def test_single_files_no_groups(self, tmp_path):
        """Files without duplicates should not form groups."""
        d = tmp_path / "singles"
        d.mkdir()
        (d / "a.txt").write_text("a")
        (d / "b.txt").write_text("b")
        groups = scan_directory(d)
        assert groups == {}

    def test_exclude_patterns(self, temp_wechat_dir):
        """Exclude patterns should filter out matching paths."""
        # Create a .db file that should be excluded
        (temp_wechat_dir / "test.db").write_text("db content")
        (temp_wechat_dir / "test(1).db").write_text("db content")

        groups = scan_directory(
            temp_wechat_dir,
            exclude_patterns=["*.db", "*.db-journal"],
        )

        assert "test.db" not in groups
