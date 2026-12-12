# ================= updater.py — обновления ContRolleR =================
#  Теперь обновления берутся с GitHub Releases.
#
#  UPDATE_PUBLIC — это «владелец/репозиторий» (например controller-company/ContRolleR).
#  Как это работает:
#    1) version.json лежит в корне репозитория (ветка main) — там же, где исходники.
#    2) exe кладётся как ассет релиза (Releases -> New release -> ContRolleR.exe).
#    3) Скачивание идёт по ссылке releases/latest/download/<имя exe>.
#  Если UPDATE_PUBLIC — ссылка Яндекса (disk.yandex.ru), работает старый путь:
#  ничего у старых установок не отвалится на переходе.

import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request

TIMEOUT_SEC = 12
NOTES_FILE = "update_notes.json"

# «владелец/репозиторий» на GitHub (или ссылка Яндекса — старый режим)
UPDATE_PUBLIC = "controller-company/ContRolleR"

APP_EXE_NAME = "ContRolleR.exe"


def own_exe_name():
    """Имя запущенного exe — оригинал и двойник качают каждый своё."""
    if getattr(sys, "frozen", False):
        return os.path.basename(sys.executable)
    return APP_EXE_NAME


def pick_size(manifest):
    """Размер своего файла из манифеста (число или словарь по именам)."""
    info = manifest.get("size_bytes") or 0
    if isinstance(info, dict):
        return int(info.get(own_exe_name()) or 0)
    return int(info or 0)


def _fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=TIMEOUT_SEC) as resp:
        return resp.read()


# ------------------------- Яндекс (старый режим) ---------------------

def ya_direct(public_url, path):
    """Прямая ссылка на файл внутри публичной папки Яндекса."""
    api = "https://cloud-api.yandex.net/v1/disk/public/resources/download"
    params = urllib.parse.urlencode({"public_key": public_url, "path": "/" + path.lstrip("/")})
    req = urllib.request.Request(f"{api}?{params}",
                                 headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=TIMEOUT_SEC) as resp:
        return json.loads(resp.read()).get("href")


# ------------------------- GitHub Releases ---------------------------

def _is_github(public_url):
    """True, если UPDATE_PUBLIC — путь «владелец/репозиторий»."""
    return "://" not in str(public_url)


def _gh_manifest_from_release(info, repo):
    """Собирает манифест из ответа GitHub API о последнем релизе."""
    exe = own_exe_name()
    size = 0
    for a in info.get("assets") or []:
        if a.get("name") == exe:
            size = int(a.get("size") or 0)
            break
    body = info.get("body") or ""
    added, changed = [], []
    for line in body.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("*"):
            changed.append(line.lstrip("* ").strip())
        else:
            added.append(line.lstrip("- ").strip())
    return {
        "version": str(info.get("tag_name") or "").lstrip("v"),
        "size_bytes": size,
        "added": added,
        "changed": changed,
        "_repo": repo,
    }


def _gh_release_manifest(repo):
    """Запасной путь: манифест из последнего релиза через GitHub API."""
    url = f"https://api.github.com/repos/{repo}/releases/latest"
    data = _fetch(url)
    return _gh_manifest_from_release(json.loads(data.decode("utf-8")), repo)


# ------------------------- Сравнение версий --------------------------

def version_tuple(s):
    try:
        return tuple(int(x) for x in str(s).split("."))
    except Exception:
        return (0, 0, 0)


def human_size(n):
    n = float(n or 0)
    if n <= 0:
        return ""
    for div, unit in ((1024, "КБ"), (1024 ** 2, "МБ"), (1024 ** 3, "ГБ")):
        if n < div * 1024 or unit == "ГБ":
            v = n / div
            txt = f"{v:.1f}".replace(".", ",")
            return f"{txt} {unit}"
    return ""


