@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem Interface graphique : lancer un rapport, l'afficher, le corriger, reentrainer le modele.
rem Au premier lancement, installe scikit-learn s'il manque (rien a faire les fois suivantes).

where python >nul 2>nul
if errorlevel 1 (
  echo Python n'est pas installe. Installez-le depuis https://www.python.org/downloads/
  echo en cochant "Add python.exe to PATH", puis relancez ce fichier.
  pause
  exit /b 1
)

python -c "import sklearn, joblib" >nul 2>nul
if errorlevel 1 (
  echo === Premier lancement : installation de scikit-learn (une seule fois^) ===
  python -m pip install scikit-learn joblib
  if errorlevel 1 (
    echo.
    echo Echec de l'installation : verifiez la connexion internet, puis relancez ce fichier.
    pause
    exit /b 1
  )
)

where pythonw >nul 2>nul
if errorlevel 1 ( python interface.py ) else ( start "" pythonw interface.py )
