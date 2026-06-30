@echo off
setlocal enabledelayedexpansion

:: Activate the virtual environment
call "%~dp0venv\Scripts\activate"

echo ================================
echo        Script Launcher
echo ================================
echo.

:: Scan tools folder for .py files and build menu
set COUNT=0
for %%f in ("%~dp0tools\*.py") do (
    set /a COUNT+=1
    set "SCRIPT_!COUNT!=%%f"
    set "NAME_!COUNT!=%%~nf"
    echo   [!COUNT!] %%~nf
)

if %COUNT%==0 (
    echo No Python scripts found in tools folder.
    pause
    exit /b 1
)

echo.
set /p CHOICE=Enter number and press Enter: 

:: Validate choice
if "%CHOICE%"=="" goto invalid
if %CHOICE% LSS 0 goto invalid
if %CHOICE% gtr %COUNT% goto invalid

:: Run the selected script
echo.
echo Running !NAME_%CHOICE%!...
echo.
python "!SCRIPT_%CHOICE%!"
goto end

:invalid
echo Invalid selection.

:end
echo.
pause