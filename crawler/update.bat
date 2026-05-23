@echo off
rem Crawler incremental update (Windows)
cd /d "%~dp0.."
echo === KnowCarp Incremental Update ===
echo Started: %date% %time%
python -m crawler.utils.launcher
echo Finished: %date% %time%
pause
