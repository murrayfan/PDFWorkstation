@echo off
chcp 65001 >nul
echo [Step 1/2] Building executable with PyInstaller...
python -m uv run pyinstaller --noconsole --onefile --clean --name "PDFMasterToolbox" main.py

if exist "dist\PDFMasterToolbox.exe" (
    echo [Step 2/2] Adding Authenticode Digital Signature...
    powershell -ExecutionPolicy Bypass -File .\sign_exe.ps1 -ExePath "dist\PDFMasterToolbox.exe"
    echo.
    echo ========================================================
    echo Build and Signing Completed Successfully!
    echo Output EXE: dist\PDFMasterToolbox.exe
    echo Public Key: dist\PublisherCert.cer
    echo ========================================================
) else (
    echo.
    echo Build Failed! Please check the error messages above.
)
pause
