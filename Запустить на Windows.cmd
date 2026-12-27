@echo off
setlocal DisableDelayedExpansion
pushd "%~dp0" || exit /b 1
for %%F in (gui.py main.py photo_fonts.py recognition.py handwriting.onnx) do if not exist "%%F" (
    echo Missing file: %%F
    echo Extract the entire ZIP first, then run this launcher from the extracted folder.
    goto failed
)
set "MPLBACKEND=Agg"
set "PYTHONUTF8=1"
set "VENV_PY=.venv\Scripts\python.exe"
set "UV_PYTHON_INSTALL_DIR=%LOCALAPPDATA%\InkDraft\python"
set "UV_NO_PROGRESS=1"
if not exist ".venv" goto setup
if not exist "%VENV_PY%" goto repair
"%VENV_PY%" -I -c "import pip, sys, struct; assert sys.version_info[:2] == (3, 12) and struct.calcsize('P') == 8" >nul 2>&1
if not errorlevel 1 goto packages

:repair
echo The previous Python environment is unavailable. Rebuilding...
set "BACKUP=.venv-backup-%RANDOM%-%RANDOM%"
ren ".venv" "%BACKUP%" || goto failed
echo Previous environment saved as %BACKUP%

:setup
where py >nul 2>&1
if errorlevel 1 goto managed
py -3.12 -c "import struct; assert struct.calcsize('P') == 8" >nul 2>&1
if errorlevel 1 goto managed
py -3.12 -m venv .venv || goto failed
goto packages

:managed
echo Setting up Python 3.12 for Windows x64...
if not exist ".runtime" mkdir ".runtime" || goto failed
if exist ".runtime\uv.exe" goto python
curl.exe -fL --retry 3 "https://github.com/astral-sh/uv/releases/download/0.8.22/uv-x86_64-pc-windows-msvc.zip" -o ".runtime\uv.zip" || goto failed
powershell.exe -NoProfile -NonInteractive -Command "Expand-Archive -LiteralPath '.runtime\uv.zip' -DestinationPath '.runtime' -Force" || goto failed
:python
".runtime\uv.exe" venv --python 3.12 --managed-python --seed .venv || goto failed
"%VENV_PY%" -I -c "import pip" || goto failed

:packages
set "REQ=%CD%\requirements.txt"
set "STAMP=%CD%\.venv\windows-requirements.txt"
if not exist "%REQ%" goto embedded
if not exist "%STAMP%" goto install
fc /b "%REQ%" "%STAMP%" >nul 2>&1 || goto install
goto launch

:install
echo Installing application packages...
"%VENV_PY%" -m pip install --disable-pip-version-check -r "%REQ%" || goto failed
copy /y "%REQ%" "%STAMP%" >nul || goto failed
goto launch

:embedded
set "FALLBACK=%CD%\.venv\installed-launcher.cmd"
if not exist "%FALLBACK%" goto install_embedded
fc /b "%~f0" "%FALLBACK%" >nul 2>&1 || goto install_embedded
goto launch

:install_embedded
echo Using the built-in package list...
"%VENV_PY%" -m pip install --disable-pip-version-check "Pillow>=10" "numpy>=1.26,<3" "opencv-python>=4.9" "matplotlib>=3.8" "fonttools>=4" "PySide6-Essentials>=6.8,<7" "rapidocr-onnxruntime==1.4.4" "onnxruntime>=1.18,<2" || goto failed
copy /y "%~f0" "%FALLBACK%" >nul || goto failed

:launch
"%VENV_PY%" "%CD%\gui.py" || goto failed
popd
exit /b 0
:failed
echo Startup failed. See the message above.
pause
popd
exit /b 1
