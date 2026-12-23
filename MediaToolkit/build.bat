@echo off
REM Builds dist\MediaToolkit.exe (single file, windowed). Run from this folder.
setlocal
cd /d "%~dp0"

if not exist "vendor\ffmpeg\ffmpeg.exe" goto :noffmpeg
if not exist "vendor\ffmpeg\ffprobe.exe" goto :noffmpeg

if not exist ".venv\Scripts\python.exe" (
    py -3 -m venv .venv || goto :error
)
call ".venv\Scripts\activate.bat" || goto :error

python -m pip install --upgrade pip || goto :error
python -m pip install -r requirements-dev.txt || goto :error

echo.
echo === Running tests ===
python -m pytest -q || goto :error

echo.
echo === Generating icon ===
python make_icon.py || goto :error

echo.
echo === Building executable ===
pyinstaller --noconfirm --clean --onefile --windowed ^
  --name MediaToolkit ^
  --icon "assets\icon.ico" ^
  --version-file "version_info.txt" ^
  --paths "src" ^
  --add-binary "vendor\ffmpeg\ffmpeg.exe;." ^
  --add-binary "vendor\ffmpeg\ffprobe.exe;." ^
  --add-data "assets\icon.ico;assets" ^
  --exclude-module tkinter ^
  --collect-submodules yt_dlp ^
  --collect-all yt_dlp_ejs ^
  run.py || goto :error

echo.
echo Build finished: dist\MediaToolkit.exe
exit /b 0

:noffmpeg
echo ERROR: vendor\ffmpeg\ffmpeg.exe and vendor\ffmpeg\ffprobe.exe are required.
echo Download an FFmpeg build for Windows and copy both files into vendor\ffmpeg\ (see README.md).
exit /b 1

:error
echo.
echo Build failed (see messages above).
exit /b 1
