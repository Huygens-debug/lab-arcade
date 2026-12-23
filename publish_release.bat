@echo off
setlocal EnableExtensions
rem ==========================================================================
rem  Lab Arcade - upload a built release to GitHub as a DRAFT
rem
rem  Run this only after build_release.bat succeeded and you tested the
rem  installer. Drafts are invisible to users and to the app's update check
rem  until you open the draft on GitHub, paste the checksum, and publish it.
rem
rem  It needs a release token in the user environment variable VPK_TOKEN with
rem  "Contents: Read and write" on lab-arcade. The token is never printed.
rem ==========================================================================

cd /d "%~dp0"
set PACK_ID=LabArcade
set REPO_URL=https://github.com/huygens-debug/lab-arcade
set "VERSION="
for /f "usebackq tokens=1" %%v in ("version.txt") do if not defined VERSION set "VERSION=%%v"

if not defined VPK_TOKEN (
  echo [FAIL] The VPK_TOKEN environment variable is not set in this window.
  goto :fail
)
if not exist "Releases\SHA256-%VERSION%.txt" (
  echo [FAIL] Releases\ has no finished build of version %VERSION%. Run build_release.bat first.
  goto :fail
)

rem The website is published from the tag, so it should mark the commit you built.
powershell -NoProfile -Command "[Net.ServicePointManager]::SecurityProtocol = 'Tls12'; try { $null = Invoke-RestMethod 'https://api.github.com/repos/huygens-debug/lab-arcade/git/ref/tags/v%VERSION%'; exit 0 } catch { exit 1 }"
if errorlevel 1 (
  echo [warn] Tag v%VERSION% was not found on GitHub. If you go on, publishing the draft
  echo        creates it on the newest commit in main.
)

echo.
echo About to upload Lab Arcade %VERSION% to
echo   %REPO_URL%/releases
echo as a DRAFT with tag v%VERSION%. The release notes begin:
powershell -NoProfile -Command "Get-Content release_notes.md -TotalCount 1"
echo.
if defined CI goto :upload
choice /c YN /m "Continue"
if errorlevel 2 goto :cancel

:upload
vpk upload github --repoUrl %REPO_URL% --outputDir Releases --releaseName "Lab Arcade %VERSION%" --tag v%VERSION%
if errorlevel 1 (
  echo [FAIL] Upload failed. Common causes: the token expired or lacks
  echo        "Contents: Read and write" on lab-arcade, or v%VERSION% already has a
  echo        release or draft. Delete an old draft before uploading again.
  goto :fail
)

echo.
echo Uploaded as a draft. Now, on GitHub:
echo   1. Open %REPO_URL%/releases
echo   2. Click the pencil (Edit) on the draft "Lab Arcade %VERSION%".
echo   3. Paste this line into the notes:
type "Releases\SHA256-%VERSION%.txt"
echo   4. Tick "Set as the latest release" and click "Publish release".
if defined CI exit /b 0
clip < "Releases\SHA256-%VERSION%.txt"
echo.
echo The line is already on your clipboard.
echo.
pause
exit /b 0

:cancel
echo Cancelled. Nothing was uploaded.
pause
exit /b 1

:fail
echo.
if not defined CI pause
exit /b 1
