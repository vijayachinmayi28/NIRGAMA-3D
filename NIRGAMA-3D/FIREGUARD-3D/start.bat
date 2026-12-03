@echo off
rem ============================================================================
rem  NIRGAMA 3D launcher (Windows)
rem  Usage:  start.bat [run | validate | test | check | build | setup]
rem    run       install what is missing, build the frontend, start the app, open the browser (default)
rem    validate  validate the building JSON files
rem    test      run the Python tests (and the frontend tests if frontend dependencies are installed)
rem    check     validate + test
rem    build     install dependencies and build the frontend only
rem    setup     create the virtual environment and install Python dependencies only
rem  NOTE: written to Windows batch rules but not yet executed on Windows by the author.
rem ============================================================================
setlocal EnableExtensions
cd /d "%~dp0"
title NIRGAMA 3D

set "CMD=%~1"
if "%CMD%"=="" set "CMD=run"
if /i not "%CMD%"=="run" if /i not "%CMD%"=="validate" if /i not "%CMD%"=="test" if /i not "%CMD%"=="check" if /i not "%CMD%"=="build" if /i not "%CMD%"=="setup" goto usage

call :find_python
if errorlevel 1 goto fail
call :ensure_venv
if errorlevel 1 goto fail

if /i "%CMD%"=="setup" goto done
if /i "%CMD%"=="validate" goto do_validate
if /i "%CMD%"=="test" goto do_test
if /i "%CMD%"=="check" goto do_check
if /i "%CMD%"=="build" goto do_build
goto do_run

:do_validate
"%VPY%" -m engine.building
if errorlevel 1 goto fail
goto done

:do_test
call :run_tests
if errorlevel 1 goto fail
goto done

:do_check
"%VPY%" -m engine.building
if errorlevel 1 goto fail
call :run_tests
if errorlevel 1 goto fail
goto done

:do_build
call :ensure_frontend
if errorlevel 1 goto fail
goto done

:do_run
call :ensure_frontend
if errorlevel 1 goto fail
echo.
echo Starting NIRGAMA 3D at http://127.0.0.1:8000/  - your browser will open when it is ready.
echo Press Ctrl+C in this window to stop the server.
echo.
"%VPY%" -m server
echo.
echo NIRGAMA 3D has stopped. If this was unexpected, read the messages above and see README.md - Troubleshooting.
pause
exit /b 0

:done
echo.
echo Done.
exit /b 0

:usage
echo Usage: start.bat [run ^| validate ^| test ^| check ^| build ^| setup]
exit /b 2

:fail
echo.
echo [FAILED] The step above did not succeed. See README.md - Troubleshooting.
pause
exit /b 1

rem ---------------------------------------------------------------- helpers
:find_python
set "PY="
py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
if not errorlevel 1 set "PY=py -3"
if defined PY exit /b 0
python -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
if not errorlevel 1 set "PY=python"
if defined PY exit /b 0
echo [ERROR] Python 3.10 or newer was not found.
echo Install it from https://www.python.org/downloads/ and tick "Add python.exe to PATH", then run this again.
exit /b 1

:ensure_venv
if not exist ".venv\Scripts\python.exe" (
  echo Creating Python virtual environment in .venv ...
  %PY% -m venv .venv
  if errorlevel 1 (
    echo [ERROR] Could not create the virtual environment.
    exit /b 1
  )
)
set "VPY=.venv\Scripts\python.exe"
fc /b requirements.txt ".venv\requirements.installed" >nul 2>nul
if errorlevel 1 (
  echo Installing Python dependencies - this needs an internet connection the first time ...
  "%VPY%" -m pip install --disable-pip-version-check -r requirements.txt
  if errorlevel 1 (
    echo [ERROR] pip could not install the dependencies. Check your internet connection or proxy.
    exit /b 1
  )
  copy /y requirements.txt ".venv\requirements.installed" >nul
)
exit /b 0

:ensure_frontend
where node >nul 2>nul
if errorlevel 1 goto no_node
where npm >nul 2>nul
if errorlevel 1 goto no_node
if not exist "frontend\node_modules\three\package.json" (
  echo Installing frontend dependencies - first run only, needs internet ...
  call npm --prefix frontend install --no-audit --no-fund
  if errorlevel 1 (
    echo [ERROR] npm install failed.
    exit /b 1
  )
)
echo Building the frontend ...
call npm --prefix frontend run build
if errorlevel 1 (
  echo [ERROR] Frontend build failed.
  exit /b 1
)
exit /b 0

:no_node
if exist "frontend\dist\index.html" (
  echo [WARNING] Node.js was not found; using the previously built frontend in frontend\dist.
  exit /b 0
)
echo [ERROR] Node.js 18 or newer is required to build the frontend. Install it from https://nodejs.org/ and run this again.
exit /b 1

:run_tests
"%VPY%" -m unittest discover -s tests -t .
if errorlevel 1 exit /b 1
if exist "frontend\node_modules\esbuild\package.json" (
  echo Running frontend tests ...
  call npm --prefix frontend test
  if errorlevel 1 exit /b 1
) else (
  echo Frontend tests skipped: run start.bat build first to install frontend dependencies.
)
exit /b 0
