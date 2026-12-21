@echo off
setlocal
pushd "%~dp0" || exit /b 1
if not exist ".venv\Scripts\python.exe" (
    echo SmartClass needs its .venv environment. Run these commands in the project folder:
    echo   py -m venv .venv
    echo   .venv\Scripts\python.exe -m pip install -r requirements.txt
    popd
    pause
    exit /b 1
)
".venv\Scripts\python.exe" -m streamlit run app.py --server.address=127.0.0.1 --browser.serverAddress=127.0.0.1 %*
set "status=%errorlevel%"
popd
if not "%status%"=="0" pause
exit /b %status%
