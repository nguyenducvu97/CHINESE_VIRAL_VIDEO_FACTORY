@echo off
title SUA LOI DOCKER DESKTOP - BAT AO HOA & HYPERVISOR
chcp 65001 > nul
cd /d "%~dp0"

echo ======================================================================
echo    SUA LOI DOCKER DESKTOP: "Virtualization support not detected"
echo ======================================================================
echo.

:: Kiem tra quyen Administrator
net session >nul 2>&1
if %errorlevel% neq 0 (
    echo [!] Dang yeu cau quyen Administrator (vui long chon "Yes" tren hop thoai UAC)...
    powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process cmd -ArgumentList '/c \"\"%~f0\"\"' -Verb RunAs"
    exit /b
)

echo [+] 1/5. Dang kich hoat Virtual Machine Platform (Nen tang May ao Windows)...
dism.exe /online /enable-feature /featurename:VirtualMachinePlatform /all /norestart

echo.
echo [+] 2/5. Dang kich hoat Windows Subsystem for Linux (WSL)...
dism.exe /online /enable-feature /featurename:Microsoft-Windows-Subsystem-Linux /all /norestart

echo.
echo [+] 3/5. Dang kich hoat Windows Hypervisor (bcdedit hypervisorlaunchtype auto)...
bcdedit /set hypervisorlaunchtype auto

echo.
echo [+] 4/5. Dang cap nhat nhan WSL phien ban moi nhat...
wsl.exe --update

echo.
echo [+] 5/5. Thiet lap WSL 2 lam che do mac dinh...
wsl.exe --set-default-version 2

echo.
echo ======================================================================
echo    [THANH CONG] DA CAU HINH HOAN TAT CAC TINH NANG HE THONG!
echo ======================================================================
echo.
echo  CHU Y QUAN TRONG:
echo  De Windows nap Hypervisor vao kernel, ban BAT BUOC phai Khoi dong lai may (Restart).
echo  Sau khi Restart xong, hay mo lai Docker Desktop, Docker se hoat dong binh thuong!
echo.
set /p REBOOT_CHOICE="Ban co muon khoi dong lai may tinh ngay bay gio khong? (Y/N): "
if /i "%REBOOT_CHOICE%"=="Y" (
    echo.
    echo [+] May tinh se khoi dong lai sau 5 giay...
    shutdown /r /t 5
) else (
    echo.
    echo [*] Ban hay luu lai cac cong viec dang lam va Restart may sau nhe.
    echo     Nhan phim bat ky de thoat.
    pause > nul
)
