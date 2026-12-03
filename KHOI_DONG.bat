@echo off
title CHINESE VIRAL VIDEO FACTORY - Video Discovery & Dubbing
chcp 65001 > nul
cd /d "%~dp0"

echo ======================================================================
echo    CHINESE VIRAL VIDEO FACTORY - Video Discovery ^& Dubbing Tool
echo    Phien ban: MVP v1.0 (Local-First, Zero Cost)
echo ======================================================================
echo.

:: Kiem tra moi truong ao Python
if not exist ".venv\Scripts\python.exe" (
    echo [LOI] Khong tim thay moi truong ao tai .venv\Scripts\python.exe!
    echo Vui long kiem tra lai thu muc hoac chay cai dat ban dau.
    echo.
    pause
    exit /b 1
)

:: Bo sung ffmpeg vao PATH neu chua co
set "PATH=D:\KINH KOANH\china_video\ffmpeg-9.0.2-essentials_build\bin;%PATH%"

echo [+] Thu muc lam viec: %~dp0
echo [+] Thu muc Downloads: %~dp0downloads
echo [+] Dang khoi dong may chu tai: http://localhost:3080 ...
echo [+] Trinh duyet web se tu dong duoc mo sau 1 giay...
echo.
echo ======================================================================
echo   CHU Y: Khong tat cua so nay trong khi dang su dung phan mem!
echo   (Nhan to hop phim Ctrl + C de dung may chu khi khong su dung nua)
echo ======================================================================
echo.

:: Khoi dong server va tu dong bat trinh duyet
.venv\Scripts\python.exe scripts\run_app.py

if errorlevel 1 (
    echo.
    echo [THONG BAO] May chu da dung lai hoac gap su co.
    pause
)

