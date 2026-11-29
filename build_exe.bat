@echo off
rem Build the standalone windowed exe (dist\gemini-ip-checker.exe).
rem Needs PyInstaller in the Python on PATH:  pip install pyinstaller
rem Run from the repository root.
if not exist build mkdir build
python -m PyInstaller --noconfirm --clean --onefile --windowed ^
  --name gemini-ip-checker ^
  --icon packaging\icon.ico ^
  --version-file packaging\version_info.txt ^
  --distpath dist --workpath build\work --specpath build ^
  gemini_ip_gui.py
echo.
echo Done: dist\gemini-ip-checker.exe
