"""Command-line interface for wechat-dedup."""

import argparse
import logging
import sys
from datetime import datetime
from pathlib import Path

from wechat_dedup import __version__
from wechat_dedup.config import load_config, ensure_log_dir
from wechat_dedup.scanner import (
    discover_wechat_paths,
    scan_directory,
    determine_keep_and_candidates,
)
from wechat_dedup.hasher import verify_duplicates, format_size
from wechat_dedup.reporter import (
    build_report,
    print_table_report,
    print_json_report,
    print_csv_report,
)
from wechat_dedup.remover import remove_duplicates

logger = logging.getLogger(__name__)


def cmd_scan(args: argparse.Namespace) -> int:
    """Execute the 'scan' command.

    Returns:
        Exit code (0 = success, 1 = error).
    """
    # Load configuration
    config_path = Path(args.config) if args.config else None
    config = load_config(config_path)

    # Override config with CLI args
    if args.paths:
        scan_paths = [Path(p) for p in args.paths]
    else:
        scan_paths = [Path(p) for p in config.get("scan_paths", [])]

    # If still no paths, auto-discover WeChat directories
    if not scan_paths:
        scan_paths = discover_wechat_paths()
        if not scan_paths:
            print("Error: No scan paths specified and no WeChat directories found.")
            print()
            print("Options:")
            print("  1. Run: wechat-dedup scan --paths <your-directory>")
            print("  2. Create a config.json file with 'scan_paths' set.")
            print()
            print("Common WeChat download locations:")
            print("  %USERPROFILE%\\Documents\\WeChat Files\\<wxid>\\FileStorage\\File")
            return 1

    # Determine deletion method
    if args.permanent:
        deletion_method = "permanent"
    elif args.use_trash:
        deletion_method = "recycle_bin"
    else:
        deletion_method = "dry_run"

    # Determine retention rule
    retention_rule = getattr(args, "retention_rule", None)
    if retention_rule is None:
        retention_rule = config.get("retention_rule", "keep_original")

    # Hash verification settings
    hash_enabled = not getattr(args, "no_hash", False)
    if not hash_enabled:
        hash_enabled = config.get("hash_verification", {}).get("enabled", True)
    hash_algorithm = config.get("hash_verification", {}).get("algorithm", "sha256")
    hash_chunk_size = config.get("hash_verification", {}).get("chunk_size", 65536)

    # Exclusion and filter settings
    exclude_patterns = args.exclude or config.get("exclude_patterns", [])
    min_size = config.get("min_size_bytes", 0)
    max_size = config.get("max_size_bytes", None)
    recursive = not getattr(args, "no_recursive", False)
    max_depth = config.get("max_depth", 6)

    # Logging
    log_dir = ensure_log_dir(config)

    print(f"WeChat Duplicate File Cleaner v{__version__}")
    print(f"Scan paths: {', '.join(str(p) for p in scan_paths)}")
    print()

    start_time = datetime.now()
    all_groups: dict[str, list[Path]] = {}
    total_files_scanned = 0

    # Phase 1: Scan all paths
    for scan_path in scan_paths:
        if not scan_path.exists():
            print(f"Warning: Path does not exist — {scan_path}")
            continue

        print(f"Scanning: {scan_path} ...")
        groups = scan_directory(
            scan_path,
            recursive=recursive,
            max_depth=max_depth,
            exclude_patterns=exclude_patterns,
            min_size=min_size,
            max_size=max_size,
        )

        # Count scanned files
        for paths in groups.values():
            total_files_scanned += len(paths)

        # Merge groups from multiple scan paths
        for canonical, paths in groups.items():
            if canonical in all_groups:
                all_groups[canonical].extend(paths)
            else:
                all_groups[canonical] = paths

        print(f"  Found {len(groups)} potential duplicate groups")

    print()

    if not all_groups:
        print("No potential duplicate files found.")
        return 0

    # Phase 2: Determine keep vs candidates for each group
    duplicate_groups: list[dict] = []
    different_files: list[dict] = []

    for canonical, group in all_groups.items():
        try:
            keep, candidates = determine_keep_and_candidates(
                group, canonical, retention_rule=retention_rule
            )
        except ValueError as e:
            print(f"Warning: {e}")
            continue

        if hash_enabled:
            # Verify duplicates by content hash
            try:
                confirmed, different = verify_duplicates(
                    keep,
                    candidates,
                    algorithm=hash_algorithm,
                    chunk_size=hash_chunk_size,
                )
            except OSError as e:
                print(f"Warning: Cannot verify group '{canonical}': {e}")
                continue

            if confirmed:
                duplicate_groups.append({
                    "keep": keep,
                    "duplicates": confirmed,
                    "size": keep.stat().st_size,
                    "hash": "verified",
                })

            for diff_path in different:
                try:
                    diff_size = diff_path.stat().st_size
                    keep_size = keep.stat().st_size
                    if diff_size != keep_size:
                        reason = f"size differs ({format_size(diff_size)} vs {format_size(keep_size)})"
                    else:
                        reason = "content differs (same size, different hash)"
                except OSError:
                    reason = "cannot access file"
                different_files.append({
                    "file": diff_path,
                    "reference": keep,
                    "reason": reason,
                })
        else:
            # No hash verification — all candidates are treated as duplicates
            duplicate_groups.append({
                "keep": keep,
                "duplicates": candidates,
                "size": keep.stat().st_size,
                "hash": "not verified",
            })

    # Phase 3: Report
    output_format = args.output or "table"

    if output_format == "json":
        report = build_report(
            scan_paths,
            total_files_scanned,
            duplicate_groups,
            different_files,
            start_time=start_time,
        )
        print_json_report(report)
    elif output_format == "csv":
        print_csv_report(duplicate_groups)
    else:
        # Default: table
        print_table_report(
            duplicate_groups,
            different_files,
            total_files_scanned,
            color=not args.no_color,
        )

    # Phase 4: Remove (if not dry-run, or if dry-run is default and user didn't opt into deletion)
    if deletion_method != "dry_run":
        if not duplicate_groups:
            print("Nothing to delete.")
            return 0

        result = remove_duplicates(
            duplicate_groups,
            method=deletion_method,
            interactive=args.interactive,
            yes_to_all=args.yes,
            log_dir=log_dir,
        )

        # Print removal summary
        print()
        method_labels = {
            "recycle_bin": "Moved to Recycle Bin",
            "permanent": "Permanently deleted",
        }
        label = method_labels.get(deletion_method, deletion_method)
        print(f"{label}: {result.total_deleted} files")
        if result.total_skipped:
            print(f"Skipped: {result.total_skipped} files")
        if result.total_errors:
            print(f"Errors: {result.total_errors} files")
        if result.total_bytes_freed:
            print(f"Space freed: {format_size(result.total_bytes_freed)}")

    return 0


