[CmdletBinding()]
param(
    [string] $FridaPath,
    [string] $PythonPath,
    [switch] $NoStart
)

$ErrorActionPreference = "Stop"
$taskName = "S88 MK2 NIHostIntegrationAgent Light Override"
$installDirectory = Join-Path $env:ProgramData "S88Mk2Lights"
$sourceHookPath = Join-Path $PSScriptRoot "override_nihia_midi_lights.js"
$sourceSupervisorPath = Join-Path $PSScriptRoot "nihia_supervisor.py"
$buildEntryPath = Join-Path $PSScriptRoot "s88_lights_entry.py"
$repositoryRoot = Split-Path -Parent $PSScriptRoot
$hookPath = Join-Path $installDirectory "override_nihia_midi_lights.js"
$s88LightsPath = Join-Path $installDirectory "s88-lights.exe"
$supervisorPath = Join-Path $installDirectory "s88-nihia-supervisor.exe"

$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$principal = [Security.Principal.WindowsPrincipal]::new($identity)
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw "Run this installer from an elevated PowerShell (Run as administrator)."
}

if ([string]::IsNullOrWhiteSpace($FridaPath)) {
    $fridaCommand = Get-Command frida.exe -ErrorAction SilentlyContinue
    if ($null -eq $fridaCommand) {
        throw "frida.exe was not found. Install frida-tools, reopen PowerShell, or pass -FridaPath C:\path\to\frida.exe."
    }
    $FridaPath = $fridaCommand.Source
}

$FridaPath = [System.IO.Path]::GetFullPath($FridaPath)
if (-not (Test-Path -LiteralPath $FridaPath -PathType Leaf)) {
    throw "Frida executable not found: $FridaPath"
}

if ([string]::IsNullOrWhiteSpace($PythonPath)) {
    $fridaEnvironment = Split-Path -Parent (Split-Path -Parent $FridaPath)
    $fridaPython = Join-Path $fridaEnvironment "python.exe"
    if (Test-Path -LiteralPath $fridaPython -PathType Leaf) {
        $PythonPath = $fridaPython
    }
    else {
        $pythonCommand = Get-Command python.exe -ErrorAction SilentlyContinue
        if ($null -eq $pythonCommand) {
            throw "python.exe was not found. Pass -PythonPath C:\path\to\python.exe."
        }
        $PythonPath = $pythonCommand.Source
    }
}

$PythonPath = [System.IO.Path]::GetFullPath($PythonPath)
if (-not (Test-Path -LiteralPath $PythonPath -PathType Leaf)) {
    throw "Python executable not found: $PythonPath"
}

& $PythonPath -c "import PyInstaller, frida, hid" 2>$null
if ($LASTEXITCODE -ne 0) {
    throw "The build environment needs PyInstaller, Frida, and hidapi."
}

$buildRoot = Join-Path ([System.IO.Path]::GetTempPath()) (
    "S88Mk2Lights-build-" + [guid]::NewGuid().ToString("N")
)
$buildRoot = [System.IO.Path]::GetFullPath($buildRoot)
$tempRoot = [System.IO.Path]::GetFullPath([System.IO.Path]::GetTempPath())
if (-not $buildRoot.StartsWith($tempRoot, [StringComparison]::OrdinalIgnoreCase)) {
    throw "Refusing to use a build directory outside the Windows temporary directory: $buildRoot"
}

