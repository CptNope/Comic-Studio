@echo off
rem Opens the comic studio in your browser (this PC only): pick takes, reframe panel art, move and
rem re-word balloons, then rebuild. Edits are saved to each issue's edits.json, so rebuilds keep them.
rem Rebuilds and new takes go to the ComfyUI queue, so ComfyUI must be open for those. Close the window to stop.
cd /d "%~dp0comics\studio"
title Comic studio
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0comics\studio\serve.ps1"
if errorlevel 1 pause
