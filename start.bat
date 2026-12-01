@echo off
chcp 65001 >nul
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [SmartInventoryAI] 正在建立 Python 3.12 虛擬環境與安裝套件...
    py -3.12 -m venv .venv
    .venv\Scripts\pip.exe install -r requirements.txt
)

REM 若本機已安裝 Ollama 且尚未啟動，於背景自動喚起
where ollama >nul 2>nul
if %errorlevel%==0 (
    powershell -NoProfile -Command "try { Invoke-RestMethod -Uri 'http://127.0.0.1:11434/api/tags' -TimeoutSec 1 | Out-Null; exit 0 } catch { exit 1 }"
    if errorlevel 1 (
        echo [SmartInventoryAI] 正在背景啟動本機 AI 模型服務 (Ollama)...
        start /b "" ollama serve >nul 2>&1
        timeout /t 2 /nobreak >nul
    )
) else if exist "%LOCALAPPDATA%\Programs\Ollama\ollama.exe" (
    powershell -NoProfile -Command "try { Invoke-RestMethod -Uri 'http://127.0.0.1:11434/api/tags' -TimeoutSec 1 | Out-Null; exit 0 } catch { exit 1 }"
    if errorlevel 1 (
        echo [SmartInventoryAI] 正在背景啟動本機 AI 模型服務 (Ollama)...
        start /b "" "%LOCALAPPDATA%\Programs\Ollama\ollama.exe" serve >nul 2>&1
        timeout /t 2 /nobreak >nul
    )
)

echo.
echo [SmartInventoryAI] 本機網址：http://127.0.0.1:8000
for /f "delims=" %%i in ('powershell -NoProfile -Command "(Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.InterfaceAlias -notmatch 'Loopback|vEthernet' -and $_.IPAddress -notlike '169.254.*' } | Select-Object -First 1 -ExpandProperty IPAddress)"') do (
    echo [SmartInventoryAI] 同 Wi-Fi 手機連線網址：http://%%i:8000
)
echo.

start "" http://127.0.0.1:8000
.venv\Scripts\python.exe -m uvicorn backend.main:app --host 0.0.0.0 --port 8000
