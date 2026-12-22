@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo === JARVIS орнату ===
where py >nul 2>nul && (set PY=py -3) || (set PY=python)
%PY% --version >nul 2>nul || (echo Python табылмады. https://www.python.org/downloads/ сайтынан Python 3.12 орнатыңыз, "Add python.exe to PATH" белгісін қойыңыз. & pause & exit /b 1)
if not exist .venv (%PY% -m venv .venv || (echo venv жасалмады & pause & exit /b 1))
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt || (echo Кітапханалар орнатылмады. Интернетті тексеріңіз. & pause & exit /b 1)
if not exist config.json copy config.example.json config.json >nul
echo.
echo Орнатылды. Енді setup_key.bat арқылы API кілтін енгізіңіз, сосын start.bat басыңыз.
pause
