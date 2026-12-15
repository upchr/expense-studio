$ErrorActionPreference = 'Stop'

$mingw = "$env:LOCALAPPDATA\Microsoft\WinGet\Packages\BrechtSanders.WinLibs.POSIX.UCRT_Microsoft.Winget.Source_8wekyb3d8bbwe\mingw64\bin"
if (-not (Test-Path "$mingw\x86_64-w64-mingw32-gcc.exe")) {
    $hit = Get-ChildItem "$env:LOCALAPPDATA\Microsoft\WinGet\Packages" -Directory -ErrorAction SilentlyContinue |
        Where-Object { $_.Name -like 'BrechtSanders.WinLibs*' } |
        ForEach-Object { Get-ChildItem $_.FullName -Directory -Recurse -ErrorAction SilentlyContinue } |
        Where-Object { Test-Path (Join-Path $_.FullName 'bin\x86_64-w64-mingw32-gcc.exe') } |
        Select-Object -First 1
    if ($hit) { $mingw = Join-Path $hit.FullName 'bin' }
}
if (-not (Test-Path "$mingw\x86_64-w64-mingw32-gcc.exe")) { throw "MinGW not found: $mingw" }

$cargo = "$env:USERPROFILE\.cargo\bin"
$parts = $env:PATH -split ';' | Where-Object { $_ -and ($_ -notlike '*Git\usr\bin*') }
$env:PATH = (@($mingw, $cargo) + $parts) -join ';'
$env:RUSTUP_TOOLCHAIN = 'stable-x86_64-pc-windows-gnu'
$env:CARGO_TARGET_X86_64_PC_WINDOWS_GNU_LINKER = "$mingw\x86_64-w64-mingw32-gcc.exe"
$env:CC_x86_64_pc_windows_gnu = "$mingw\x86_64-w64-mingw32-gcc.exe"
$env:CXX_x86_64_pc_windows_gnu = "$mingw\x86_64-w64-mingw32-g++.exe"
$env:AR_x86_64_pc_windows_gnu = "$mingw\x86_64-w64-mingw32-ar.exe"

Set-Location $PSScriptRoot
Write-Host "toolchain: $env:RUSTUP_TOOLCHAIN"
Write-Host "gcc      : $mingw\x86_64-w64-mingw32-gcc.exe"
& .\node_modules\.bin\tauri.cmd build --target x86_64-pc-windows-gnu --no-bundle
