@echo off
cd /d C:\PythonProjects\my_app

rem --- проверка кода на ошибки: сломанный файл не соберётся ---
python -m py_compile main.py updater.py weather.py
if errorlevel 1 (
  echo ОШИБКА: синтаксические ошибки в коде - сборка отменена.
  pause
  exit /b 1
)

rem --- оригинал ---
py -3.11 -m PyInstaller --noconfirm --onefile --noconsole --name ContRolleR --icon=icon.ico --add-data "icon.ico;." --add-data "icon_real.ico;." --add-data "icon.png;." --collect-all flet --collect-all flet_desktop main.py

rem --- двойник (тот же код и иконка, другое имя) ---
py -3.11 -m PyInstaller --noconfirm --onefile --noconsole --name ContRolleR_onefile --icon=icon.ico --add-data "icon.ico;." --add-data "icon_real.ico;." --add-data "icon.png;." --collect-all flet --collect-all flet_desktop main.py

pause
