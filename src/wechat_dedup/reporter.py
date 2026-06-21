"""Report generation for scan results."""

import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Any

from wechat_dedup.hasher import format_size

logger = logging.getLogger(__name__)


def build_report(
    scan_paths: list[Path],
    total_files_scanned: int,
    duplicate_groups: list[dict[str, Any]],
    different_files: list[dict[str, Any]],
    *,
    start_time: datetime | None = None,
) -> dict[str, Any]:
    """Build a structured report dictionary.

    Args:
        scan_paths: The directories that were scanned.
        total_files_scanned: Total number of files examined.
        duplicate_groups: List of groups with confirmed duplicates.
            Each group: {'keep': Path, 'duplicates': [Path, ...], 'size': int, 'hash': str}
        different_files: List of files that matched the name pattern but had different content.
            Each entry: {'file': Path, 'reference': Path, 'reason': str}
        start_time: When the scan started.

    Returns:
        Report dictionary (can be serialized to JSON).
    """
    total_duplicates = sum(len(g["duplicates"]) for g in duplicate_groups)
    total_wasted_bytes = sum(
        g["size"] * len(g["duplicates"]) for g in duplicate_groups
    )

    report: dict[str, Any] = {
        "scan_info": {
            "scan_paths": [str(p) for p in scan_paths],
            "scan_time": start_time.isoformat() if start_time else None,
            "files_scanned": total_files_scanned,
            "groups_with_duplicates": len(duplicate_groups),
            "total_duplicate_files": total_duplicates,
            "total_wasted_bytes": total_wasted_bytes,
            "total_wasted_human": format_size(total_wasted_bytes),
            "different_content_files": len(different_files),
        },
        "duplicate_groups": [],
        "different_files": [],
    }

    for group in duplicate_groups:
        report["duplicate_groups"].append({
            "keep": str(group["keep"]),
            "keep_size": group["size"],
            "keep_size_human": format_size(group["size"]),
            "hash": group.get("hash", ""),
            "duplicates": [
                {
                    "path": str(p),
                    "size": group["size"],
                    "size_human": format_size(group["size"]),
                }
                for p in group["duplicates"]
            ],
        })

    for entry in different_files:
        report["different_files"].append({
            "file": str(entry["file"]),
            "reference": str(entry["reference"]),
            "reason": entry["reason"],
        })

    return report


def print_table_report(
    duplicate_groups: list[dict[str, Any]],
    different_files: list[dict[str, Any]],
    total_files_scanned: int,
    *,
    color: bool = True,
) -> None:
    """Print a human-readable table report to the console.

    Args:
        duplicate_groups: Confirmed duplicate groups.
        different_files: Files with different content.
        total_files_scanned: Total files scanned.
        color: Whether to use ANSI color codes.
    """
    # ANSI color helpers
    if color:
        GREEN = "\033[92m"
        YELLOW = "\033[93m"
        RED = "\033[91m"
        BOLD = "\033[1m"
        RESET = "\033[0m"
        CYAN = "\033[96m"
    else:
        GREEN = YELLOW = RED = BOLD = RESET = CYAN = ""

    total_duplicates = sum(len(g["duplicates"]) for g in duplicate_groups)
    total_wasted = sum(g["size"] * len(g["duplicates"]) for g in duplicate_groups)

    # Header
    print()
    print(f"{BOLD}{'='*70}{RESET}")
    print(f"{BOLD}  WeChat Duplicate File Report{RESET}")
    print(f"{BOLD}{'='*70}{RESET}")
    print()

    # Summary
    print(f"  Files scanned:        {total_files_scanned}")
    print(f"  Duplicate groups:     {len(duplicate_groups)}")
    print(f"  Total duplicates:     {total_duplicates}")
    print(f"  Wasted space:         {CYAN}{format_size(total_wasted)}{RESET}")
    if different_files:
        print(f"  {YELLOW}Name-only matches (different content): {len(different_files)}{RESET}")
    print()

    # Duplicate groups
    if duplicate_groups:
        print(f"{BOLD}--- Confirmed Duplicates (safe to delete) ---{RESET}")
        print()
        for group in duplicate_groups:
            keep = group["keep"]
            size_str = format_size(group["size"])
            print(f"  {GREEN}[KEEP]{RESET}  {keep.name}")
            for dup in group["duplicates"]:
                print(f"  {RED}[DEL]{RESET}   {dup.name}")
            print(f"         ({len(group['duplicates'])} duplicate(s), {size_str} each)")
            if group.get("hash"):
                print(f"         SHA-256: {group['hash'][:16]}...")
            print()

        print(f"{BOLD}{'─'*70}{RESET}")
        print(f"  {GREEN}Total recoverable: {format_size(total_wasted)} across {total_duplicates} files{RESET}")
        print()
        print(f"  Run with {BOLD}--use-trash{RESET} to move these to Recycle Bin.")
        print(f"  Run with {BOLD}--permanent{RESET} to permanently delete them.")

    # Different content files
    if different_files:
        print()
        print(f"{BOLD}--- Name-Only Matches (NOT duplicates — different content) ---{RESET}")
        print(f"  {YELLOW}These files have names like duplicates but contain different data.{RESET}")
        print(f"  {YELLOW}They will NOT be deleted.{RESET}")
        print()
        for entry in different_files:
            print(f"  {entry['file'].name}  ≠  {entry['reference'].name}  ({entry['reason']})")

    if not duplicate_groups:
        print(f"  {GREEN}No duplicate files found!{RESET}")

    print()


def print_json_report(report: dict[str, Any]) -> None:
    """Print the report as JSON to stdout."""
    # Convert Path objects to strings (should already be done, but be safe)

    class PathEncoder(json.JSONEncoder):
        def default(self, obj):
            if isinstance(obj, Path):
                return str(obj)
            return super().default(obj)

    print(json.dumps(report, indent=2, ensure_ascii=False, cls=PathEncoder))


def print_csv_report(duplicate_groups: list[dict[str, Any]]) -> None:
    """Print a CSV report of duplicates."""
    import csv
    import sys

    writer = csv.writer(sys.stdout)
    writer.writerow(["keep_path", "duplicate_path", "size_bytes", "size_human", "hash"])
    for group in duplicate_groups:
        for dup in group["duplicates"]:
            writer.writerow([
                str(group["keep"]),
                str(dup),
                group["size"],
                format_size(group["size"]),
                group.get("hash", ""),
            ])