def cmd_schedule(args: argparse.Namespace) -> int:
    """Execute the 'schedule' command."""
    if args.install:
        return _install_scheduled_task(args)
    elif args.uninstall:
        return _uninstall_scheduled_task(args)
    elif args.status:
        return _check_scheduled_task_status()
    else:
        print("Usage: wechat-dedup schedule --install|--uninstall|--status")
        return 1


def _install_scheduled_task(args: argparse.Namespace) -> int:
    """Install a Windows scheduled task for daily cleanup."""
    import subprocess
    import sys

    # Determine the executable to run
    exe_path = sys.executable
    script_args = ["-m", "wechat_dedup", "scan", "--use-trash", "--yes", "--no-color"]
    if args.paths:
        script_args.extend(["--paths"] + args.paths)

    time_str = getattr(args, "time", "02:00")
    task_name = "WeChat Dedup Scanner"

    # Build PowerShell command to create the task
    ps_script = f"""
$Action = New-ScheduledTaskAction -Execute '{exe_path}' -Argument '{' '.join(script_args)}'
$Trigger = New-ScheduledTaskTrigger -Daily -At {time_str}
$Principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited
$Settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable

try {{
    Register-ScheduledTask -TaskName '{task_name}' -Action $Action -Trigger $Trigger -Principal $Principal -Settings $Settings -Description 'Automatically clean WeChat duplicate files' -Force
    Write-Host "Scheduled task '{task_name}' installed successfully."
    Write-Host "Task will run daily at {time_str}."
}} catch {{
    Write-Error "Failed to install scheduled task: $_"
    exit 1
}}
"""
    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_script],
            capture_output=True,
            text=True,
        )
        print(result.stdout)
        if result.returncode != 0:
            print(result.stderr, file=sys.stderr)
            print()
            print("Tip: You can also manually create a scheduled task using:")
            print(f"  scripts\\install_scheduled_task.ps1")
            return 1
        return 0
    except FileNotFoundError:
        print("Error: PowerShell not found. Cannot create scheduled task.")
        return 1


def _uninstall_scheduled_task(args: argparse.Namespace) -> int:
    """Remove the Windows scheduled task."""
    import subprocess
    import sys

    task_name = "WeChat Dedup Scanner"
    ps_script = f"""
$task = Get-ScheduledTask -TaskName '{task_name}' -ErrorAction SilentlyContinue
if ($task) {{
    Unregister-ScheduledTask -TaskName '{task_name}' -Confirm:$false
    Write-Host "Scheduled task '{task_name}' removed."
}} else {{
    Write-Host "Scheduled task '{task_name}' not found."
}}
"""
    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_script],
            capture_output=True,
            text=True,
        )
        print(result.stdout)
        return result.returncode
    except FileNotFoundError:
        print("Error: PowerShell not found.")
        return 1


