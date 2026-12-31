@echo off
REM Chuyen model YOLO .pt -> .onnx de dung voi ban phan mem gon nhe.
REM Cach dung: keo tha file .pt vao file nay, hoac: chuyen-model-onnx.bat duong_dan\bia_so_16.pt
REM Can: Python co ultralytics (xem requirements-dev-pt.txt). Chi chay tren may PHAT TRIEN.
chcp 65001 >nul
setlocal
cd /d "%~dp0"
if "%~1"=="" (
    echo Cach dung: keo tha file .pt vao file nay, hoac
    echo   chuyen-model-onnx.bat duong_dan\bia_so_16.pt [kich_thuoc]
    pause
    exit /b 2
)
python tools\export_onnx.py %1 %2
if errorlevel 1 (
    echo.
    echo [LOI] Chuyen model that bai - xem thong bao o tren.
) else (
    echo.
    echo Xong. Dat file .onnx vao assets\models\ roi chay dong-goi.bat.
)
pause
