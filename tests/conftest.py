"""Shared test fixtures for wechat-dedup tests."""

import os
import pytest
from pathlib import Path


@pytest.fixture
def temp_wechat_dir(tmp_path: Path) -> Path:
    """Create a temporary directory structure simulating WeChat downloads.

    Structure:
        tmp_path/
        ├── 报告.pdf              (original, 1000 bytes)
        ├── 报告(1).pdf           (duplicate, same content)
        ├── 报告(2).pdf           (duplicate, same content)
        ├── 报告(3).pdf           (different content, should NOT be deleted)
        ├── budget.xlsx           (original, 500 bytes)
        ├── budget(1).xlsx        (duplicate, same content)
        ├── 照片.jpg              (original, no duplicates)
        └── subdir/
            └── notes(1).docx     (duplicate in subdir)
    """
    root = tmp_path / "wechat_files"
    root.mkdir()

    # Create files with known content
    content_a = b"A" * 1000
    content_b = b"B" * 500
    content_c = b"C" * 2000  # Different from content_a
    content_d = b"D" * 300

    # Group 1: 报告.pdf with true duplicates and one false duplicate
    (root / "报告.pdf").write_bytes(content_a)
    (root / "报告(1).pdf").write_bytes(content_a)   # true duplicate
    (root / "报告(2).pdf").write_bytes(content_a)   # true duplicate
    (root / "报告(3).pdf").write_bytes(content_c)   # false duplicate (different content)

    # Group 2: budget.xlsx with duplicates
    (root / "budget.xlsx").write_bytes(content_b)
    (root / "budget(1).xlsx").write_bytes(content_b)

    # Non-duplicate file
    (root / "照片.jpg").write_bytes(content_d)

    # Subdirectory
    subdir = root / "subdir"
    subdir.mkdir()
    # This has no matching original in the same directory
    # but scanner will create a group for "notes.docx"
    (subdir / "notes(1).docx").write_bytes(content_b)

    return root


@pytest.fixture
def mock_wechat_path(tmp_path: Path, monkeypatch) -> Path:
    """Create a mock WeChat Files directory structure for auto-discovery testing.

    Structure:
        tmp_path/
        └── Documents/
            └── WeChat Files/
                └── wxid_test123/
                    └── FileStorage/
                        └── File/
                            └── some_file.txt
    """
    wx_root = tmp_path / "Documents" / "WeChat Files"
    file_dir = wx_root / "wxid_test123" / "FileStorage" / "File"
    file_dir.mkdir(parents=True)
    (file_dir / "some_file.txt").write_text("test")
    return wx_root