def _check_scheduled_task_status() -> int:
    """Check the status of the Windows scheduled task."""
    import subprocess

    task_name = "WeChat Dedup Scanner"
    ps_script = f"""
$task = Get-ScheduledTask -TaskName '{task_name}' -ErrorAction SilentlyContinue
if ($task) {{
    $info = Get-ScheduledTaskInfo -TaskName '{task_name}'
    Write-Host "Task Name:    {task_name}"
    Write-Host "State:        $($task.State)"
    Write-Host "Enabled:      $($task.Settings.Enabled)"
    Write-Host "Last Run:     $($info.LastRunTime)"
    Write-Host "Next Run:     $($info.NextRunTime)"
    Write-Host "Last Result:  $($info.LastTaskResult)"
}} else {{
    Write-Host "Scheduled task '{task_name}' not found."
}}
"""
    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_script],
            capture_output=True,
            text=True,
        )
        print(result.stdout)
        return result.returncode
    except FileNotFoundError:
        print("Error: PowerShell not found.")
        return 1


def build_parser() -> argparse.ArgumentParser:
    """Build the argument parser for wechat-dedup."""
    parser = argparse.ArgumentParser(
        prog="wechat-dedup",
        description="自动扫描并清理微信电脑版重复下载的文件",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  wechat-dedup scan                          Auto-detect WeChat dirs and preview
  wechat-dedup scan --paths "D:\\WeChat"      Scan a specific directory
  wechat-dedup scan --use-trash              Move duplicates to Recycle Bin
  wechat-dedup scan --use-trash -y           Auto-confirm, no prompts
  wechat-dedup scan --permanent -i           Permanently delete, confirm each
  wechat-dedup scan --output json            JSON output for scripts
  wechat-dedup schedule --install            Install daily cleanup task
        """,
    )
    parser.add_argument(
        "--version", action="version", version=f"wechat-dedup v{__version__}"
    )

    subparsers = parser.add_subparsers(dest="command", help="Available commands")

    # --- scan subcommand ---
    scan_parser = subparsers.add_parser("scan", help="Scan for and remove duplicate files")
    scan_parser.add_argument(
        "--paths", nargs="+", metavar="PATH",
        help="Directories to scan (auto-detected if omitted)",
    )
    scan_parser.add_argument(
        "--config", metavar="PATH",
        help="Path to configuration file",
    )
    scan_parser.add_argument(
        "--retention-rule",
        choices=["keep_original", "keep_smallest_index", "keep_newest", "keep_largest"],
        default=None,
        help="Rule for choosing which file to keep (default: keep_original)",
    )
    scan_parser.add_argument(
        "--use-trash", action="store_true",
        help="Move duplicates to Recycle Bin (recommended)",
    )
    scan_parser.add_argument(
        "--permanent", action="store_true",
        help="Permanently delete duplicates (cannot be undone)",
    )
    scan_parser.add_argument(
        "--interactive", "-i", action="store_true",
        help="Confirm each file before deletion",
    )
    scan_parser.add_argument(
        "--yes", "-y", action="store_true",
        help="Skip all confirmations (quiet mode)",
    )
    scan_parser.add_argument(
        "--no-hash", action="store_true",
        help="Skip content hash verification (faster, less safe)",
    )
    scan_parser.add_argument(
        "--no-recursive", action="store_true",
        help="Do not scan subdirectories",
    )
    scan_parser.add_argument(
        "--exclude", nargs="+", metavar="PATTERN",
        help="Additional exclude patterns (e.g. '*.tmp' 'backup/**')",
    )
    scan_parser.add_argument(
        "--output", choices=["table", "json", "csv"], default="table",
        help="Output format (default: table)",
    )
    scan_parser.add_argument(
        "--no-color", action="store_true",
        help="Disable colored output",
    )
    scan_parser.add_argument(
        "--verbose", "-v", action="store_true",
        help="Verbose output",
    )
    scan_parser.add_argument(
        "--quiet", "-q", action="store_true",
        help="Suppress non-error output",
    )

    # --- schedule subcommand ---
    sched_parser = subparsers.add_parser("schedule", help="Manage Windows scheduled task")
    sched_parser.add_argument(
        "--install", action="store_true",
        help="Install daily cleanup scheduled task",
    )
    sched_parser.add_argument(
        "--uninstall", action="store_true",
        help="Remove the scheduled task",
    )
    sched_parser.add_argument(
        "--status", action="store_true",
        help="Show scheduled task status",
    )
    sched_parser.add_argument(
        "--time", metavar="HH:MM", default="02:00",
        help="Run time for daily task (default: 02:00)",
    )
    sched_parser.add_argument(
        "--paths", nargs="+", metavar="PATH",
        help="Scan paths for the scheduled task",
    )

    return parser


def main() -> None:
    """Main entry point for the wechat-dedup CLI."""
    parser = build_parser()
    args = parser.parse_args()

    # Configure logging level
    if getattr(args, "verbose", False):
        logging.basicConfig(level=logging.DEBUG, format="%(message)s")
    elif getattr(args, "quiet", False):
        logging.basicConfig(level=logging.ERROR, format="%(message)s")
    else:
        logging.basicConfig(level=logging.INFO, format="%(message)s")

    if args.command == "scan":
        sys.exit(cmd_scan(args))
    elif args.command == "schedule":
        sys.exit(cmd_schedule(args))
    else:
        parser.print_help()
        sys.exit(0)


if __name__ == "__main__":
    main()
