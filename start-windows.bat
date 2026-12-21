@echo off
rem Sets Deskhand up on the first start, then opens it. Needs no administrator rights.
setlocal
cd /d "%~dp0"
if exist venv\ready goto run
set PY=
py -3 -c "import sys; sys.exit(sys.version_info < (3,10))" >nul 2>&1 && set PY=py -3
if not defined PY python -c "import sys; sys.exit(sys.version_info < (3,10))" >nul 2>&1 && set PY=python
if not defined PY (
  echo Deskhand needs Python 3.10 or newer. Get it from https://www.python.org/downloads/
  echo Tick "Add python.exe to PATH" while installing, then start this file again.
  pause
  exit /b 1
)
echo Setting up Deskhand. This happens only once and takes a few minutes.
%PY% -m venv venv || goto failed
venv\Scripts\python -m pip install --quiet --disable-pip-version-check PySide6-Essentials paramiko pillow requests || goto failed
echo ok> venv\ready
powershell -NoProfile -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop')+'\Deskhand.lnk'); $s.TargetPath=(Resolve-Path 'venv\Scripts\pythonw.exe').Path; $s.Arguments='-m deskhand'; $s.WorkingDirectory=(Get-Location).Path; $s.Save()"
:run
start "" venv\Scripts\pythonw.exe -m deskhand
exit /b 0
:failed
echo.
echo The setup did not finish. The message above says why.
pause
exit /b 1
