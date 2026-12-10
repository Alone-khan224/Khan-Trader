@echo off
title KHAN TRADE - keep this window open
cd /d "%~dp0"

rem Install the needed parts only if they are missing (needs internet the first time only)
python -c "import flask, openpyxl, reportlab" 2>nul || python -m pip install -r requirements.txt

rem Let phones and other computers on the same Wi-Fi open the software
set KT_HOST=0.0.0.0

rem Open the website in your browser after 4 seconds
start "" cmd /c "ping -n 5 127.0.0.1 >nul & start http://127.0.0.1:5000"

echo.
echo KHAN TRADE is starting. Do NOT close this window while you work.
echo.
python app.py
pause