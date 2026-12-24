@echo off
setlocal EnableExtensions
cd /d "%~dp0"

rem ============================================================
rem  regtools one-click generate (double-click)
rem  Default: all .xlsx/.xlsm/.json under excel\
rem  Or drag a folder onto this .bat
rem  Output: out\<excel_stem>\  (*_apb_rf.v *_ahb_rf.v *_regs.h *_rf.vh *_ral_pkg.sv *_regs.docx)
rem ============================================================

set "IN_DIR=%~dp0excel"
set "OUT_DIR=%~dp0out"

if not "%~1"=="" (
  if exist "%~1\" (
    set "IN_DIR=%~1"
  ) else (
    echo FAIL: not a folder: %~1
    echo Usage: double-click, or drag a folder onto this bat.
    pause
    exit /b 1
  )
)

if not exist "%IN_DIR%\" (
  mkdir "%IN_DIR%" 2>nul
  echo Put your register .xlsx files into:
  echo   %IN_DIR%
  echo Then double-click run_all.bat again.
  echo.
  echo Template:
  echo   python -m regtools init-template -o excel\my_regs.xlsx
  echo.
  pause
  exit /b 1
)

set "PYEXE="
py -3 -c "import sys" 1>nul 2>nul
if not errorlevel 1 set "PYEXE=py -3"
if not defined PYEXE (
  python -c "import sys" 1>nul 2>nul
  if not errorlevel 1 set "PYEXE=python"
)
if not defined PYEXE (
  echo FAIL: Python not found. Install Python 3.10+ and add to PATH.
  pause
  exit /b 1
)

set "PYTHONPATH=%~dp0src;%PYTHONPATH%"

echo === regtools one-click ===
echo Input : %IN_DIR%
echo Output: %OUT_DIR%\^<stem^>\  (one folder per Excel)
echo Emit  : rtl + c-header + v-header + ral + docx
echo.

%PYEXE% -m regtools generate "%IN_DIR%" --out "%OUT_DIR%" --emit rtl,c-header,v-header,ral,docx
set "EC=%ERRORLEVEL%"

echo.
if "%EC%"=="0" (
  echo OK. Open:
  echo   %OUT_DIR%
  explorer "%OUT_DIR%"
) else (
  echo FAIL. See log above.
  echo Tips: fix AccessType; bit overlap; close Excel/Word if output file is locked.
)
echo.
pause
exit /b %EC%
