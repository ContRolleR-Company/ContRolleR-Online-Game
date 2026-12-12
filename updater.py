# ================= updater.py — обновления ContRolleR =================
#  Два бэкенда, выбирается по ссылке:
#   - GitHub: UPDATE_PUBLIC = "владелец/репозиторий"
#       version.json из корня репозитория (ветка main), exe из Releases
#   - Яндекс Диск: UPDATE_PUBLIC = "https://disk.yandex.ru/d/..."
#       (совместимость со старыми установками)
#  В папке релиза должны лежать ContRolleR.exe; в корне репозитория —
#  version.json вида:
#  {"version": "1.10.2", "size_bytes": 26112000,
#   "added": ["..."], "changed": ["..."]}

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

# владелец/репозиторий GitHub или ссылка на публичную папку Яндекс Диска
UPDATE_PUBLIC = "ContRolleR-Company/ContRolleR-online"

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


def _is_repo(public_url):
    """True, если UPDATE_PUBLIC — путь 'владелец/репозиторий', а не ссылка."""
    u = str(public_url or "").strip()
    return bool(u) and not u.startswith(("http://", "https://"))


def _repo_url(public_url, path):
    return f"https://raw.githubusercontent.com/{public_url}/main/{path}"


def gh_release(public_url):
    """Последний релиз через GitHub API. None — если релизов нет."""
    api = f"https://api.github.com/repos/{public_url}/releases/latest"
    req = urllib.request.Request(api, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=TIMEOUT_SEC) as resp:
        return json.loads(resp.read())


def _gh_release_manifest(public_url):
    """Манифест из последнего релиза: версия из тега, размер из ассета."""
    rel = gh_release(public_url)
    ver = str(rel.get("tag_name", "") or "").lstrip("v")
    manifest = {"version": ver}
    for a in rel.get("assets", []) or []:
        if a.get("name") == own_exe_name():
            try:
                manifest["size_bytes"] = int(a.get("size", 0))
            except Exception:
                pass
            href = a.get("browser_download_url")
            if href:
                manifest["_url"] = href
            break
    body = rel.get("body") or ""
    added, changed = [], []
    for line in body.splitlines():
        s = line.strip().lstrip("*-• ").strip()
        if s:
            (changed if line.strip().startswith("*") else added).append(s)
    manifest["added"] = added
    manifest["changed"] = changed
    return manifest


def ya_direct(public_url, path):
    """Прямая ссылка на файл внутри публичной папки Яндекса."""
    api = "https://cloud-api.yandex.net/v1/disk/public/resources/download"
    params = urllib.parse.urlencode({"public_key": public_url, "path": "/" + path.lstrip("/")})
    req = urllib.request.Request(f"{api}?{params}",
                                 headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=TIMEOUT_SEC) as resp:
        return json.loads(resp.read()).get("href")


def _fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=TIMEOUT_SEC) as resp:
        return resp.read()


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
    """Сравнивает версии; возвращает манифест, если есть новая версия."""
    if not public_url:
        raise RuntimeError("ссылка на обновления не настроена")
    if _is_repo(public_url):
        try:
            manifest = json.loads(_fetch(_repo_url(public_url, "version.json")).decode("utf-8"))
        except Exception:
            try:
                manifest = _gh_release_manifest(public_url)
            except Exception:
                # нет ни version.json, ни релизов — актуальная версия
                return None
        if version_tuple(manifest.get("version", "")) <= version_tuple(current_version):
            return None
        return manifest
    href = ya_direct(public_url, "version.json")
    manifest = json.loads(_fetch(href).decode("utf-8"))
    if version_tuple(manifest.get("version", "")) <= version_tuple(current_version):
        return None
    return manifest


def temp_path():
    name = os.path.splitext(own_exe_name())[0] + "_new.exe"
    return os.path.join(tempfile.gettempdir(), name)


def download_update(public_url, manifest, dest, progress=None):
    """Скачивает exe со СВОИМ именем и проверяет целостность."""
    name = own_exe_name()
    total = pick_size(manifest)
    if _is_repo(public_url):
        href = manifest.get("_url") or f"https://github.com/{public_url}/releases/latest/download/{name}"
    else:
        href = ya_direct(public_url, name)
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

    Старая версия сохраняется как ContRolleR.exe.old — если новая вдруг
    не запустится, её можно запустить вручную и всё вернётся.
    """
    if not getattr(sys, "frozen", False):
        return False   # из исходников exe так не подменить
    exe = os.path.abspath(sys.executable)
    new = os.path.abspath(new_exe)
    if not os.path.exists(new):
        return False
    old = exe + ".old"
    bat = os.path.join(tempfile.gettempdir(), "controller_update.bat")
    bat_text = (
        "@echo off\r\n"
        "timeout /t 2 /nobreak >nul\r\n"
        f'if exist "{old}" del /f /q "{old}"\r\n'
        f'move /y "{exe}" "{old}" >nul\r\n'
        f'move /y "{new}" "{exe}" >nul\r\n'
        f'start "" "{exe}"\r\n'
        'del /f /q "%~f0"\r\n'
    )
    with open(bat, "w", encoding="cp866", errors="replace") as f:
        f.write(bat_text)
    subprocess.Popen(["cmd", "/c", bat],
                     creationflags=subprocess.CREATE_NO_WINDOW)
    time.sleep(0.5)
    os._exit(0)


def cleanup_after_success():
    """Приложение успешно стартовало — старый exe.old больше не нужен."""
    if not getattr(sys, "frozen", False):
        return
    old = sys.executable + ".old"
    if os.path.exists(old):
        try:
            os.remove(old)
        except OSError:
            pass
