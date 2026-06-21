"""Content hashing for duplicate verification."""

import hashlib
from pathlib import Path


def hash_file(
    path: Path,
    algorithm: str = "sha256",
    chunk_size: int = 65536,
) -> str:
    """Compute the hash of a file using a two-pass approach.

    First pass: hash the first chunk_size bytes.
    If the file is larger than chunk_size, continue hashing the rest.

    This optimizes for the common case where two files with the same size
    differ in their first block — we can bail out early without reading
    the entire file.

    Args:
        path: Path to the file.
        algorithm: Hash algorithm name (must be available in hashlib).
        chunk_size: Size of the first chunk in bytes. Default 64KB.

    Returns:
        Hexadecimal digest string.
    """
    h = hashlib.new(algorithm)

    try:
        with open(path, "rb") as f:
            # First pass: read chunk_size bytes
            chunk = f.read(chunk_size)
            h.update(chunk)

            # Second pass: if the file is larger, read the rest in 1MB chunks
            if len(chunk) == chunk_size:
                while True:
                    chunk = f.read(1048576)  # 1 MB
                    if not chunk:
                        break
                    h.update(chunk)
    except (OSError, PermissionError) as e:
        raise OSError(f"Cannot read file for hashing: {path}") from e

    return h.hexdigest()


def verify_duplicates(
    keep: Path,
    candidates: list[Path],
    algorithm: str = "sha256",
    chunk_size: int = 65536,
) -> tuple[list[Path], list[Path]]:
    """Verify which candidates are true duplicates of the keep file.

    Uses a two-stage approach:
    1. Size comparison (fast, no I/O).
    2. Content hash (SHA-256) for same-size files.

    Args:
        keep: The file to keep (reference file).
        candidates: List of candidate files that might be duplicates.
        algorithm: Hash algorithm name.
        chunk_size: Size of the first hash chunk.

    Returns:
        A tuple of (confirmed_duplicates, different_files).
        - confirmed_duplicates: Files with content identical to keep.
        - different_files: Files with different content (not true duplicates).
    """
    confirmed: list[Path] = []
    different: list[Path] = []

    try:
        keep_size = keep.stat().st_size
    except OSError as e:
        # Can't stat the keep file — skip verification for this group
        raise OSError(f"Cannot access reference file: {keep}") from e

    # Compute keep file hash once
    keep_hash = hash_file(keep, algorithm=algorithm, chunk_size=chunk_size)

    for candidate in candidates:
        try:
            candidate_size = candidate.stat().st_size
        except OSError:
            # Can't access candidate — skip
            different.append(candidate)
            continue

        # Stage 1: Size pre-filter
        if candidate_size != keep_size:
            different.append(candidate)
            continue

        # Stage 2: Content hash
        try:
            candidate_hash = hash_file(
                candidate, algorithm=algorithm, chunk_size=chunk_size
            )
        except OSError:
            different.append(candidate)
            continue

        if candidate_hash == keep_hash:
            confirmed.append(candidate)
        else:
            different.append(candidate)

    return confirmed, different


def format_size(size_bytes: int) -> str:
    """Format a byte count as a human-readable string."""
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size_bytes < 1024:
            return f"{size_bytes:.1f} {unit}"
        size_bytes /= 1024
    return f"{size_bytes:.1f} PB"
