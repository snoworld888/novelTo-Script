@echo off
rem 双击启动漫剧全链路（DramaClaw + novelTo-Script + 引擎/就绪校验）
rem 传参示例：start-manju.bat -ToImage
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start-manju.ps1" %*
echo.
pause
