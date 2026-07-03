content = r"""@echo off
echo.
echo =====================================================
echo  AnimePahe Downloader - Build Script
echo =====================================================
echo.

python --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python not found. Install Python 3.10+ and add it to PATH.
    pause
    exit /b 1
)

echo [1/5] Installing requirements...
python -m pip install -r requirements.txt --quiet
if errorlevel 1 (
    echo [ERROR] Failed to install requirements.
    pause
    exit /b 1
)

echo [2/5] Installing PyInstaller & UPX...
python -m pip install pyinstaller --quiet
if errorlevel 1 (
    echo [ERROR] Failed to install PyInstaller.
    pause
    exit /b 1
)

echo [3/5] Cleaning old build files...
taskkill /F /IM AnimePaheDownloader.exe >nul 2>&1
taskkill /F /IM flaresolverr.exe >nul 2>&1
taskkill /F /IM chrome.exe >nul 2>&1
taskkill /F /IM chromedriver.exe >nul 2>&1
timeout /t 3 >nul

if exist dist (
    echo Taking ownership of dist folder...
    takeown /F dist /R /D Y >nul 2>&1
    icacls dist /grant "%USERNAME%":F /T /Q >nul 2>&1
    rd /s /q dist >nul 2>&1
    timeout /t 1 >nul
    rd /s /q dist >nul 2>&1
)
if exist build (
    takeown /F build /R /D Y >nul 2>&1
    icacls build /grant "%USERNAME%":F /T /Q >nul 2>&1
    rd /s /q build >nul 2>&1
)
if exist AnimePaheDownloader.spec del /q AnimePaheDownloader.spec >nul 2>&1

if exist dist (
    echo [ERROR] Still cannot delete dist. Try restarting your PC then run build.bat again.
    pause
    exit /b 1
)

echo [4/5] Building executable...
python -m PyInstaller --noconfirm --clean ^
  --name "AnimePaheDownloader" ^
  --windowed ^
  --icon "appico.ico" ^
  --add-data "appico.ico;." ^
  --add-data "logo.ico;." ^
  --add-data "ui;ui" ^
  --add-data "pages;pages" ^
  --add-data "fs;fs" ^
  --hidden-import tkinter ^
  --hidden-import tkinter.ttk ^
  --hidden-import tkinter.messagebox ^
  --hidden-import tkinter.filedialog ^
  --hidden-import PIL ^
  --hidden-import PIL.Image ^
  --hidden-import PIL.ImageTk ^
  --hidden-import PIL.ImageDraw ^
  --hidden-import PIL.ImageFont ^
  --hidden-import requests ^
  --hidden-import requests.adapters ^
  --hidden-import cloudscraper ^
  --hidden-import urllib3 ^
  --hidden-import urllib3.util ^
  --hidden-import certifi ^
  --hidden-import charset_normalizer ^
  --hidden-import cryptography ^
  --hidden-import selenium ^
  --hidden-import selenium.webdriver ^
  --hidden-import plyer ^
  --hidden-import plyer.platforms.win.notification ^
  --hidden-import animepahe ^
  --hidden-import kwik ^
  --hidden-import downloader ^
  --hidden-import session ^
  --hidden-import flaresolverr ^
  --hidden-import fs_launcher ^
  --hidden-import notifications ^
  --hidden-import queue_manager ^
  --hidden-import browser ^
  --hidden-import license ^
  --hidden-import pages.browse ^
  --hidden-import pages.downloads ^
  --hidden-import pages.log ^
  --hidden-import pages.settings ^
  --hidden-import pages.queue ^
  --hidden-import ui.theme ^
  --hidden-import ui.widgets ^
  --hidden-import ui.logo ^
  --collect-all cloudscraper ^
  --collect-all certifi ^
  --collect-all charset_normalizer ^
  --collect-all cryptography ^
  --exclude-module matplotlib ^
  --exclude-module numpy ^
  --exclude-module scipy ^
  --exclude-module pytest ^
  --upx-dir . ^
  app.py

if errorlevel 1 (
    echo [ERROR] Build failed. See output above.
    pause
    exit /b 1
)

echo [5/5] Copying fs folder into dist...
if exist "fs" (
    xcopy /e /i /q /y "fs" "dist\AnimePaheDownloader\fs\" >nul
    echo   fs\ folder copied.
)

echo.
echo =====================================================
echo  Build complete!
echo  Output: dist\AnimePaheDownloader\AnimePaheDownloader.exe
echo  Shortcut: Create from Settings page
echo.
echo  The entire dist\AnimePaheDownloader\ folder is
echo  your standalone app - no Python needed.
echo =====================================================
echo.
pause
"""

with open('build.bat', 'w', encoding='utf-8') as f:
    f.write(content)
print('build.bat restored')
