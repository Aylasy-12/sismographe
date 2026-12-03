@echo off
rem Lanceur du sismographe : double-clic, ou "lancer 1" (2, 3...) dans un terminal.
cd /d "%~dp0"
set PY=%USERPROFILE%\anaconda3\python.exe
set ZS=%USERPROFILE%\anaconda3\Scripts\zensical.exe
set NICE=--lat 43.70 --lon 7.27

set CHOIX=%1
if not "%CHOIX%"=="" goto choix

:menu
echo.
echo  ===== SISMOGRAPHE =====
echo   1  Tout demarrer (passerelle + detecteur)
echo   2  Passerelle seule (courbe + CSV)
echo   3  Detecteur seul
echo   4  Alerte graphique (en direct)
echo   5  Demo de l'alerte (enregistrement du 26/11)
echo   6  Site de presentation
echo   7  Demo en direct (passerelle + alerte graphique)
echo   8  Comparer le dernier enregistrement aux seismes du monde
echo.
set /p CHOIX= Ton choix :

:choix
if "%CHOIX%"=="1" goto tout
if "%CHOIX%"=="2" goto passerelle
if "%CHOIX%"=="3" goto detecteur
if "%CHOIX%"=="4" goto alerte
if "%CHOIX%"=="5" goto demo
if "%CHOIX%"=="6" goto site
if "%CHOIX%"=="7" goto direct
if "%CHOIX%"=="8" goto correlation
echo Choix inconnu.
set CHOIX=
goto menu

:tout
start "Passerelle" cmd /k "%PY%" sismo_serial_mqtt_plot_csv_19_11_26.py
start "Detecteur" cmd /k "%PY%" sismo_detecteur.py %NICE%
goto fin

:passerelle
"%PY%" sismo_serial_mqtt_plot_csv_19_11_26.py
goto fin

:detecteur
"%PY%" sismo_detecteur.py %NICE%
goto fin

:alerte
"%PY%" sismo_alerte_graphique.py %NICE%
goto fin

:demo
"%PY%" sismo_alerte_graphique.py --file donnees_2026-11-26_10h09m47.csv --debut 10:13:30 %NICE%
goto fin

:direct
start "Passerelle" cmd /k "%PY%" sismo_serial_mqtt_plot_csv_19_11_26.py --no-plot
"%PY%" sismo_alerte_graphique.py %NICE%
goto fin

:correlation
"%PY%" -X utf8 sismo_correlation.py %NICE%
pause
goto fin

:site
start "" cmd /c "timeout /t 4 >nul & start http://localhost:8000"
"%ZS%" serve
goto fin

:fin
