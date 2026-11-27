@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem Envoie les fichiers de corrections (enregistres depuis le rapport HTML dans corrections\) sur le depot.
where git >nul 2>nul
if errorlevel 1 (
  echo Git n'est pas installe : envoyez simplement vos fichiers corrections_*.csv a Julien.
  pause
  exit /b 0
)
git remote get-url origin >nul 2>nul
if errorlevel 1 (
  echo Pas de depot distant configure : envoyez vos fichiers corrections_*.csv a Julien.
  pause
  exit /b 0
)
git add corrections
git commit -m "Corrections de matieres"
git pull --rebase
git push
echo.
echo Corrections envoyees.
pause
