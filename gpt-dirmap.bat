@echo off
setlocal enabledelayedexpansion

REM Usage: gpt-dirmap.bat [ROOT]
set "ROOT=%~1"
if "%ROOT%"=="" set "ROOT=."

REM Count files/dirs (rough counts)
set /a DIRS=0
for /d /r "%ROOT%" %%D in (.) do set /a DIRS+=1
set /a FILES=0
for /r "%ROOT%" %%F in (*) do set /a FILES+=1

echo BEGIN PROJECT FILE MAP ^| dirs=!DIRS! files=!FILES!
echo ```text
tree "%ROOT%" /F /A
echo ```
echo Paths (dirs then files):
echo ```text
for /d /r "%ROOT%" %%D in (.) do echo %%~fD\
for /r "%ROOT%" %%F in (*) do echo %%~fF
echo ```
echo END PROJECT FILE MAP

endlocal
