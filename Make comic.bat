@echo off
rem Makes a comic issue with ComfyUI: paints the panels that have no art, then builds the book.
rem ComfyUI must be open. Drag an issue.yaml onto this file, or double-click it and pick an issue.
setlocal EnableDelayedExpansion
cd /d "%~dp0"
if not exist queue mkdir queue
set "ISSUE=%~1"
if not defined ISSUE (
  echo Comic issues:
  for /d %%D in (comics\*) do if exist "%%D\issue.yaml" echo    %%~nxD
  for /d %%D in (comics\*) do for /d %%E in ("%%D\*") do if exist "%%E\issue.yaml" echo    %%~nxD\%%~nxE
  echo.
  set /p "NAME=Which issue? "
  set "ISSUE=%~dp0comics\!NAME!\issue.yaml"
)
if not exist "!ISSUE!" (
  echo Can't find !ISSUE!
  pause
  exit /b 1
)
set "REL=!ISSUE:%~dp0=!"
if not "!REL::=!"=="!REL!" (
  echo The issue file must be inside %~dp0comics
  pause
  exit /b 1
)
for %%I in ("!ISSUE!\..") do set "JOB=comic-%%~nxI"
echo.
echo Press Enter to paint any missing panels and build the book.
echo Or type panel ids to paint a NEW take of just those, e.g.  p02_1 p05_3 cover
set "ONLY="
set /p "ONLY=> "
del /q "queue\!JOB!.done" "queue\!JOB!.failed" "queue\!JOB!.result.json" "queue\!JOB!.log" 2>nul
powershell -NoProfile -Command "$o = [ordered]@{cmd='pipeline'; config=($env:REL -replace '\\','/')}; if ($env:ONLY) { $o.only = @(-split $env:ONLY) }; $o | ConvertTo-Json -Compress | Set-Content -Encoding ascii ('queue\' + $env:JOB + '.job.json')"
echo.
echo Queued. ComfyUI is working on it; you can close this window, it keeps going.
echo Progress: queue\!JOB!.log    Finished book: !ISSUE:\issue.yaml=!\out
echo.
set "LAST="
set /a WAITED=0
:wait
if exist "queue\!JOB!.done" goto done
if exist "queue\!JOB!.failed" goto failed
if exist "queue\!JOB!.job.json" (
  set /a WAITED+=5
  if !WAITED!==60 echo Not started yet. Is ComfyUI open?
)
if exist "queue\!JOB!.log" (
  for /f "usebackq delims=" %%L in (`powershell -NoProfile -Command "Get-Content 'queue\!JOB!.log' -Tail 1"`) do set "LINE=%%L"
  if not "!LINE!"=="!LAST!" echo !LINE!
  set "LAST=!LINE!"
)
timeout /t 5 /nobreak >nul
goto wait
:done
echo.
echo Done.
type "!ISSUE:\issue.yaml=!\out\report.txt"
start "" "!ISSUE:\issue.yaml=!\out"
pause
exit /b 0
:failed
echo.
echo Something went wrong. The log says:
powershell -NoProfile -Command "Get-Content 'queue\!JOB!.log' -Tail 25"
pause
exit /b 1
