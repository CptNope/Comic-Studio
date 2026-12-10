@echo off
rem Sets up Comic Studio on this computer: Python packages, the ComfyUI add-on, the models.
rem It asks before every step. Details: docs\install.md
cd /d "%~dp0"
where py >nul 2>nul && (py -3 setup\install.py %*) || (python setup\install.py %*)
pause
