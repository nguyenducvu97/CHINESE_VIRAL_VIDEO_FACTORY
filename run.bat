@echo off
title Chinese Viral Video Factory - MVP v1.0
chcp 65001 > nul
echo ======================================================================
echo   CHINESE VIRAL VIDEO FACTORY - Video Discovery ^& Download Tool
echo   Phien ban: MVP v1.0 (Local-First, Zero Cost)
echo ======================================================================
echo.
echo [+] Dang khoi dong may chu tai: http://localhost:3080 ...
echo [+] Thu muc luu video tai: D:\KINH KOANH\CHINESE_VIRAL_VIDEO_FACTORY\downloads
echo.
.venv\Scripts\python.exe scripts\run_app.py
pause

