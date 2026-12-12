@echo off
cd /d %~dp0
python setup_keys.py
start "MEDECIN :5001"   cmd /k python node.py medecin
start "PATIENT1 :5002"  cmd /k python node.py patient1
start "PATIENT2 :5003"  cmd /k python node.py patient2
start "ADMIN :5004"     cmd /k python node.py admin
start "DIRECTEUR :5005" cmd /k python node.py directeur
timeout /t 3 >nul
start http://127.0.0.1:5001
