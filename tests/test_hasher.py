"""Tests for hasher.py — content hash verification."""

import pytest
from pathlib import Path
from wechat_dedup.hasher import hash_file, verify_duplicates, format_size


class TestHashFile:
    """Tests for the hash_file function."""

    def test_same_content_same_hash(self, tmp_path):
        """Two files with identical content should produce the same hash."""
        f1 = tmp_path / "a.txt"
        f2 = tmp_path / "b.txt"
        content = b"Hello, World!" * 1000
        f1.write_bytes(content)
        f2.write_bytes(content)

        assert hash_file(f1) == hash_file(f2)

    def test_different_content_different_hash(self, tmp_path):
        """Two files with different content should produce different hashes."""
        f1 = tmp_path / "a.txt"
        f2 = tmp_path / "b.txt"
        f1.write_bytes(b"A" * 5000)
        f2.write_bytes(b"B" * 5000)

        assert hash_file(f1) != hash_file(f2)

    def test_small_file(self, tmp_path):
        """Small files (under chunk_size) should be handled correctly."""
        f = tmp_path / "small.txt"
        f.write_text("hi")

        result = hash_file(f)
        assert isinstance(result, str)
        assert len(result) == 64  # SHA-256 hex digest

    def test_large_file(self, tmp_path):
        """Large files (over chunk_size) trigger the two-pass approach."""
        f = tmp_path / "large.bin"
        # Write 200KB of data
        f.write_bytes(b"X" * 200000)

        result = hash_file(f, chunk_size=4096)  # Small chunk to trigger two-pass
        assert isinstance(result, str)
        assert len(result) == 64

    def test_file_not_found(self, tmp_path):
        """Non-existent file should raise OSError."""
        with pytest.raises(OSError):
            hash_file(tmp_path / "does_not_exist.txt")

    def test_hash_with_different_algorithms(self, tmp_path):
        """Should support different hash algorithms."""
        f = tmp_path / "test.txt"
        f.write_text("test content")

        sha256 = hash_file(f, algorithm="sha256")
        md5 = hash_file(f, algorithm="md5")

        assert len(sha256) == 64
        assert len(md5) == 32
        assert sha256 != md5

    def test_two_pass_correctness(self, tmp_path):
        """Two-pass hashing should produce the same as one-pass."""
        f = tmp_path / "data.bin"
        # Exactly chunk_size bytes
        f.write_bytes(b"D" * 65536)

        # With small chunk to force two-pass
        two_pass = hash_file(f, chunk_size=1024)
        # With large chunk to force one-pass
        one_pass = hash_file(f, chunk_size=100000)

        assert two_pass == one_pass


class TestVerifyDuplicates:
    """Tests for the verify_duplicates function."""

    def test_all_true_duplicates(self, tmp_path):
        """When all candidates have identical content."""
        keep = tmp_path / "keep.txt"
        keep.write_text("same content" * 100)

        c1 = tmp_path / "c1.txt"
        c2 = tmp_path / "c2.txt"
        c1.write_text("same content" * 100)
        c2.write_text("same content" * 100)

        confirmed, different = verify_duplicates(keep, [c1, c2])

        assert len(confirmed) == 2
        assert len(different) == 0

    def test_mixed_duplicates(self, tmp_path):
        """Some candidates match, some don't."""
        keep = tmp_path / "keep.txt"
        keep.write_text("original content")

        c1 = tmp_path / "c1.txt"
        c2 = tmp_path / "c2.txt"
        c1.write_text("original content")   # same
        c2.write_text("different content")  # different

        confirmed, different = verify_duplicates(keep, [c1, c2])

        assert len(confirmed) == 1
        assert confirmed[0].name == "c1.txt"
        assert len(different) == 1
        assert different[0].name == "c2.txt"

    def test_size_mismatch_early_exit(self, tmp_path):
        """Files with different sizes should be identified without hashing."""
        keep = tmp_path / "keep.txt"
        keep.write_text("short")

        c1 = tmp_path / "c1.txt"
        c1.write_text("much longer content that has different size")

        confirmed, different = verify_duplicates(keep, [c1])

        assert len(confirmed) == 0
        assert len(different) == 1

    def test_keep_file_missing(self, tmp_path):
        """If keep file can't be accessed, should raise OSError."""
        keep = tmp_path / "missing.txt"

        with pytest.raises(OSError):
            verify_duplicates(keep, [tmp_path / "c1.txt"])


class TestFormatSize:
    """Tests for the format_size helper."""

    def test_bytes(self):
        assert format_size(0) == "0.0 B"
        assert format_size(500) == "500.0 B"

    def test_kilobytes(self):
        assert "KB" in format_size(2048)

    def test_megabytes(self):
        result = format_size(5 * 1024 * 1024)
        assert "MB" in result

    def test_gigabytes(self):
        result = format_size(3 * 1024 * 1024 * 1024)
        assert "GB" in result
