@echo off
setlocal
cd /d "%~dp0"
where cl >nul 2>nul
if errorlevel 1 (
    for /f "usebackq delims=" %%i in (`"%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do call "%%i\VC\Auxiliary\Build\vcvars64.bat"
)
set "TSP_BUILD_TARGET=%~1"
if not defined TSP_BUILD_TARGET set "TSP_BUILD_TARGET=build"
if not exist "%TSP_BUILD_TARGET%" mkdir "%TSP_BUILD_TARGET%"
cl /nologo /Bv /std:c++17 /O2 /DNDEBUG /EHsc /W4 /MT /Fo:"%TSP_BUILD_TARGET%\\" /Fe:"%TSP_BUILD_TARGET%\tsp.exe" src\main.cpp src\held_karp.cpp src\greedy_2opt.cpp src\simulated_annealing.cpp src\lower_bounds.cpp
