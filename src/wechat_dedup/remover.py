"""Safe file removal with multiple strategies."""

import logging
import os
from pathlib import Path
from typing import Callable

logger = logging.getLogger(__name__)


class RemovalResult:
    """Tracks the outcome of a removal operation."""

    def __init__(self):
        self.deleted: list[Path] = []
        self.skipped: list[tuple[Path, str]] = []  # (path, reason)
        self.errors: list[tuple[Path, str]] = []    # (path, error_message)
        self.total_bytes_freed: int = 0

    @property
    def total_deleted(self) -> int:
        return len(self.deleted)

    @property
    def total_skipped(self) -> int:
        return len(self.skipped)

    @property
    def total_errors(self) -> int:
        return len(self.errors)


def remove_file_dry_run(path: Path) -> bool:
    """Simulate deletion — log only, no filesystem changes."""
    logger.info(f"[DRY-RUN] Would delete: {path}")
    return True


def remove_file_to_trash(path: Path) -> bool:
    """Move a file to the Windows Recycle Bin.

    Uses send2trash which calls IFileOperation on Windows.
    """
    try:
        from send2trash import send2trash
        send2trash(str(path))
        logger.info(f"[TRASH] Moved to recycle bin: {path}")
        return True
    except ImportError:
        logger.error(
            "send2trash is not installed. "
            "Install it with: pip install send2trash"
        )
        return False
    except Exception as e:
        logger.error(f"[TRASH] Failed to move {path}: {e}")
        raise


def remove_file_permanently(path: Path) -> bool:
    """Permanently delete a file."""
    try:
        os.remove(path)
        logger.info(f"[DELETE] Permanently deleted: {path}")
        return True
    except OSError as e:
        logger.error(f"[DELETE] Failed to delete {path}: {e}")
        raise


def get_removal_function(method: str) -> Callable[[Path], bool]:
    """Get the appropriate removal function based on method name.

    Args:
        method: One of 'dry_run', 'recycle_bin', 'permanent'.

    Returns:
        A callable that takes a Path and returns True on success.
    """
    if method == "dry_run":
        return remove_file_dry_run
    elif method == "recycle_bin":
        return remove_file_to_trash
    elif method == "permanent":
        return remove_file_permanently
    else:
        raise ValueError(f"Unknown removal method: {method}")


def interactive_confirm(path: Path, keep: Path) -> str:
    """Ask the user whether to delete a specific file.

    Args:
        path: The file to potentially delete.
        keep: The reference file being kept.

    Returns:
        'y' = delete this file
        'n' = skip this file
        'a' = delete all remaining (stop asking)
        'q' = abort entirely
    """
    print(f"\n  Delete: {path.name}")
    print(f"  Keep:   {keep.name}")
    print(f"  Size:   {path.stat().st_size:,} bytes")
    print()
    while True:
        choice = input("  [y]es / [n]o / [a]ll / [q]uit: ").strip().lower()
        if choice in ("y", "yes"):
            return "y"
        elif choice in ("n", "no"):
            return "n"
        elif choice in ("a", "all"):
            return "a"
        elif choice in ("q", "quit"):
            return "q"
        print("  Please answer y, n, a, or q.")


def remove_duplicates(
    duplicate_groups: list[dict],
    *,
    method: str = "dry_run",
    interactive: bool = False,
    yes_to_all: bool = False,
    log_dir: Path | None = None,
) -> RemovalResult:
    """Remove confirmed duplicate files.

    Args:
        duplicate_groups: List of confirmed duplicate groups.
            Each group: {'keep': Path, 'duplicates': [Path, ...], 'size': int}
        method: 'dry_run', 'recycle_bin', or 'permanent'.
        interactive: If True, ask before each file deletion.
        yes_to_all: If True, skip all confirmations.
        log_dir: Directory for log file (optional).

    Returns:
        RemovalResult with counts and details.
    """
    result = RemovalResult()
    remove_fn = get_removal_function(method)

    # Setup file logging if a log directory is provided
    if log_dir is not None:
        log_dir.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(
            log_dir / "dedup.log",
            encoding="utf-8",
        )
        file_handler.setLevel(logging.INFO)
        file_handler.setFormatter(
            logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
        )
        logger.addHandler(file_handler)

    skip_all_remaining = False

    for group in duplicate_groups:
        keep = group["keep"]
        for dup_path in group["duplicates"]:
            # Check if the file still exists
            if not dup_path.exists():
                result.skipped.append((dup_path, "File no longer exists"))
                continue

            # Check if we still have the keep file
            if method != "dry_run" and not keep.exists():
                # Keep file is gone — don't delete this one, it might be the last copy
                result.skipped.append(
                    (dup_path, "Reference file missing — keeping for safety")
                )
                continue

            # Interactive confirmation
            if interactive and not skip_all_remaining:
                choice = interactive_confirm(dup_path, keep)
                if choice == "n":
                    result.skipped.append((dup_path, "User skipped"))
                    continue
                elif choice == "a":
                    skip_all_remaining = False  # Stop asking, proceed with all
                elif choice == "q":
                    result.skipped.append((dup_path, "User aborted"))
                    logger.info("Removal aborted by user.")
                    return result

            # Perform deletion
            try:
                file_size = dup_path.stat().st_size
                if remove_fn(dup_path):
                    result.deleted.append(dup_path)
                    result.total_bytes_freed += file_size
            except Exception as e:
                result.errors.append((dup_path, str(e)))

    method_name = {"dry_run": "Dry-run", "recycle_bin": "Trash", "permanent": "Delete"}
    logger.info(
        f"{method_name.get(method, method)} complete: "
        f"{result.total_deleted} deleted, "
        f"{result.total_skipped} skipped, "
        f"{result.total_errors} errors, "
        f"{result.total_bytes_freed:,} bytes freed"
    )

    return result
