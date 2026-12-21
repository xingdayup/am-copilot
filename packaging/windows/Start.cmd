@echo off
setlocal
pushd "%~dp0" || exit /b 1
if not exist runtime\python.exe (echo Extract all files to a local folder first. & pause & exit /b 1)
runtime\python.exe -I -B -X utf8 launch.py  %*
set status=%errorlevel%
popd
if not "%status%"=="0" pause
exit /b %status%
