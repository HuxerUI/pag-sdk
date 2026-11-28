@echo off
call "%~1" >nul
if errorlevel 1 exit /b %errorlevel%
set
