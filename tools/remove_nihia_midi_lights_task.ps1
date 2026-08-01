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

$task = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
if ($null -ne $task) {
    if (Test-Path -LiteralPath $supervisorPath -PathType Leaf) {
        $stopRequest = Start-Process `
            -FilePath $supervisorPath `
            -ArgumentList "--request-stop" `
            -WindowStyle Hidden `
            -Wait `
            -PassThru
        if ($stopRequest.ExitCode -eq 0) {
            $stopDeadline = (Get-Date).AddSeconds(10)
            do {
                Start-Sleep -Milliseconds 200
                $task = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
            } while (
                $null -ne $task -and
                $task.State -eq "Running" -and
                (Get-Date) -lt $stopDeadline
            )
            if ($null -ne $task -and $task.State -eq "Running") {
                throw "The supervisor did not stop cleanly within ten seconds."
            }
        }
        else {
            Stop-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
        }
    }
    else {
        Stop-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
    }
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
