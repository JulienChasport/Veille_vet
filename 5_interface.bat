@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem Interface graphique : lancer un rapport, l'afficher, le corriger.
where pythonw >nul 2>nul
if errorlevel 1 ( python interface.py ) else ( start "" pythonw interface.py )
