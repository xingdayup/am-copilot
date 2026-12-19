@echo off
setlocal
pushd "%~dp0" || exit /b 1
if not exist ".env" (
    copy /-Y ".env.example" ".env" >nul || (echo Cannot create .env. & pause & exit /b 1)
)
"%SystemRoot%\System32\notepad.exe" "%CD%\.env"
popd
