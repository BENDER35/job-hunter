@echo off
rem Lanzador Windows para job hunter (delega en el .ps1 de esta carpeta)
setlocal
powershell -ExecutionPolicy Bypass -File "%~dp0job-hunter.ps1" %*
exit /b %ERRORLEVEL%
