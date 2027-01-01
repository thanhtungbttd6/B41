$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$redist = Join-Path $PSScriptRoot "redist\vc_redist.x64.exe"
if (-not (Test-Path $redist)) {
    throw "Thieu redist\vc_redist.x64.exe. Tai tu https://aka.ms/vc14/vc_redist.x64.exe va dat dung duong dan."
}

Write-Host "[1/3] Kiem tra Python va thu vien..."
python --version
if ($LASTEXITCODE -ne 0) { throw "Khong chay duoc Python." }

Write-Host "[2/3] Bien dich Cython..."
python setup.py build_ext --inplace
if ($LASTEXITCODE -ne 0) { throw "Cython build that bai." }

Write-Host "[3/3] Dong goi PyInstaller..."
python -m PyInstaller `
    --noconfirm `
    --clean `
    --onedir `
    --windowed `
    --name ShootingApp_BiaDo `
    --icon "assets\app_icon.ico" `
    --add-data "config.json;." `
    --add-data "assets;assets" `
    --collect-all cv2 `
    --collect-all pygame `
    --collect-all PySide6 `
    --collect-all shiboken6 `
    --collect-submodules pynput.keyboard `
    --hidden-import=module.red_target `
    --hidden-import=utils.recognition_manager `
    main.py
if ($LASTEXITCODE -ne 0) { throw "PyInstaller that bai." }

$isscCandidates = @(
    "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
    "$env:ProgramFiles\Inno Setup 6\ISCC.exe"
)
$issc = $isscCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $issc) { throw "Khong tim thay Inno Setup 6 (ISCC.exe)." }

Write-Host "Dang tao bo cai Inno Setup..."
& $issc "installer_script.iss"
if ($LASTEXITCODE -ne 0) { throw "Inno Setup compile that bai." }

Write-Host "HOAN TAT. Kiem tra bo cai trong thu muc installers."