New-Item -ItemType Directory -Path $buildRoot | Out-Null
try {
    $distPath = Join-Path $buildRoot "dist"
    $workPath = Join-Path $buildRoot "work"
    $specPath = Join-Path $buildRoot "spec"
    $sourceStagePath = Join-Path $buildRoot "source"
    New-Item -ItemType Directory -Path $distPath, $workPath, $specPath, $sourceStagePath | Out-Null
    $stagedBuildEntryPath = Join-Path $sourceStagePath "s88_lights_entry.py"
    $stagedSupervisorPath = Join-Path $sourceStagePath "nihia_supervisor.py"
    Copy-Item -LiteralPath $buildEntryPath -Destination $stagedBuildEntryPath
    Copy-Item -LiteralPath $sourceSupervisorPath -Destination $stagedSupervisorPath

    Push-Location -LiteralPath $repositoryRoot
    try {
        & $PythonPath -m PyInstaller `
            --noconfirm `
            --clean `
            --onefile `
            --name "s88-lights" `
            --paths $repositoryRoot `
            --hidden-import hid `
            --distpath $distPath `
            --workpath $workPath `
            --specpath $specPath `
            $stagedBuildEntryPath
        $buildExitCode = $LASTEXITCODE

        if ($buildExitCode -eq 0) {
            & $PythonPath -m PyInstaller `
                --noconfirm `
                --clean `
                --onefile `
                --windowed `
                --name "s88-nihia-supervisor" `
                --hidden-import frida `
                --distpath $distPath `
                --workpath (Join-Path $workPath "supervisor") `
                --specpath $specPath `
                $stagedSupervisorPath
            $buildExitCode = $LASTEXITCODE
        }
    }
    finally {
        Pop-Location
    }
    if ($buildExitCode -ne 0) {
        throw "PyInstaller failed to build s88-lights.exe (exit code $buildExitCode)."
    }

    $builtS88LightsPath = Join-Path $distPath "s88-lights.exe"
    $builtSupervisorPath = Join-Path $distPath "s88-nihia-supervisor.exe"
    if (-not (Test-Path -LiteralPath $builtS88LightsPath -PathType Leaf)) {
        throw "PyInstaller completed but did not produce: $builtS88LightsPath"
    }
    if (-not (Test-Path -LiteralPath $builtSupervisorPath -PathType Leaf)) {
        throw "PyInstaller completed but did not produce: $builtSupervisorPath"
    }

    $existingTask = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
    if ($null -ne $existingTask) {
        if (Test-Path -LiteralPath $supervisorPath -PathType Leaf) {
            $stopRequest = Start-Process `
                -FilePath $supervisorPath `
                -ArgumentList "--request-stop" `
                -WindowStyle Hidden `
                -Wait `
                -PassThru
            $stopRequestExitCode = $stopRequest.ExitCode
            if ($stopRequestExitCode -eq 0) {
                $stopDeadline = (Get-Date).AddSeconds(10)
                do {
                    Start-Sleep -Milliseconds 200
                    $existingTask = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
                } while (
                    $null -ne $existingTask -and
                    $existingTask.State -eq "Running" -and
                    (Get-Date) -lt $stopDeadline
                )
                if ($null -ne $existingTask -and $existingTask.State -eq "Running") {
                    throw "The existing supervisor did not stop cleanly within ten seconds."
                }
            }
            else {
                Stop-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
            }
        }
        else {
            # One-time migration from the original PowerShell/Frida CLI task.
            Stop-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
        }
    }

    if (-not (Test-Path -LiteralPath $installDirectory -PathType Container)) {
        New-Item -ItemType Directory -Path $installDirectory -Force | Out-Null
    }

    Copy-Item -LiteralPath $sourceHookPath -Destination $hookPath -Force
    Copy-Item -LiteralPath $builtS88LightsPath -Destination $s88LightsPath -Force
    Copy-Item -LiteralPath $builtSupervisorPath -Destination $supervisorPath -Force
}
finally {
    if (
        (Test-Path -LiteralPath $buildRoot -PathType Container) -and
        $buildRoot.StartsWith($tempRoot, [StringComparison]::OrdinalIgnoreCase)
    ) {
        Remove-Item -LiteralPath $buildRoot -Recurse -Force
    }
}

$arguments = "--hook-path `"$hookPath`" --helper-path `"$s88LightsPath`" " +
    "--log-path `"$(Join-Path $installDirectory 'frida-override.log')`""

$action = New-ScheduledTaskAction -Execute $supervisorPath -Argument $arguments
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $identity.Name
$taskPrincipal = New-ScheduledTaskPrincipal `
    -UserId $identity.Name `
    -LogonType Interactive `
    -RunLevel Highest
$settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -MultipleInstances IgnoreNew `
    -RestartCount 3 `
    -RestartInterval (New-TimeSpan -Minutes 1) `
    -StartWhenAvailable
$settings.CimInstanceProperties["AllowHardTerminate"].Value = $false

Register-ScheduledTask `
    -TaskName $taskName `
    -Action $action `
    -Trigger $trigger `
    -Principal $taskPrincipal `
    -Settings $settings `
    -Description "Keeps the Frida MIDI light override attached and detaches it cleanly at sign-out or shutdown." `
    -Force | Out-Null

if (-not $NoStart) {
    Start-ScheduledTask -TaskName $taskName
}

Write-Host "Installed scheduled task: $taskName"
Write-Host "Runtime files: $installDirectory"
Write-Host "Frida: $FridaPath"
Write-Host "Standalone helper: $s88LightsPath"
Write-Host "Windowed supervisor: $supervisorPath"
Write-Host "Log: $(Join-Path $installDirectory 'frida-override.log')"