def check_update(public_url, current_version):
    """Проверяет наличие новой версии.

    GitHub-режим: сначала version.json из корня репозитория (raw.githubusercontent),
    если его нет — манифест из последнего релиза (GitHub API).
    Яндекс-режим: version.json из публичной папки, как раньше.

    Возвращает манифест, если есть новая версия, иначе None.
    Бросает исключение, если ссылка не настроена или сеть недоступна.
    """
    if not public_url:
        raise RuntimeError("ссылка на обновления не настроена")

    if not _is_github(public_url):
        href = ya_direct(public_url, "version.json")
        manifest = json.loads(_fetch(href).decode("utf-8"))
    else:
        try:
            raw = (f"https://raw.githubusercontent.com/{public_url}"
                   f"/main/version.json")
            manifest = json.loads(_fetch(raw).decode("utf-8"))
            manifest.setdefault("_repo", public_url)
        except Exception:
            manifest = _gh_release_manifest(public_url)

    if version_tuple(manifest.get("version", "")) <= version_tuple(current_version):
        return None
    return manifest


def temp_path():
    name = os.path.splitext(own_exe_name())[0] + "_new.exe"
    return os.path.join(tempfile.gettempdir(), name)


def download_update(public_url, manifest, dest, progress=None):
    """Скачивает exe со СВОИМ именем и проверяет целостность.

    GitHub: releases/latest/download/<имя exe> (redirect на ассет релиза).
    Яндекс: прямая ссылка из публичной папки.
    """
    name = own_exe_name()
    if _is_github(public_url):
        href = (f"https://github.com/{public_url}"
                f"/releases/latest/download/{urllib.parse.quote(name)}")
    else:
        href = ya_direct(public_url, name)

    total = pick_size(manifest)
    req = urllib.request.Request(href, headers={"User-Agent": "Mozilla/5.0"})
    got = 0
    with urllib.request.urlopen(req, timeout=60) as resp, open(dest, "wb") as f:
        while True:
            chunk = resp.read(65536)
            if not chunk:
                break
            f.write(chunk)
            got += len(chunk)
            if progress:
                progress(got, total)
    if os.path.getsize(dest) < 1024 * 1024:
        os.remove(dest)
        raise RuntimeError("файл повреждён (слишком маленький)")
    if total and abs(os.path.getsize(dest) - total) > total * 0.05:
        os.remove(dest)
        raise RuntimeError("файл скачался не полностью")
    return dest


def _base_dir():
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def save_notes(manifest):
    try:
        with open(os.path.join(_base_dir(), NOTES_FILE), "w",
                  encoding="utf-8") as f:
            json.dump(manifest, f, ensure_ascii=False)
    except OSError as e:
        print("Не удалось сохранить заметки обновления:", e)


def load_notes():
    try:
        with open(os.path.join(_base_dir(), NOTES_FILE), "r",
                  encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def apply_and_restart(new_exe):
    """Подменяет exe через служебный bat и перезапускает приложение.

    Старая версия сохраняется как <имя>_old.exe, чтобы её можно было
    вернуть вручную, если новая не запустится. В dev-режиме (запуск из
    Python) просто перезапускает скрипт.
    """
    if not getattr(sys, "frozen", False):
        # Запуск из исходников: перезапуск python-скрипта
        subprocess.Popen([sys.executable] + sys.argv)
        os._exit(0)

    cur = os.path.abspath(sys.executable)
    new_exe = os.path.abspath(new_exe)
    old = os.path.splitext(cur)[0] + "_old.exe"
    bat = os.path.join(tempfile.gettempdir(), "controllerr_update.bat")

    with open(bat, "w", encoding="ascii") as f:
        f.write("@echo off\n")
        f.write("timeout /t 2 /nobreak >nul\n")
        f.write(f'del "{old}" 2>nul\n')
        f.write(f'move /y "{cur}" "{old}" 2>nul\n')
        f.write(f'move /y "{new_exe}" "{cur}"\n')
        f.write(f'start "" "{cur}"\n')
        f.write(f'del "%~f0"\n')

    subprocess.Popen(["cmd", "/c", bat],
                     creationflags=subprocess.CREATE_NO_WINDOW)
    os._exit(0)
