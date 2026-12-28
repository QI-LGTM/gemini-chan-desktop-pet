@echo off
cd /d "%~dp0"
if exist "D:\Dev\Runtimes\Anaconda\pythonw.exe" (
    start "" "D:\Dev\Runtimes\Anaconda\pythonw.exe" "%~dp0pet.py"
) else (
    where pythonw >nul 2>nul
    if %errorlevel%==0 (
        start "" pythonw "%~dp0pet.py"
    ) else (
        start "" python "%~dp0pet.py"
    )
)
