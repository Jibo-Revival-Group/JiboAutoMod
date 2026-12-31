@echo off
setlocal
pushd "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
  python -I -B demo_review.py --open %*
) else (
  py -3 -I -B demo_review.py --open %*
)
set "demo_exit=%errorlevel%"
popd
if not "%demo_exit%"=="0" pause
exit /b %demo_exit%
