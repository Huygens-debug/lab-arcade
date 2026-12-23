@echo off
setlocal EnableExtensions
rem ==========================================================================
rem  Lab Arcade - build a release on your PC
rem
rem  Double-click this file, or run it from a Command Prompt in this folder.
rem  It stops at the first problem and tells you which step failed.
rem
rem    1. Read the version from version.txt
rem    2. Check the tools (uv, vpk) are installed
rem    3. Set up the Python environment in .venv
rem    4. Stage the menu and tools (built-in fonts, tool list)
rem    5. PyInstaller: build the program folder   dist\LabArcade\
rem    6. Start the built program once as a self-test
rem    7. Velopack: fetch the previous release (for small "delta" updates)
rem    8. Velopack: pack the installer and update packages into Releases\
rem    9. Print the SHA-256 checksum of the installer
rem
rem  Nothing is uploaded. Test the installer first, then run publish_release.bat.
rem  GitHub Actions (.github\workflows\release.yml) runs this same file.
rem ==========================================================================

cd /d "%~dp0"

rem NEVER change PACK_ID: installed copies find their updates by it.
set PACK_ID=LabArcade
set "PACK_TITLE=Lab Arcade"
set REPO_URL=https://github.com/huygens-debug/lab-arcade
rem vpk must be the same version as velopack in requirements.txt
set VPK_VERSION=1.2.161
set "PY=.venv\Scripts\python.exe"

rem ---- 1. version -----------------------------------------------------------
set "VERSION="
for /f "usebackq tokens=1" %%v in ("version.txt") do if not defined VERSION set "VERSION=%%v"
echo(%VERSION%| findstr /r /x "[0-9][0-9]*\.[0-9][0-9]*\.[0-9][0-9]*" >nul
if errorlevel 1 (
  echo [FAIL] version.txt must hold a version like 1.0.2, not "%VERSION%".
  goto :fail
)
echo.
echo === Building %PACK_TITLE% %VERSION% ===

rem ---- 2. tools -------------------------------------------------------------
where uv >nul 2>&1
if errorlevel 1 (
  echo [FAIL] uv is not installed or not on PATH.
  goto :fail
)
where vpk >nul 2>&1
if errorlevel 1 (
  echo [FAIL] vpk is not installed. Run:  dotnet tool install -g vpk --version %VPK_VERSION%
  goto :fail
)
dotnet tool list -g | findstr /r /c:"^vpk  *%VPK_VERSION% " >nul
if errorlevel 1 (
  echo [FAIL] vpk is not version %VPK_VERSION%. Run:  dotnet tool update -g vpk --version %VPK_VERSION%
  goto :fail
)
rem The self-test uses the app's own port, so an open copy would make it fail.
netstat -ano -p TCP | findstr /r /c:"127\.0\.0\.1:47613 .*LISTENING" >nul
if not errorlevel 1 (
  echo [FAIL] Lab Arcade is open. Close it and run this again.
  goto :fail
)
echo [ok] uv and vpk %VPK_VERSION% found

rem ---- 3. environment -------------------------------------------------------
echo.
echo --- Step 3: Python environment ---
if not exist "%PY%" uv venv --python 3.12 .venv
if not exist "%PY%" (
  echo [FAIL] uv could not make the Python environment.
  goto :fail
)
uv pip install --python "%PY%" -r requirements.txt
if errorlevel 1 (
  echo [FAIL] uv could not install the packages in requirements.txt.
  goto :fail
)

rem ---- 4. stage -------------------------------------------------------------
echo.
echo --- Step 4: menu and tools ---
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist
"%PY%" app\make_manifest.py --repo %REPO_URL%
if errorlevel 1 (
  echo [FAIL] The menu and tools could not be prepared. The lines above say why.
  goto :fail
)

rem ---- 5. PyInstaller -------------------------------------------------------
echo.
echo --- Step 5: PyInstaller (program folder) ---
"%PY%" -m PyInstaller --noconfirm --clean --windowed --onedir --name %PACK_ID% --icon app/icon.ico --paths app --collect-binaries velopack --add-data "build/site;site" --add-data "build/build_info.json;." app/lab_arcade.py
if errorlevel 1 (
  echo [FAIL] PyInstaller failed. The lines above say why.
  goto :fail
)
if not exist "dist\%PACK_ID%\%PACK_ID%.exe" (
  echo [FAIL] dist\%PACK_ID%\%PACK_ID%.exe was not made.
  goto :fail
)

rem ---- 6. self-test ---------------------------------------------------------
echo.
echo --- Step 6: self-test ---
powershell -NoProfile -Command "$p = Start-Process 'dist\%PACK_ID%\%PACK_ID%.exe' -ArgumentList '--smoke-test' -PassThru; $null = $p.Handle; if (-not $p.WaitForExit(90000)) { $p.Kill(); exit 1 }; exit $p.ExitCode"
if errorlevel 1 (
  echo [FAIL] The built program failed its self-test.
  goto :fail
)
echo [ok] The built program serves its menu and tools

rem ---- 7. previous release --------------------------------------------------
echo.
echo --- Step 7: previous release from GitHub (for delta updates) ---
if exist Releases rmdir /s /q Releases
if exist Releases (
  echo [FAIL] The old Releases folder is in use. Close anything open from it and run this again.
  goto :fail
)
rem Without the token vpk sees only published releases, never your unpublished drafts.
set "VPK_TOKEN="
vpk download github --repoUrl %REPO_URL% --outputDir Releases
if errorlevel 1 (
  echo [warn] Could not download the previous release. Check the internet connection:
  echo        without it, users get a full download instead of a small delta.
)
if exist "Releases\%PACK_ID%-%VERSION%-full.nupkg" (
  echo [FAIL] %VERSION% is already published. Raise version.txt first.
  goto :fail
)

rem ---- 8. pack --------------------------------------------------------------
echo.
echo --- Step 8: Velopack pack ---
vpk pack --packId %PACK_ID% --packVersion %VERSION% --runtime win-x64 --packDir "dist\%PACK_ID%" --mainExe %PACK_ID%.exe --packTitle "%PACK_TITLE%" --icon app\icon.ico --releaseNotes release_notes.md --framework webview2 --noPortable --outputDir Releases
if errorlevel 1 (
  echo [FAIL] vpk pack failed. The lines above say why. If it says a newer version
  echo        exists, raise version.txt.
  goto :fail
)

rem ---- 9. checksum ----------------------------------------------------------
set "SETUP=Releases\%PACK_ID%-win-Setup.exe"
if not exist "%SETUP%" (
  echo [FAIL] %SETUP% was not made.
  goto :fail
)
set "SHA="
for /f "usebackq delims=" %%h in (`powershell -NoProfile -Command "(Get-FileHash -Algorithm SHA256 -LiteralPath '%SETUP%').Hash"`) do set "SHA=%%h"
if not defined SHA (
  echo [FAIL] Could not work out the SHA-256 checksum.
  goto :fail
)
> "Releases\SHA256-%VERSION%.txt" echo SHA-256 of %PACK_ID%-win-Setup.exe: %SHA%

echo.
echo ==========================================================================
echo  Built %PACK_TITLE% %VERSION%
echo  Installer: %CD%\%SETUP%
echo  SHA-256:   %SHA%
echo.
echo  Next: install it from Releases\ and test it. If it works, run
echo  publish_release.bat to upload it to GitHub as a draft.
echo ==========================================================================
echo.
if not defined CI pause
exit /b 0

:fail
echo.
echo Build stopped. Nothing was uploaded.
if not defined CI pause
exit /b 1
