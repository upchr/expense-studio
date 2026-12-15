$ErrorActionPreference = 'Stop'

# MinGW 查找顺序：MINGW_BIN 环境变量 → WinGet WinLibs → CI 常见路径 → PATH
$mingw = $null
$candidates = @()
if ($env:MINGW_BIN) { $candidates += $env:MINGW_BIN }
$candidates += "$env:LOCALAPPDATA\Microsoft\WinGet\Packages\BrechtSanders.WinLibs.POSIX.UCRT_Microsoft.Winget.Source_8wekyb3d8bbwe\mingw64\bin"
$candidates += 'C:\ProgramData\mingw64\mingw64\bin'
$candidates += 'C:\ProgramData\mingw64\bin'
foreach ($c in $candidates) {
    if ($c -and (Test-Path (Join-Path $c 'x86_64-w64-mingw32-gcc.exe'))) { $mingw = $c; break }
}
if (-not $mingw) {
    $hit = Get-ChildItem "$env:LOCALAPPDATA\Microsoft\WinGet\Packages" -Directory -ErrorAction SilentlyContinue |
        Where-Object { $_.Name -like 'BrechtSanders.WinLibs*' } |
        ForEach-Object { Get-ChildItem $_.FullName -Directory -Recurse -ErrorAction SilentlyContinue } |
        Where-Object { Test-Path (Join-Path $_.FullName 'bin\x86_64-w64-mingw32-gcc.exe') } |
        Select-Object -First 1
    if ($hit) { $mingw = Join-Path $hit.FullName 'bin' }
}
if (-not $mingw) {
    $gcc = Get-Command x86_64-w64-mingw32-gcc -ErrorAction SilentlyContinue
    if ($gcc) { $mingw = Split-Path $gcc.Source }
}
if (-not $mingw -or -not (Test-Path (Join-Path $mingw 'x86_64-w64-mingw32-gcc.exe'))) {
    throw "MinGW not found. Install WinLibs or set MINGW_BIN to the folder containing x86_64-w64-mingw32-gcc.exe"
}

$cargo = "$env:USERPROFILE\.cargo\bin"
$parts = $env:PATH -split ';' | Where-Object { $_ -and ($_ -notlike '*Git\usr\bin*') }
$env:PATH = (@($mingw, $cargo) + $parts) -join ';'
if (-not (Get-Command node -ErrorAction SilentlyContinue)) {
    $npmCmd = Get-Command npm.cmd -ErrorAction SilentlyContinue
    if ($npmCmd) { $env:PATH = "$(Split-Path $npmCmd.Source);$env:PATH" }
}
$env:RUSTUP_TOOLCHAIN = 'stable-x86_64-pc-windows-gnu'
$env:CARGO_TARGET_X86_64_PC_WINDOWS_GNU_LINKER = "$mingw\x86_64-w64-mingw32-gcc.exe"
$env:CC_x86_64_pc_windows_gnu = "$mingw\x86_64-w64-mingw32-gcc.exe"
$env:CXX_x86_64_pc_windows_gnu = "$mingw\x86_64-w64-mingw32-g++.exe"
$env:AR_x86_64_pc_windows_gnu = "$mingw\x86_64-w64-mingw32-ar.exe"

Set-Location $PSScriptRoot
Write-Host "toolchain: $env:RUSTUP_TOOLCHAIN"
Write-Host "gcc      : $mingw\x86_64-w64-mingw32-gcc.exe"
& .\node_modules\.bin\tauri.cmd build --target x86_64-pc-windows-gnu --no-bundle
