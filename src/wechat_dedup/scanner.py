"""File scanning and WeChat duplicate pattern detection."""

import os
import re
from pathlib import Path
from typing import Optional

# Regex to match WeChat duplicate filenames like: report(1).pdf, photo(2).jpg
# Groups: base (non-greedy), index (one or more digits), ext (optional with dot)
WECHAT_DUP_PATTERN = re.compile(
    r"^(?P<base>.+?)"          # base filename (non-greedy)
    r"\((?P<index>\d+)\)"      # literal (N) where N is one or more digits
    r"(?P<ext>\.[^.]*)?$"      # optional extension with dot
)


def parse_filename(path: Path) -> Optional[dict]:
    """Try to parse a filename as a WeChat duplicate.

    Returns None if the filename doesn't match the WeChat pattern.
    Returns a dict with 'base', 'index' (int), 'ext', and 'canonical' keys if matched.
    """
    match = WECHAT_DUP_PATTERN.match(path.name)
    if not match:
        return None

    base = match.group("base")
    index = int(match.group("index"))
    ext = match.group("ext") or ""
    canonical = f"{base}{ext}"

    return {
        "base": base,
        "index": index,
        "ext": ext,
        "canonical": canonical,
    }


def discover_wechat_paths() -> list[Path]:
    """Auto-discover WeChat file download directories on Windows.

    Searches common WeChat data locations for FileStorage/File directories.

    Returns:
        List of discovered paths. Empty list if WeChat not found.
    """
    candidates: list[Path] = []

    # Candidate root directories where WeChat stores data
    roots = [
        Path.home() / "Documents" / "WeChat Files",
        Path("D:/Documents/WeChat Files"),
        Path("D:/WeChat Files"),
        Path("D:/微信/WeChat Files"),
        Path("D:/微信/xwechat_files"),
        Path("D:/微信/WeChat Files"),
    ]

    # Also search for any WeChat-related directories under common non-standard roots
    extra_roots = [
        Path("D:/微信"),
        Path("D:/Tencent"),
        Path("D:/Program Files/Tencent/WeChat"),
    ]
    for extra in extra_roots:
        if extra.exists():
            try:
                for entry in extra.iterdir():
                    if entry.is_dir() and ("wechat" in entry.name.lower() or "wx" in entry.name.lower()):
                        if entry not in roots:
                            roots.append(entry)
            except PermissionError:
                continue

    for root in roots:
        if not root.exists():
            continue
        try:
            for wxid_dir in root.iterdir():
                if not wxid_dir.is_dir():
                    continue
                # WeChat 3.x structure: wxid/FileStorage/File
                old_path = wxid_dir / "FileStorage" / "File"
                if old_path.exists() and old_path.is_dir():
                    candidates.append(old_path)
                # WeChat 4.x structure: wxid/msg/file
                new_path = wxid_dir / "msg" / "file"
                if new_path.exists() and new_path.is_dir():
                    candidates.append(new_path)
        except PermissionError:
            continue

    return candidates


def should_exclude(
    path: Path,
    root_dir: Path,
    exclude_patterns: list[str],
) -> bool:
    """Check if a path should be excluded based on patterns.

    Args:
        path: The absolute path to check.
        root_dir: The root scanning directory.
        exclude_patterns: List of glob-like patterns (e.g. 'Msg/**', '*.db').

    Returns:
        True if the path should be excluded.
    """
    try:
        rel_path = path.relative_to(root_dir)
    except ValueError:
        return False

    rel_str = str(rel_path).replace("\\", "/")

    for pattern in exclude_patterns:
        # Simple glob matching
        if pattern.endswith("/**"):
            # Directory prefix match: 'Msg/**' matches 'Msg/' and everything under it
            prefix = pattern[:-3].replace("\\", "/").rstrip("/")
            parts = rel_str.split("/")
            if prefix in parts:
                return True
            # Also check each component
            for part in parts:
                if part == prefix:
                    return True
        elif pattern.startswith("*."):
            # Extension match: '*.db' matches any .db file
            ext = pattern[1:]  # e.g. '.db'
            if rel_str.endswith(ext):
                return True
        elif pattern == rel_str or rel_str.startswith(pattern.replace("\\", "/")):
            return True

    return False


