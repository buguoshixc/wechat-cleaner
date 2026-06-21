"""Tests for remover.py — safe file removal."""

import pytest
from pathlib import Path
from wechat_dedup.remover import (
    get_removal_function,
    remove_file_dry_run,
    remove_file_permanently,
    remove_duplicates,
    RemovalResult,
)


class TestGetRemovalFunction:
    """Tests for removal function factory."""

    def test_dry_run(self):
        fn = get_removal_function("dry_run")
        assert fn is remove_file_dry_run

    def test_recycle_bin(self):
        fn = get_removal_function("recycle_bin")
        assert fn is not None

    def test_permanent(self):
        fn = get_removal_function("permanent")
        assert fn is remove_file_permanently

    def test_invalid_method(self):
        with pytest.raises(ValueError, match="Unknown removal method"):
            get_removal_function("invalid")


class TestDryRun:
    """Tests for dry-run removal."""

    def test_dry_run_does_not_delete(self, tmp_path):
        """Dry-run should not actually remove files."""
        f = tmp_path / "test.txt"
        f.write_text("content")

        result = remove_file_dry_run(f)
        assert result is True
        assert f.exists()  # File still exists!


class TestRemoveDuplicates:
    """Tests for the remove_duplicates pipeline."""

    def test_dry_run_no_files_deleted(self, tmp_path):
        """Dry-run mode should report but not delete."""
        keep = tmp_path / "keep.txt"
        dup = tmp_path / "dup.txt"
        keep.write_text("test")
        dup.write_text("test")

        group = {"keep": keep, "duplicates": [dup], "size": 4}
        result = remove_duplicates([group], method="dry_run")

        assert result.total_deleted == 1
        assert dup.exists()  # Still exists after dry-run!

    def test_permanent_deletion(self, tmp_path):
        """Permanent mode should actually delete files."""
        keep = tmp_path / "keep.txt"
        dup = tmp_path / "dup.txt"
        keep.write_text("test")
        dup.write_text("test")

        group = {"keep": keep, "duplicates": [dup], "size": 4}
        result = remove_duplicates([group], method="permanent")

        assert result.total_deleted == 1
        assert not dup.exists()  # Deleted!
        assert keep.exists()  # Keep file untouched

    def test_skip_missing_files(self, tmp_path):
        """Files that no longer exist should be gracefully skipped."""
        keep = tmp_path / "keep.txt"
        missing = tmp_path / "missing.txt"
        keep.write_text("test")
        # Don't create missing.txt

        group = {"keep": keep, "duplicates": [missing], "size": 4}
        result = remove_duplicates([group], method="permanent")

        assert result.total_deleted == 0
        assert result.total_skipped == 1

    def test_removal_result_tracking(self):
        """RemovalResult should correctly track operations."""
        r = RemovalResult()
        assert r.total_deleted == 0
        assert r.total_skipped == 0
        assert r.total_errors == 0
        assert r.total_bytes_freed == 0
