[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$taskName = "S88 MK2 NIHostIntegrationAgent Light Override"
$installDirectory = Join-Path $env:ProgramData "S88Mk2Lights"
$runtimeFiles = @(
    (Join-Path $installDirectory "run_nihia_midi_lights_override.ps1"),
    (Join-Path $installDirectory "override_nihia_midi_lights.js"),
    (Join-Path $installDirectory "s88-lights.exe"),
    (Join-Path $installDirectory "s88-nihia-supervisor.exe")
)
$supervisorPath = Join-Path $installDirectory "s88-nihia-supervisor.exe"

$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$principal = [Security.Principal.WindowsPrincipal]::new($identity)
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw "Run this remover from an elevated PowerShell (Run as administrator)."
}

function Get-SupervisorProcesses {
    return @(
        Get-CimInstance Win32_Process `
            -Filter "Name = 's88-nihia-supervisor.exe'" `
            -ErrorAction SilentlyContinue
    )
}

function Stop-AllSupervisorInstances {
    param([Parameter(Mandatory)][string] $ControlExecutablePath)

    $running = @(Get-SupervisorProcesses)
    if ($running.Count -eq 0) {
        return
    }
    if (-not (Test-Path -LiteralPath $ControlExecutablePath -PathType Leaf)) {
        throw "Supervisor processes are running, but no control executable is available."
    }

    $stopDeadline = (Get-Date).AddSeconds(15)
    do {
        $stopRequest = Start-Process `
            -FilePath $ControlExecutablePath `
            -ArgumentList "--request-stop" `
            -WindowStyle Hidden `
            -Wait `
            -PassThru
        Start-Sleep -Milliseconds 250
        $running = @(Get-SupervisorProcesses)
    } while ($running.Count -gt 0 -and (Get-Date) -lt $stopDeadline)

    if ($running.Count -gt 0) {
        $processIds = ($running.ProcessId -join ", ")
        throw "Supervisor process(es) did not stop cleanly: $processIds"
    }
}

$task = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
if ($null -ne $task) {
    Disable-ScheduledTask -TaskName $taskName | Out-Null
}

Stop-AllSupervisorInstances -ControlExecutablePath $supervisorPath

if ($null -ne $task) {
    Unregister-ScheduledTask -TaskName $taskName -Confirm:$false
    Write-Host "Removed scheduled task: $taskName"
}
else {
    Write-Host "Scheduled task is not installed: $taskName"
}

foreach ($runtimeFile in $runtimeFiles) {
    if (Test-Path -LiteralPath $runtimeFile -PathType Leaf) {
        Remove-Item -LiteralPath $runtimeFile -Force
        Write-Host "Removed runtime file: $runtimeFile"
    }
}

Write-Host "The runtime log was retained in: $installDirectory"