def scan_directory(
    root_dir: Path,
    *,
    recursive: bool = True,
    max_depth: int = 6,
    exclude_patterns: list[str] | None = None,
    min_size: int = 0,
    max_size: int | None = None,
) -> dict[str, list[Path]]:
    """Scan a directory for WeChat duplicate files.

    Walks the directory tree, matches filenames against the WeChat pattern,
    and groups files by their canonical name.

    Args:
        root_dir: The directory to scan.
        recursive: Whether to scan subdirectories.
        max_depth: Maximum recursion depth.
        exclude_patterns: Glob-like patterns to exclude.
        min_size: Minimum file size in bytes.
        max_size: Maximum file size in bytes (None = no limit).

    Returns:
        A dict mapping canonical filename -> list of Path objects.
        Only groups with 2+ files are included (i.e. there are duplicates).
    """
    if exclude_patterns is None:
        exclude_patterns = []

    groups: dict[str, list[Path]] = {}

    def walk(dir_path: Path, depth: int) -> None:
        if depth > max_depth:
            return

        try:
            entries = list(dir_path.iterdir())
        except (PermissionError, OSError):
            return

        for entry in entries:
            # Skip excluded paths
            if should_exclude(entry, root_dir, exclude_patterns):
                continue

            if entry.is_file():
                # Size filter
                try:
                    stat = entry.stat()
                    if stat.st_size < min_size:
                        continue
                    if max_size is not None and stat.st_size > max_size:
                        continue
                except OSError:
                    continue

                parsed = parse_filename(entry)
                if parsed is not None:
                    canonical = parsed["canonical"]
                    if canonical not in groups:
                        groups[canonical] = []
                    groups[canonical].append(entry)
                else:
                    # Non-matching files might be the "original" for a group
                    canonical = entry.name
                    if canonical not in groups:
                        groups[canonical] = []
                    groups[canonical].append(entry)

            elif entry.is_dir() and recursive:
                # Skip if this directory matches an exclude pattern
                if not should_exclude(entry, root_dir, exclude_patterns):
                    walk(entry, depth + 1)

    walk(root_dir, depth=0)

    # Remove groups with only one file (no duplicates)
    return {k: v for k, v in groups.items() if len(v) > 1}


def determine_keep_and_candidates(
    group: list[Path],
    canonical: str,
    retention_rule: str = "keep_original",
) -> tuple[Path, list[Path]]:
    """Within a group of duplicate candidates, determine which file to keep.

    Args:
        group: List of file paths in the same canonical group.
        canonical: The canonical filename (e.g. 'report.pdf').
        retention_rule: Strategy for picking which file to keep.
            - 'keep_original': Keep the file whose name exactly equals canonical.
            - 'keep_smallest_index': Keep the file with the smallest (N) suffix.
            - 'keep_newest': Keep the most recently modified file.
            - 'keep_largest': Keep the largest file.

    Returns:
        A tuple of (keep_path, candidates_to_delete).
    """
    if len(group) <= 1:
        raise ValueError("Group must have at least 2 files")

    if retention_rule == "keep_original":
        # Find the file whose name exactly matches the canonical name
        for path in group:
            if path.name == canonical:
                candidates = [p for p in group if p != path]
                return path, candidates
        # No exact match — fall through to keep_smallest_index
        retention_rule = "keep_smallest_index"

    if retention_rule == "keep_smallest_index":
        # Parse each file's index; the one with smallest index is kept
        indexed = []
        for path in group:
            parsed = parse_filename(path)
            if parsed is not None:
                indexed.append((parsed["index"], path))
            else:
                # Original file has no index — treat as index 0
                indexed.append((0, path))
        indexed.sort(key=lambda x: x[0])
        keep = indexed[0][1]
        candidates = [p for _, p in indexed[1:]]
        return keep, candidates

    elif retention_rule == "keep_newest":
        # Keep the most recently modified file
        sorted_group = sorted(group, key=lambda p: p.stat().st_mtime, reverse=True)
        return sorted_group[0], sorted_group[1:]

    elif retention_rule == "keep_largest":
        # Keep the largest file
        sorted_group = sorted(group, key=lambda p: p.stat().st_size, reverse=True)
        return sorted_group[0], sorted_group[1:]

    else:
        raise ValueError(f"Unknown retention rule: {retention_rule}")
