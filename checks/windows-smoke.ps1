#requires -Version 7.0
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Executable,
    [string[]]$ArgumentList = @(),
    [ValidateRange(1, 300)][int]$TimeoutSeconds = 20
)
$ErrorActionPreference = 'Stop'
if (-not $IsWindows) { throw 'Windows and an interactive desktop are required' }
if (-not [Environment]::UserInteractive) { throw 'An interactive Windows desktop is required' }
$file = Get-Item -LiteralPath $Executable
if ($file -isnot [IO.FileInfo] -or $file.Extension -ne '.exe') {
    throw 'Executable must be an existing .exe file'
}

if (-not ('SharedCi.SmokeWindows' -as [type])) {
    Add-Type -TypeDefinition @'
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
namespace SharedCi {
    public static class SmokeWindows {
        private delegate bool Callback(IntPtr window, IntPtr unused);
        [DllImport("user32.dll")] private static extern bool EnumWindows(Callback callback, IntPtr unused);
        [DllImport("user32.dll")] private static extern bool IsWindowVisible(IntPtr window);
        [DllImport("user32.dll")] private static extern bool IsIconic(IntPtr window);
        [DllImport("user32.dll")] private static extern bool IsHungAppWindow(IntPtr window);
        [DllImport("user32.dll")] private static extern uint GetWindowThreadProcessId(IntPtr window, out uint pid);
        public static IntPtr Find(int[] owned) {
            HashSet<int> ids = new HashSet<int>(owned);
            IntPtr found = IntPtr.Zero;
            EnumWindows((IntPtr window, IntPtr unused) => {
                uint pid;
                if (GetWindowThreadProcessId(window, out pid) != 0 && ids.Contains((int)pid) &&
                    IsWindowVisible(window) && !IsIconic(window) && !IsHungAppWindow(window)) {
                    found = window;
                    return false;
                }
                return true;
            }, IntPtr.Zero);
            return found;
        }
    }
}
'@
}

$startInfo = [Diagnostics.ProcessStartInfo]::new($file.FullName)
$startInfo.UseShellExecute = $false
$startInfo.WorkingDirectory = $file.DirectoryName
foreach ($argument in $ArgumentList) { $startInfo.ArgumentList.Add($argument) }
$tracked = [Collections.Generic.Dictionary[int, Diagnostics.Process]]::new()
$root = [Diagnostics.Process]::Start($startInfo)
try {
    $tracked.Add($root.Id, $root)
    $clock = [Diagnostics.Stopwatch]::StartNew()
    $previous = [IntPtr]::Zero
    while ($clock.Elapsed.TotalSeconds -lt $TimeoutSeconds) {
        if ($root.HasExited) { throw "Process exited before opening a stable window (exit code $($root.ExitCode))" }
        $snapshot = Get-CimInstance -ClassName Win32_Process -Property ProcessId, ParentProcessId, CreationDate -OperationTimeoutSec 3
        do {
            $added = $false
            foreach ($entry in $snapshot) {
                $id = [int]$entry.ProcessId
                $parentId = [int]$entry.ParentProcessId
                if ($tracked.ContainsKey($id) -or -not $tracked.ContainsKey($parentId)) { continue }
                $parent = $tracked[$parentId]
                if ($parent.HasExited -or $entry.CreationDate -lt $parent.StartTime) { continue }
                try { $candidate = [Diagnostics.Process]::GetProcessById($id) }
                catch [ArgumentException] { continue }
                try {
                    # Compare the captured process, not just a PID from the snapshot.
                    $created = $candidate.StartTime
                    if ([Math]::Abs(($created - $entry.CreationDate).TotalMilliseconds) -ge 1) { continue }
                    $tracked.Add($id, $candidate)
                    $added = $true
                    $candidate = $null
                } catch [InvalidOperationException] {
                    continue
                } finally {
                    if ($null -ne $candidate) { $candidate.Dispose() }
                }
            }
        } while ($added)
        $active = [int[]]@($tracked.Values | Where-Object { -not $_.HasExited } | ForEach-Object Id)
        $window = [SharedCi.SmokeWindows]::Find($active)
        if ($window -ne [IntPtr]::Zero -and $window -eq $previous -and $clock.Elapsed.TotalSeconds -lt $TimeoutSeconds) {
            Write-Output 'Visible Windows application window detected'
            return
        }
        $previous = $window
        Start-Sleep -Milliseconds 250
    }
    throw "No visible window within $TimeoutSeconds seconds"
} finally {
    $cleanupErrors = @()
    foreach ($process in @($root) + @($tracked.Values | Where-Object { $_ -ne $root })) {
        try {
            if (-not $process.HasExited) {
                $process.Kill($true)
                if (-not $process.WaitForExit(5000)) { throw "Process $($process.Id) did not exit" }
            }
        } catch [InvalidOperationException] {
            if (-not $process.HasExited) { $cleanupErrors += $_.Exception.Message }
        } catch {
            $cleanupErrors += $_.Exception.Message
        } finally {
            $process.Dispose()
        }
    }
    if ($cleanupErrors.Count) { throw ('Windows smoke cleanup failed: ' + ($cleanupErrors -join '; ')) }
}
