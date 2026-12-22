@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
set "PYTHONIOENCODING=utf-8"
echo === JARVIS орнату (нұсқа 0.6.2) ===
echo Қалта: %CD%
echo %CD% | find /i "OneDrive" >nul && echo ЕСКЕРТУ: қалта OneDrive ішінде. Жылдам жұмыс үшін оны C:\JARVIS қалтасына көшірген дұрыс, бірақ осылай да жұмыс істейді.
echo.
call :findpy
if not defined PYEXE (
  echo Python табылмады. Қазір автоматты орнатамын, 2-5 минут күтіңіз...
  winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
  call :findpy
)
if not defined PYEXE (
  echo.
  echo Python-ды автоматты орнату мүмкін болмады.
  echo https://www.python.org/downloads/ сайтынан Python 3.12 жүктеп орнатыңыз,
  echo орнатқанда төмендегі "Add python.exe to PATH" белгісін қойыңыз. Сосын install.bat қайта басыңыз.
  start "" https://www.python.org/downloads/
  pause
  exit /b 1
)
echo Python: %PYEXE%
if not exist .venv\Scripts\python.exe (
  "%PYEXE%" -m venv .venv
  if errorlevel 1 ( echo venv жасалмады. & pause & exit /b 1 )
)
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 ( echo Кітапханалар орнатылмады. Интернетті тексеріп, install.bat қайта басыңыз. & pause & exit /b 1 )
where nvidia-smi >nul 2>nul && (
  echo.
  echo NVIDIA видеокартасы табылды. Дауысты жылдам тану үшін кітапханалар орнатылады ^(~1.2 ГБ^)...
  ".venv\Scripts\python.exe" -m pip install nvidia-cublas-cu12 "nvidia-cudnn-cu12==9.*" || echo Видеокарта кітапханалары орнатылмады - Джарвис процессормен жұмыс істейді.
)
if not exist config.json copy config.example.json config.json >nul
echo.
echo ============================================================
echo  Орнатылды!
echo  1) setup_key.bat - API кілтін енгізу (бір рет)
echo  2) test_mic.bat  - микрофонды тексеру
echo  3) start.bat     - Джарвисті қосу
echo ============================================================
pause
exit /b 0

:findpy
set "PYEXE="
for /f "delims=" %%i in ('py -3.12 -c "import sys;print(sys.executable)" 2^>nul') do set "PYEXE=%%i"
if not defined PYEXE for /f "delims=" %%i in ('py -3 -c "import sys;assert sys.version_info>=(3,10);print(sys.executable)" 2^>nul') do set "PYEXE=%%i"
if not defined PYEXE for /f "delims=" %%i in ('python -c "import sys;assert sys.version_info>=(3,10);print(sys.executable)" 2^>nul') do set "PYEXE=%%i"
if not defined PYEXE if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set "PYEXE=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
exit /b 0
