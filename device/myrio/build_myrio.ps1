# Build icm20948_stream (myRIO-1900 device program) with zig.
#   powershell -ExecutionPolicy Bypass -File device\myrio\build_myrio.ps1         # myRIO (ARM) binary
#   powershell -ExecutionPolicy Bypass -File device\myrio\build_myrio.ps1 -Mock   # Windows mock for tests
# zig is used because Windows Smart App Control blocks NI's unsigned ARM linker.
# Target: ARM soft-float EABI, glibc <= 2.24 (NI Linux RT 2018), C++ runtime linked statically.
# zig is found via -Zig, $env:ZIG, ..\myRIO-EVS\build\accel-tools\ziglang\zig.exe, or PATH.
param([string]$Zig = "", [switch]$Mock)
$ErrorActionPreference = 'Stop'
$here = $PSScriptRoot
$repo = Resolve-Path "$here\..\.."
$src  = "$here\icm20948_stream"
$out  = "$repo\build\myrio"

$candidates = @($Zig, $env:ZIG, "$repo\..\myRIO-EVS\build\accel-tools\ziglang\zig.exe") | Where-Object { $_ }
$zigExe = $candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $zigExe) { $cmd = Get-Command zig -ErrorAction SilentlyContinue; if ($cmd) { $zigExe = $cmd.Source } }
if (-not $zigExe) { throw "zig not found: pass -Zig <path>, set ZIG, or install it (pip install ziglang)" }
New-Item -ItemType Directory -Force $out | Out-Null
$version = [regex]::Match((Get-Content "$src\main.cpp" -Raw), 'icm20948_stream v\d+').Value

if ($Mock) {
    $exe = "$out\icm20948_stream_mock.exe"
    Remove-Item -Force -ErrorAction SilentlyContinue $exe
    & $zigExe c++ -std=c++11 -O2 -Wall -Wextra -DICM_STREAM_MOCK "$src\main.cpp" "$here\bus\mock_bus.cpp" -lws2_32 -o $exe
    if ($LASTEXITCODE -ne 0) { throw "mock build failed" }
    Write-Host "BUILT $exe ($version, simulated sensor/FPGA)"
    exit 0
}

$target = @('-target', 'arm-linux-gnueabi.2.24', '-mcpu=cortex_a9')
$exe = "$out\icm20948_stream"
Remove-Item -Force -ErrorAction SilentlyContinue $exe, "$out\NiFpga.o"   # never ship a stale binary
& $zigExe cc @target -O2 -DMyRio_1900 "-I$here\ni_capi" -c "$here\ni_capi\NiFpga.c" -o "$out\NiFpga.o"
if ($LASTEXITCODE -ne 0) { throw "NiFpga.c failed to compile" }
& $zigExe c++ @target -std=c++11 -O2 -s -Wall -Wextra -Wno-nullability-completeness -DMyRio_1900 "-I$here\ni_capi" `
    "$src\main.cpp" "$here\bus\fpga_bus.cpp" "$out\NiFpga.o" -ldl -lpthread -o $exe
if ($LASTEXITCODE -ne 0) { throw "icm20948_stream failed to build" }

$bytes = [IO.File]::ReadAllBytes($exe)
$text = [Text.Encoding]::ASCII.GetString($bytes)
$built = [regex]::Match($text, 'icm20948_stream v\d+').Value
if ($bytes[18] -ne 40 -or $text -notmatch '/lib/ld-linux\.so\.3') { throw "output is not a myRIO (ARM soft-float) executable" }
$item = Get-Item $exe
Write-Host "BUILT $($item.FullName)"
Write-Host "      $built, $([math]::Round($item.Length/1KB)) KB, $($item.LastWriteTime)"
Write-Host "Deploy: scp `"$($item.FullName)`" admin@172.16.0.1:/home/admin/icm20948_stream_$($built -replace '.* ','')"
