@echo off
chcp 65001 >nul
setlocal
rem Always run from the repo root (this script lives in scripts\)
cd /d "%~dp0.."

rem Prefer uv; fall back to the project virtualenv
where uv >nul 2>nul
if %errorlevel%==0 (
    set "PY=uv run python"
) else (
    python -m uv --version >nul 2>nul
    if not errorlevel 1 (
        set "PY=python -m uv run python"
    ) else (
        set "PY=.venv\Scripts\python.exe"
    )
)
echo Using: %PY%

echo [Step 1/3] Running tests...
%PY% -m pytest
if errorlevel 1 (
    echo.
    echo Tests failed - build aborted.
    goto :end
)

echo [Step 2/3] Building executable with PyInstaller...
rem Conda-based Python keeps DLLs (libexpat, ffi, lzma...) in <base>\Library\bin, which is only on PATH
rem when conda is activated. Without it PyInstaller silently skips them and the EXE fails at startup.
for /f "delims=" %%i in ('%PY% -c "import sys,os;print(os.path.join(sys.base_prefix,'Library','bin'))"') do set "PATH=%%i;%PATH%"
%PY% -m PyInstaller --clean --noconfirm packaging\PDFWorkstation.spec

if exist "dist\PDFWorkstation.exe" (
    echo [Step 3/3] Adding Authenticode Digital Signature...
    powershell -ExecutionPolicy Bypass -File scripts\sign_exe.ps1 -ExePath "dist\PDFWorkstation.exe"
    echo.
    echo ========================================================
    echo Build and Signing Completed Successfully!
    echo Output EXE: dist\PDFWorkstation.exe
    echo Public Key: dist\PublisherCert.cer
    echo ========================================================
) else (
    echo.
    echo Build Failed! Please check the error messages above.
)

:end
endlocal
pause
