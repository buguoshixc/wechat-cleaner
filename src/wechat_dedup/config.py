"""Configuration loading, validation, and environment variable expansion."""

import json
import os
import re
from pathlib import Path
from typing import Any


# Default configuration used when no config file is found
DEFAULT_CONFIG: dict[str, Any] = {
    "version": 1,
    "scan_paths": [],
    "recursive": True,
    "max_depth": 6,
    "exclude_patterns": [
        "Msg/**",
        "Config/**",
        "*.db",
        "*.db-journal",
        "Thumb/**",
    ],
    "include_extensions": [],
    "min_size_bytes": 0,
    "max_size_bytes": None,
    "retention_rule": "keep_original",
    "deletion": {
        "method": "dry_run",
        "confirm_each": True,
    },
    "hash_verification": {
        "enabled": True,
        "algorithm": "sha256",
        "chunk_size": 65536,
    },
    "logging": {
        "level": "INFO",
        "dir": "%APPDATA%\\wechat-dedup",
        "max_bytes": 1048576,
        "backup_count": 3,
    },
}

VALID_RETENTION_RULES = {
    "keep_original",
    "keep_smallest_index",
    "keep_newest",
    "keep_largest",
}

VALID_DELETION_METHODS = {"dry_run", "recycle_bin", "permanent"}


def expand_env_vars(value: str) -> str:
    """Expand Windows-style environment variables like %APPDATA% in a string."""
    if not isinstance(value, str):
        return value

    def replacer(match: re.Match) -> str:
        var_name = match.group(1)
        return os.environ.get(var_name, match.group(0))

    return re.sub(r"%(\w+)%", replacer, value)


def expand_paths(obj: Any) -> Any:
    """Recursively expand environment variables in all string values."""
    if isinstance(obj, str):
        return expand_env_vars(obj)
    elif isinstance(obj, dict):
        return {k: expand_paths(v) for k, v in obj.items()}
    elif isinstance(obj, list):
        return [expand_paths(item) for item in obj]
    return obj


def discover_config_paths() -> list[Path]:
    """Return a list of possible config file locations, in priority order."""
    candidates = []
    # 1. Current directory
    candidates.append(Path.cwd() / "config.json")
    # 2. User's APPDATA directory
    appdata = os.environ.get("APPDATA", "")
    if appdata:
        candidates.append(Path(appdata) / "wechat-dedup" / "config.json")
    return candidates


def load_config(config_path: Path | None = None) -> dict[str, Any]:
    """Load configuration from file, merging with defaults.

    Args:
        config_path: Explicit path to config file. If None, auto-discover.

    Returns:
        Merged configuration dictionary.
    """
    config = dict(DEFAULT_CONFIG)  # shallow copy

    if config_path is not None:
        paths_to_try = [config_path]
    else:
        paths_to_try = discover_config_paths()

    loaded_path = None
    for path in paths_to_try:
        if path.exists():
            loaded_path = path
            break

    if loaded_path is not None:
        try:
            with open(loaded_path, "r", encoding="utf-8") as f:
                user_config = json.load(f)
        except (json.JSONDecodeError, OSError) as e:
            print(f"Warning: Failed to load config from {loaded_path}: {e}")
            user_config = {}
        # Deep merge user config over defaults
        deep_merge(config, user_config)
    else:
        user_config = {}

    # Expand environment variables in all string values
    config = expand_paths(config)

    # Validate
    errors = validate_config(config)
    if errors:
        for err in errors:
            print(f"Config warning: {err}")

    return config


def deep_merge(base: dict, override: dict) -> None:
    """Merge override dict into base dict in-place (nested dicts merged recursively)."""
    for key, value in override.items():
        if key in base and isinstance(base[key], dict) and isinstance(value, dict):
            deep_merge(base[key], value)
        else:
            base[key] = value


def validate_config(config: dict[str, Any]) -> list[str]:
    """Validate configuration and return a list of warning/error messages."""
    errors = []

    # Check retention_rule
    rule = config.get("retention_rule", "keep_original")
    if rule not in VALID_RETENTION_RULES:
        errors.append(
            f"Invalid retention_rule '{rule}'. "
            f"Must be one of: {', '.join(sorted(VALID_RETENTION_RULES))}"
        )

    # Check deletion method
    method = config.get("deletion", {}).get("method", "dry_run")
    if method not in VALID_DELETION_METHODS:
        errors.append(
            f"Invalid deletion.method '{method}'. "
            f"Must be one of: {', '.join(sorted(VALID_DELETION_METHODS))}"
        )

    # Check version
    version = config.get("version")
    if version is not None and version != 1:
        errors.append(f"Unknown config version '{version}'. Expected 1.")

    return errors


def ensure_log_dir(config: dict[str, Any]) -> Path:
    """Ensure the logging directory exists and return its path."""
    log_dir_str = config.get("logging", {}).get("dir", "")
    log_dir = Path(expand_env_vars(log_dir_str))
    log_dir.mkdir(parents=True, exist_ok=True)
    return log_dir
