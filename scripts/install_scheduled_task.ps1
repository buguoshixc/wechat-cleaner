<#
.SYNOPSIS
    Install or uninstall the WeChat Dedup daily scheduled task.
.DESCRIPTION
    Creates a Windows scheduled task that runs wechat-dedup daily
    to automatically clean WeChat duplicate files.
.PARAMETER Action
    'install' to create the task, 'uninstall' to remove it.
.PARAMETER Time
    Time of day to run the task (HH:MM format). Default: 02:00.
.PARAMETER ScanPaths
    Directories to scan. If omitted, auto-detection is used.
.PARAMETER ExePath
    Path to wechat-dedup.exe or python. Default: auto-detect.
.EXAMPLE
    .\install_scheduled_task.ps1 -Action install
    .\install_scheduled_task.ps1 -Action uninstall
    .\install_scheduled_task.ps1 -Action install -Time "03:00" -ScanPaths "D:\WeChat Files"
#>

param(
    [Parameter(Mandatory=$true)]
    [ValidateSet("install", "uninstall", "status")]
    [string]$Action,

    [string]$Time = "02:00",

    [string[]]$ScanPaths,

    [string]$ExePath = ""
)

$TaskName = "WeChat Dedup Scanner"

function Get-WeChatDedupCommand {
    param([string]$ExePath, [string[]]$ScanPaths)

    # Try to find the Python module
    $pythonExe = Get-Command python -ErrorAction SilentlyContinue
    if ($pythonExe) {
        $cmd = $pythonExe.Source
        $args = @("-m", "wechat_dedup", "scan", "--use-trash", "--yes", "--no-color")
    } else {
        # Fall back to provided exe path
        if ($ExePath -and (Test-Path $ExePath)) {
            $cmd = $ExePath
            $args = @("scan", "--use-trash", "--yes", "--no-color")
        } else {
            Write-Error "Cannot find python or wechat-dedup.exe. Please install Python and wechat-dedup first."
            exit 1
        }
    }

    if ($ScanPaths) {
        $args += "--paths"
        $args += $ScanPaths
    }

    return @{ Exe = $cmd; Args = $args }
}

switch ($Action) {
    "install" {
        $cmdInfo = Get-WeChatDedupCommand -ExePath $ExePath -ScanPaths $ScanPaths
        $ArgumentString = $cmdInfo.Args -join ' '

        Write-Host "Installing scheduled task '$TaskName'..."
        Write-Host "  Command: $($cmdInfo.Exe) $ArgumentString"
        Write-Host "  Schedule: Daily at $Time"
        Write-Host ""

        $Action = New-ScheduledTaskAction -Execute $cmdInfo.Exe -Argument $ArgumentString
        $Trigger = New-ScheduledTaskTrigger -Daily -At $Time
        $Principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited
        $Settings = New-ScheduledTaskSettingsSet `
            -AllowStartIfOnBatteries `
            -DontStopIfGoingOnBatteries `
            -StartWhenAvailable `
            -MultipleInstances IgnoreNew

        try {
            Register-ScheduledTask `
                -TaskName $TaskName `
                -Action $Action `
                -Trigger $Trigger `
                -Principal $Principal `
                -Settings $Settings `
                -Description "Automatically clean WeChat duplicate files" `
                -Force

            Write-Host "============================================" -ForegroundColor Green
            Write-Host "  Scheduled task installed successfully!" -ForegroundColor Green
            Write-Host "  Task will run daily at $Time." -ForegroundColor Green
            Write-Host "============================================" -ForegroundColor Green
            Write-Host ""
            Write-Host "To check status, run: .\install_scheduled_task.ps1 -Action status"
            Write-Host "To uninstall, run:   .\install_scheduled_task.ps1 -Action uninstall"
        } catch {
            Write-Error "Failed to install task: $_"
            Write-Host ""
            Write-Host "Tip: You may need to run PowerShell as Administrator."
            exit 1
        }
    }

    "uninstall" {
        Write-Host "Removing scheduled task '$TaskName'..."
        $task = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
        if ($task) {
            Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
            Write-Host "Task removed successfully." -ForegroundColor Green
        } else {
            Write-Host "Task not found." -ForegroundColor Yellow
        }
    }

    "status" {
        $task = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
        if ($task) {
            $info = Get-ScheduledTaskInfo -TaskName $TaskName
            Write-Host "============================================"
            Write-Host "  Scheduled Task: $TaskName"
            Write-Host "============================================"
            Write-Host "  State:        $($task.State)"
            Write-Host "  Enabled:      $($task.Settings.Enabled)"
            Write-Host "  Last Run:     $($info.LastRunTime)"
            Write-Host "  Next Run:     $($info.NextRunTime)"
            Write-Host "  Last Result:  $($info.LastTaskResult)"
            Write-Host "============================================"
        } else {
            Write-Host "Scheduled task '$TaskName' not found." -ForegroundColor Yellow
            Write-Host "Install it with: .\install_scheduled_task.ps1 -Action install"
        }
    }
}
