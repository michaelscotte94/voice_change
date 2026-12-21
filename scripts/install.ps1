$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

function Write-Step($Message) {
    Write-Host ""
    Write-Host "==> $Message" -ForegroundColor Cyan
}

function Find-Python312 {
    $candidates = @(
        "$env:LocalAppData\Programs\Python\Python312\python.exe",
        "$env:ProgramFiles\Python312\python.exe",
        "$Root\tools\python\python.exe"
    )
    foreach ($path in $candidates) {
        if (Test-Path $path) { return $path }
    }
    $py = Get-Command py -ErrorAction SilentlyContinue
    if ($py) {
        try {
            $exe = & py -3.12 -c "import sys; print(sys.executable)" 2>$null
            if ($exe -and (Test-Path $exe.Trim())) { return $exe.Trim() }
        } catch {}
    }
    $python = Get-Command python -ErrorAction SilentlyContinue
    if ($python) {
        try {
            $ver = & python -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')"
            if ($ver.Trim() -eq "3.12") { return $python.Source }
        } catch {}
    }
    return $null
}

function Get-DriverCudaVersion {
    try {
        $smi = & nvidia-smi 2>$null | Out-String
        if ($smi -match "CUDA Version:\s+([0-9]+)\.([0-9]+)") {
            return [version]"$($Matches[1]).$($Matches[2])"
        }
    } catch {}
    return $null
}

Write-Host "US Voice for Calls - installer" -ForegroundColor Green
Write-Host "This installs Python, the speech models, and the virtual microphone driver."

Write-Step "Checking Python 3.12"
$python = Find-Python312
if (-not $python) {
    Write-Host "Python 3.12 was not found. Downloading the official installer..."
    $installer = Join-Path $env:TEMP "python-3.12.10-amd64.exe"
    Invoke-WebRequest -Uri "https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe" -OutFile $installer
    Write-Host "Installing Python 3.12.10 for this user..."
    $args = "/quiet InstallAllUsers=0 PrependPath=1 Include_test=0 Include_launcher=1 Include_pip=1 Include_tcltk=1 SimpleInstall=1"
    $proc = Start-Process -FilePath $installer -ArgumentList $args -Wait -PassThru
    if ($proc.ExitCode -ne 0) {
        throw "Python installer failed with exit code $($proc.ExitCode)."
    }
    $env:Path = "$env:LocalAppData\Programs\Python\Python312;$env:LocalAppData\Programs\Python\Python312\Scripts;" + $env:Path
    $python = Find-Python312
    if (-not $python) {
        throw "Python installed, but python.exe was not found. Close this window and run Install.bat again."
    }
}
Write-Host "Using Python: $python"

Write-Step "Creating the app environment"
$venvPython = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPython)) {
    & $python -m venv (Join-Path $Root ".venv")
}
& $venvPython -m pip install --upgrade pip setuptools wheel

Write-Step "Installing GPU or CPU speech runtime"
$cuda = Get-DriverCudaVersion
$torchIndex = "https://download.pytorch.org/whl/cpu"
$torchSpec = "torch==2.15.0"
if ($cuda -and $cuda -ge [version]"12.6") {
    Write-Host "NVIDIA driver supports CUDA $cuda. Installing GPU PyTorch."
    $torchIndex = "https://download.pytorch.org/whl/cu126"
} elseif ($cuda -and $cuda -ge [version]"11.8") {
    Write-Host "NVIDIA driver supports CUDA $cuda. Installing CUDA 11.8 PyTorch."
    $torchIndex = "https://download.pytorch.org/whl/cu118"
    $torchSpec = "torch==2.6.0"
} else {
    Write-Host "This NVIDIA driver is too old for current GPU PyTorch builds." -ForegroundColor Yellow
    Write-Host "The app will run on CPU for now. For lower delay, update the NVIDIA driver, reboot, then run Install.bat again."
    Write-Host "Driver download: https://www.nvidia.com/Download/index.aspx"
}
& $venvPython -m pip install $torchSpec --index-url $torchIndex

Write-Step "Installing the voice app packages"
& $venvPython -m pip install -r (Join-Path $Root "requirements.txt")
& $venvPython -m pip install "torch==2.15.0" --index-url $torchIndex

Write-Step "Downloading speech models"
$env:HF_HUB_DISABLE_SYMLINKS_WARNING = "1"
$env:HF_HUB_DISABLE_XET = "1"
& $venvPython -c "from app.engine import VoiceEngine; VoiceEngine(on_status=print).load_models(); print('Models ready.')"

Write-Step "Downloading VB-CABLE virtual microphone"
$cableZip = Join-Path $env:TEMP "VBCABLE_Driver_Pack46.zip"
$cableDir = Join-Path $Root "drivers\VBCABLE"
Invoke-WebRequest -Uri "https://download.vb-audio.com/Download_CABLE/VBCABLE_Driver_Pack46.zip" -OutFile $cableZip
if (Test-Path $cableDir) { Remove-Item $cableDir -Recurse -Force }
New-Item -ItemType Directory -Force -Path $cableDir | Out-Null
Expand-Archive -Path $cableZip -DestinationPath $cableDir -Force
$setup = Get-ChildItem -Path $cableDir -Recurse -Filter "VBCABLE_Setup_x64.exe" | Select-Object -First 1
if (-not $setup) {
    throw "VB-CABLE setup file was not found in the downloaded package."
}

$cableInstalled = Get-PnpDevice -ErrorAction SilentlyContinue | Where-Object { $_.FriendlyName -match "VB-Audio Virtual Cable|CABLE Input|CABLE Output" }
if ($cableInstalled) {
    Write-Host "VB-CABLE already looks installed."
} else {
    Write-Host "Windows will ask for permission to install the virtual microphone driver."
    Write-Host "Click Yes on the admin prompt. A reboot is required after the driver installs."
    try {
        Start-Process -FilePath $setup.FullName -Verb RunAs -Wait
        Write-Host "VB-CABLE setup finished. Please reboot before using the app on a call." -ForegroundColor Yellow
    } catch {
        Write-Host "Could not launch the VB-CABLE installer automatically." -ForegroundColor Yellow
        Write-Host "Right-click this file and choose Run as administrator:"
        Write-Host $setup.FullName
    }
}

Write-Step "Creating a desktop shortcut"
$desktop = [Environment]::GetFolderPath("Desktop")
$shortcutPath = Join-Path $desktop "US Voice for Calls.lnk"
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($shortcutPath)
$shortcut.TargetPath = Join-Path $Root "Start Voice App.bat"
$shortcut.WorkingDirectory = $Root
$shortcut.WindowStyle = 1
$shortcut.Description = "US Voice for Calls"
$shortcut.Save()

Write-Host ""
Write-Host "Install finished." -ForegroundColor Green
Write-Host "1. If VB-CABLE was just installed, reboot now."
Write-Host "2. Double-click 'US Voice for Calls' on your desktop."
Write-Host "3. Press Test my voice, then Start."
Write-Host "4. In Google Meet, set the microphone to: CABLE Output (VB-Audio Virtual Cable)"
