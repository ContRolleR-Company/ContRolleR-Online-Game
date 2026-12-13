# =====================================================================
#  ContRolleR — главный файл приложения
#
#  СТРУКТУРА ФАЙЛА:
#    1. ИМПОРТЫ И НАСТРОЙКИ  — ключи, константы сети, палитры тем
#    2. ТЕМЫ И ФОН           — переключение палитр, анимация RGB-градиента
#    3. STEAM-ЛОГИКА         — чтение диска, кэш, загрузка через API
#    3.5. ВХОД ПО КЛЮЧУ      — экран «Steam App»: ввод ключа, живой поиск
#    4. ОБЩИЕ ВИДЖЕТЫ        — обложки игр, кнопки действий
#    5. ВКЛАДКА STEAM        — библиотека, карточка игры, случайная игра
#    6. ВКЛАДКА МУЗЫКА       — трек через Windows Media + управление
#    7. НАСТРОЙКИ (шестерёнка) — выбор темы оформления
#    7.4. OAUTH-ВХОД         — настоящий вход через Яндекс и Google
#    7.6. ОБЛАКО             — сохранение и восстановление прогресса
#    8. ЗАКРЫТИЕ ОКНА        — Alt+F4: 3 секунды на актив, иначе процесс снят
#    9. ГЛАВНОЕ ОКНО         — боковая панель, переключение вкладок
#
#  Погода живёт в weather.py — файл должен лежать рядом, его не трогаем.
# =====================================================================

# ================= 1. ИМПОРТЫ И НАСТРОЙКИ =================

import flet as ft
import threading
import time
import math
import random
import os
import sys
import re
import json
import base64
import urllib.request
import urllib.error
import webbrowser
import urllib.parse
import http.server
import winreg
import weather  # модуль вкладки «Погода» (файл weather.py рядом)
import extras   # модуль вкладки «Бонус»: ачивки, геймпад, совпадения
import levels   # система уровней: XP за пребывание, эмблемы, карточка профиля
import updater
import localnet  # локальная сеть: заявки и чат между ПК
def resource_path(name):
    """Путь к файлу ресурса: работает и при запуске из Python,
    и внутри exe, собранного PyInstaller (--onefile)."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, name)



def _ico_bmp_to_png(blob):
    """BMP-запись внутри ICO → base64 PNG. Понимает 32-бит, 24-бит и
    палитровые 8-бит картинки, применяет AND-маску прозрачности.
    Только struct и zlib — Pillow не нужен; при любой ошибке None."""
    try:
        import struct as _s
        import zlib
        if blob[:4] != b"(\x00\x00\x00":
            return None
        w, h, _planes, bpp = _s.unpack("<iiHH", blob[4:16])
        if w <= 0 or h <= 0 or bpp not in (8, 24, 32):
            return None
        h2 = h // 2                       # в ICO высота удвоена: картинка + маска
        off = 40
        palette = []
        if bpp == 8:
            try:
                clr_used = _s.unpack("<I", blob[32:36])[0] or 256
            except Exception:
                clr_used = 256
            for idx in range(clr_used):
                b_, g_, r_ = blob[40 + idx * 4:43 + idx * 4]
                palette.append((r_, g_, b_))
            off = 40 + clr_used * 4
        row_bytes = {8: w, 24: w * 3, 32: w * 4}[bpp]
        stride = ((row_bytes + 3) // 4) * 4
        mask_stride = ((w + 31) // 32) * 4
        mask_off = off + stride * h2
        rows = []
        need_mask = bpp in (8, 24)
        for y in range(h2):
            line = blob[off + (h2 - 1 - y) * stride: off + (h2 - y) * stride]
            if len(line) < stride:
                return None
            mask = b""
            if need_mask:
                mask = blob[mask_off + (h2 - 1 - y) * mask_stride:
                            mask_off + (h2 - y) * mask_stride]
            row = bytearray()
            for x in range(w):
                if bpp == 32:
                    b_, g_, r_ = line[x * 4], line[x * 4 + 1], line[x * 4 + 2]
                    a_ = line[x * 4 + 3]
                elif bpp == 24:
                    b_, g_, r_ = line[x * 3], line[x * 3 + 1], line[x * 3 + 2]
                    a_ = 255
                else:
                    if not palette:
                        return None
                    r_, g_, b_ = palette[line[x] % len(palette)]
                    a_ = 255
                if mask and (mask[x // 8] >> (7 - x % 8)) & 1:
                    a_ = 0
                row += bytes((r_, g_, b_, a_))
            rows.append(bytes(row))
        # 32-бит, где вся альфа нулевая: прозрачность по AND-маске
        if bpp == 32 and not any(r[3] for r in rows):
            for y in range(h2):
                mask = blob[mask_off + (h2 - 1 - y) * mask_stride:
                            mask_off + (h2 - y) * mask_stride]
                row = bytearray(rows[y])
                for x in range(w):
                    if not (mask[x // 8] >> (7 - x % 8)) & 1:
                        row[x * 4 + 3] = 255
                rows[y] = bytes(row)

        def _chunk(typ, body):
            return (_s.pack(">I", len(body)) + typ + body +
                    _s.pack(">I", zlib.crc32(typ + body) & 0xFFFFFFFF))

        raw = b"".join(b"\x00" + r for r in rows)
        out = b"\x89PNG\r\n\x1a\n"
        out += _chunk(b"IHDR", _s.pack(">IIBBBBB", w, h2, 8, 6, 0, 0, 0))
        out += _chunk(b"IDAT", zlib.compress(raw, 6))
        out += _chunk(b"IEND", b"")
        return base64.b64encode(out).decode("ascii")
    except Exception:
        return None


ICO_NAMES = ("icon_real.ico", "icon_real.jpg", "icon_real.jpeg",
             "icon_real.jfif", "icon_real.png", "icon.png")


def ico_png_b64():
    """Ищет иконку рядом с программой (icon_real.ico / .jpg / .jpeg /
    .jfif / .png / icon.png) и возвращает base64 самой крупной картинки.
    Понимает: PNG-файл, JPEG-файл (даже названный .ico), ICO с записями
    PNG и ICO с BMP-записями (8/24/32 бит + AND-маска). Если ничего не
    нашлось — None (на заставке запасная пиктограмма), а в консоли
    будет понятно, что искали и что не сработало."""
    try:
        found_any = False
        for name in ICO_NAMES:
            path = resource_path(name)
            if not os.path.exists(path):
                continue
            found_any = True
            with open(path, "rb") as f:
                data = f.read()
            if data[:8] == b"\x89PNG\r\n\x1a\n":
                print(f"Иконка: {name} — PNG, загружена")
                return base64.b64encode(data).decode("ascii")
            if data[:3] == b"\xff\xd8\xff":
                print(f"Иконка: {name} — JPEG, загружена")
                return base64.b64encode(data).decode("ascii")
            if len(data) >= 6 and data[:4] == b"\x00\x00\x01\x00":
                import struct as _s
                cnt = _s.unpack("<H", data[4:6])[0]
                entries = []
                off = 6
                for _ in range(cnt):
                    if off + 16 > len(data):
                        break
                    bw, bh, _c, _r, _p, _bpp, size_, offset = \
                        _s.unpack("<BBBBHHII", data[off:off + 16])
                    off += 16
                    w_, h_ = (bw or 256), (bh or 256)
                    entries.append((w_ * h_, offset, size_))
                entries.sort(reverse=True)   # от крупной к мелкой
                for _area, offset, size_ in entries:
                    if size_ <= 0 or offset + size_ > len(data):
                        continue
                    blob = data[offset:offset + size_]
                    if blob[:8] == b"\x89PNG\r\n\x1a\n":
                        print(f"Иконка: {name} — ICO с PNG-записью, загружена")
                        return base64.b64encode(blob).decode("ascii")
                    if blob[:3] == b"\xff\xd8\xff":
                        print(f"Иконка: {name} — ICO с JPEG-записью, загружена")
                        return base64.b64encode(blob).decode("ascii")
                    bmp = _ico_bmp_to_png(blob)
                    if bmp:
                        print(f"Иконка: {name} — ICO с BMP-записью, загружена")
                        return bmp
                print(f"Иконка: {name} — ICO прочитан, но ни одна запись "
                      f"не распозналась")
        if not found_any:
            print("Иконка: рядом с программой нет icon_real.ico "
                  "(или icon_real.png/jpg/jfif) — на заставке запасная "
                  "пиктограмма. Положи файл рядом с main.py.")
        return None
    except Exception as e:
        print("Иконка: не удалось прочитать:", e)
        return None


def _data_dir():
    """Единая папка данных: %APPDATA%\\ContRolleR. Оттуда данные
    не теряются ни при запуске из другой папки, ни у exe."""
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    d = os.path.join(base, "ContRolleR")
    try:
        os.makedirs(d, exist_ok=True)
    except Exception:
        d = os.path.dirname(os.path.abspath(__file__))
    return d


def _data_file(name):
    return os.path.join(_data_dir(), name)


def _legacy_dirs():
    """Места, где раньше могли лежать данные приложения."""
    dirs = []
    if getattr(sys, "frozen", False):
        dirs.append(os.path.dirname(sys.executable))
    dirs.append(os.path.dirname(os.path.abspath(__file__)))
    dirs.append(os.getcwd())
    home = os.path.expanduser("~")
    dirs.append(os.path.join(home, "Desktop"))
    dirs.append(os.path.join(home, "OneDrive", "Desktop"))
    seen, out = set(), []
    for d in dirs:
        if d and d not in seen and os.path.isdir(d):
            seen.add(d)
            out.append(d)
    return out


def migrate_legacy_data():
    """Одноразовый перенос старых данных в единую папку.
    Для кэша берётся самая богатая копия — по числу игр."""
    dd = _data_dir()
    import shutil
    for name in ("steam_cache.json", "settings.json", "time_stats.json",
                 "stats_cache.json", "friends.json"):
        target = os.path.join(dd, name)
        best, best_key = None, -1
        for d in _legacy_dirs():
            path = os.path.join(d, name)
            if not os.path.exists(path) or \
               os.path.abspath(path) == os.path.abspath(target):
                continue
            try:
                if name == "steam_cache.json":
                    with open(path, "r", encoding="utf-8") as f:
                        key = len(json.load(f).get("games", []))
                else:
                    key = os.path.getsize(path)
            except Exception:
                key = 0
            if key >= best_key and key > 0:
                best_key, best = key, path
        if best:
            cur_key = -1
            if os.path.exists(target):
                try:
                    if name == "steam_cache.json":
                        with open(target, "r", encoding="utf-8") as f:
                            cur_key = len(json.load(f).get("games", []))
                    else:
                        cur_key = os.path.getsize(target)
                except Exception:
                    cur_key = 0
            if best_key > cur_key:
                try:
                    shutil.copyfile(best, target)
                    print(f"Миграция: {name} обновлён из {best} ({best_key} > {cur_key})")
                except Exception as e:
                    print(f"Миграция: не удалось перенести {name}: {e}")
    # если в текущих настройках нет аккаунта — ищем его в старых копиях
    try:
        cur = os.path.join(dd, "settings.json")
        with open(cur, "r", encoding="utf-8") as f:
            cur_data = json.load(f)
        if not cur_data.get("account"):
            for d in _legacy_dirs():
                path = os.path.join(d, "settings.json")
                if not os.path.exists(path) or \
                   os.path.abspath(path) == os.path.abspath(cur):
                    continue
                try:
                    with open(path, "r", encoding="utf-8") as f:
                        old = json.load(f)
                    if old.get("account"):
                        steam_part = cur_data.get("steam") or {}
                        cur_data.update(old)
                        cur_data["steam"] = steam_part
                        with open(cur, "w", encoding="utf-8") as f:
                            json.dump(cur_data, f, ensure_ascii=False)
                        print("Миграция: аккаунт восстановлен из старых настроек")
                        break
                except Exception:
                    pass
    except Exception:
        pass


# Ключ и профиль Steam больше не вшиты в код: их вводит пользователь
# на экране входа «Steam App» (раздел 3.5), приложение проверяет ключ
# живым запросом к Steam и хранит профиль в settings.json.
STEAM_KEY_LEN = 32            # настоящий ключ Steam — ровно 32 символа
STEAM_KEY_INFO_URL = "https://steamcommunity.com/dev/apikey"
STEAM_GATE_MIN_SEC = 3.0      # минимальное «живое» время поиска, сек
STEAM_GATE_MAX_SEC = 10.0     # максимальное время поиска, сек

MAX_ATTEMPTS = 5            # не больше 5 попыток — загрузка
                             # не может висеть дольше ~40 секунд
RETRY_DELAY = 4.0
TIMEOUT_SEC = 12

CACHE_FILE = _data_file("steam_cache.json")
CACHE_TTL_SEC = 600

TIME_STATS_FILE = _data_file("time_stats.json")
STATS_GENRE_FILE = _data_file("stats_cache.json")
FRIENDS_FILE = _data_file("friends.json")
FRIENDS_SERVER_URL = ""   # адрес сервера друзей — впишем вместе с VPS
SESSION_STARTED = time.time()

SETTINGS_FILE = _data_file("settings.json")
APP_VERSION = "1.10.1"          # <-- поднимай при каждом выпуске обновления
UPDATE_STATE = {"available": None}   # манифест доступного обновления
LANG_REOPEN = {"flag": False}  # одноразовый флаг: после смены языка открыть «Язык»

# ==== 1.4 ЗВУКИ УВЕДОМЛЕНИЙ ====
# Звуки генерируются кодом при запуске — никаких внешних файлов,
# после сборки exe они всегда внутри.
import struct as _struct
import wave as _wave
import io as _io
try:
    import winsound
except ImportError:
    winsound = None


def _tone(freq, ms, vol=0.45, sr=22050):
    n = int(sr * ms / 1000)
    fade = max(1, n // 4)
    out = bytearray()
    for i in range(n):
        k = i / fade if i < fade else (n - i) / fade
        a = min(1.0, k) * vol
        out += _struct.pack("<h", int(32767 * a *
                            math.sin(2 * math.pi * freq * i / sr)))
    return bytes(out)


def _wav(*tones):
    buf = _io.BytesIO()
    with _wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(22050)
        for t in tones:
            w.writeframes(t)
    return buf.getvalue()


SND_MSG = _wav(_tone(880, 90), _tone(1318, 170))          # новое сообщение
SND_FRIEND = _wav(_tone(660, 90), _tone(880, 90),
                  _tone(1046, 210))                        # заявка в друзья


# Играем из wav-файла во временной папке: SND_MEMORY вместе с
# SND_ASYNC ненадёжен — буфер может собрать сборщик мусора, и звук
# умирает молча. Файл живёт всегда — проблема исчезает.
_SND_DIR = _data_dir()
SND_FILES = {}


def _init_sounds():
    for key, data in (("msg", SND_MSG), ("friend", SND_FRIEND)):
        try:
            path = os.path.join(_SND_DIR, f"notify_{key}.wav")
            if not os.path.exists(path):
                with open(path, "wb") as f:
                    f.write(data)
            SND_FILES[key] = path
        except Exception:
            pass


_init_sounds()


def play_notify(kind="msg"):
    if not winsound:
        return
    path = SND_FILES.get(kind)
    if not path:
        return
    try:
        winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC)
    except Exception:
        pass

# Загрузочный экран (splash): фразы и тайминги
SPLASH_STEPS = 4        # 4 фразы по 0.8 сек — заставка ~3.8 секунды
SPLASH_STEP_SEC = 0.8   # сколько секунд держится каждая фраза
SPLASH_FADE_SEC = 0.6   # длительность затухания экрана
SPLASH_SKIP = {"fast": False}   # F4 во время загрузки — быстрый старт

SPLASH_PHRASES = [
    "Начинаю вводить в гибернацию $_$",
    "Подогреваю RGB-пламя…",
    "Пробуждаю геймпад от дрёмы…",
    "Утрясаю роллы в ContRolleR…",
    "Ищу твою библиотеку Steam…",
    "Качаю обложки без спешки…",
    "Настраиваю волны и скалы…",
    "Заводим моторчик…",
    "Синхронизирую суши с геймпадом…",
]

# Палитры тем. bg — цвета градиента фона, card — фон карточек,
# sidebar — боковая панель, accent — неон, text — цвета текста.
# ВАЖНО: ключ bg есть у ВСЕХ тем (его отсутствие ломало запуск).
PALETTES = {
    "dark": {
        "name": "Тёмная",
        "bg": ["#0A0A0A", "#14101F", "#1E1A2E"],
        "card": "#1A1A2E", "sidebar": "#14141F",
        "accent": "#7C4DFF", "accent_dim": "#2E1A3F",
        "text": "#FFFFFF", "text_sec": "#A0A0A0",
        "ok": "#2E5A3F", "animated": False,
    },
    "light": {
        "name": "Светлая",
        "bg": ["#F4F4FA", "#E8E6F4", "#E2DEF0"],
        "card": "#FFFFFF", "sidebar": "#ECEAF6",
        "accent": "#7C4DFF", "accent_dim": "#5B3FA8",
        "text": "#1A1A2E", "text_sec": "#5A5A6E",
        "ok": "#2E7D4F", "animated": False,
    },
    "purple": {
        "name": "Фиолетовая",
        "bg": ["#1A0F2E", "#2E1A3F", "#3E2260"],
        "card": "#2A1A45", "sidebar": "#1E1230",
        "accent": "#B388FF", "accent_dim": "#5B3FA8",
        "text": "#FFFFFF", "text_sec": "#C0B0E0",
        "ok": "#3F8F5F", "animated": False,
    },
    "rgb": {
        "name": "Переливающаяся (RGB)",
        "bg": ["#0A0A1A", "#2E1050", "#121A52"],   # стартовые цвета, дальше анимация
        "card": "#161622", "sidebar": "#12121A",
        "accent": "#7C4DFF", "accent_dim": "#2E1A3F",
        "text": "#FFFFFF", "text_sec": "#A0A0A0",
        "ok": "#2E5A3F", "animated": True,
    },
    "rgb_fire": {
        "name": "Огонь (4 цвета)",
        "bg": ["#1A0606", "#6E160A", "#B43C12"],
        "card": "#2A1010", "sidebar": "#1A0A0A",
        "accent": "#FF6D3B", "accent_dim": "#5E1F0A",
        "text": "#FFFFFF", "text_sec": "#E8B0A0",
        "ok": "#2E5A3F", "animated": True,
        "seed": [(26, 6, 6), (110, 22, 10), (180, 60, 18), (90, 12, 26)],
    },
    "rgb_ice": {
        "name": "Лёд (3 цвета)",
        "bg": ["#061020", "#104678", "#3C8CB4"],
        "card": "#0C1E30", "sidebar": "#071420",
        "accent": "#4FD8FF", "accent_dim": "#0F4A66",
        "text": "#FFFFFF", "text_sec": "#A0C8E0",
        "ok": "#2E5A3F", "animated": True,
        "seed": [(6, 16, 32), (16, 70, 120), (60, 140, 180)],
    },
    "rgb_emerald": {
        "name": "Изумруд (5 цветов)",
        "bg": ["#04140C", "#0E5A34", "#1E9E5A"],
        "card": "#0E2418", "sidebar": "#081810",
        "accent": "#3DFFA8", "accent_dim": "#0F4A2E",
        "text": "#FFFFFF", "text_sec": "#9AD8BC",
        "ok": "#2E5A3F", "animated": True,
        "seed": [(4, 20, 12), (14, 90, 52), (30, 160, 90), (60, 200, 120), (10, 60, 40)],
    },
    "rgb_sunset": {
        "name": "Закат (6 цветов)",
        "bg": ["#1E0A1E", "#781E3C", "#DC5028"],
        "card": "#2A1420", "sidebar": "#1A0C16",
        "accent": "#FF8A5C", "accent_dim": "#6E2A3F",
        "text": "#FFFFFF", "text_sec": "#E8B8C8",
        "ok": "#2E5A3F", "animated": True,
        "seed": [(30, 10, 30), (120, 30, 60), (220, 80, 40),
                 (240, 140, 60), (80, 20, 50), (40, 12, 36)],
    },
    "rgb_aurora": {
        "name": "Аврора (8 цветов)",
        "bg": ["#061218", "#0A5046", "#14967A"],
        "card": "#0C1E26", "sidebar": "#07141A",
        "accent": "#3DFFC8", "accent_dim": "#0F4A3E",
        "text": "#FFFFFF", "text_sec": "#9AD8CC",
        "ok": "#2E5A3F", "animated": True,
        "seed": [(6, 18, 24), (10, 80, 70), (20, 150, 120), (40, 200, 140),
                 (60, 90, 160), (80, 40, 140), (30, 60, 110), (14, 40, 50)],
    },
}

PAL = dict(PALETTES["dark"])

# 12 опорных цветов «живого» RGB-цикла — радуга в тёмном стекле
ANIM_SEED = [
    (122, 18, 30),    # винный
    (196, 74, 12),    # оранжевый
    (198, 148, 20),   # янтарный
    (58, 142, 32),    # зелёный
    (14, 138, 108),   # бирюза
    (10, 128, 178),   # морская волна
    (24, 72, 198),    # синий
    (72, 34, 200),    # индиго
    (120, 22, 198),   # фиолетовый
    (188, 22, 168),   # маджента
    (216, 44, 108),   # неоновая роза
    (150, 14, 62),    # малиновый
]
ANIM_PERIOD = 14.0      # полный круг по всем 12 цветам
WOBBLE_AMP = 1.1        # сила «отскока» точек (в цветах)
WOBBLE_PERIOD = 4.5     # время одного «столкновения» волн


def load_settings():
    try:
        with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return dict()


def save_settings(data):
    try:
        with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f)
    except Exception as e:
        print("Не удалось сохранить настройки:", e)


# ================= 1.5. ЯЗЫК И АВТОПЕРЕВОД =================
# Выбор языка хранится в settings.json ("lang"). T() берёт строку из
# словаря UI; нет ключа или языка — тихий фолбэк на русский.
# Автоперевод чата — публичный endpoint Google Translate без ключей,
# с кэшем и страховкой: сбой сети возвращает оригинал.


LANGS = [
    ("ru", "Русский"), ("uk", "Українська"), ("en", "English"),
    ("es", "Español"), ("pt", "Português"), ("de", "Deutsch"),
    ("pl", "Polski"), ("fr", "Français"), ("tr", "Türkçe"),
    ("it", "Italiano"),
]

UI = {
    'friends_info_title': {"ru": "Друзья и статусы"},
    'friends_info_body': {"ru": "Как это работает:\nТвой ID — вечный (12 знаков). Скопируй его и передай другу, а его ID введи в поле выше. Входящую заявку можно принять или отклонить, друга — удалить. Если у нового ID тот же SteamID, что у кого-то из друзей, заявка отклоняется — защита от двойников.\n\nЧто МОЖНО в чате:\nТекст: Enter — отправить, Shift+Enter — новая строка. Пять личных эмодзи: [:Snowie:], [:NewyearTree:], [:Scarf:], [:Deer:], [:Klaus:]. Картинки до 4 МБ (PNG, JPG, JPEG, GIF, WebP, BMP) — клик по картинке открывает её в полном размере. Сообщения на другом языке переводятся автоматически.\n\nЧто НЕЛЬЗЯ:\nСсылки на подозрительные домены, IP-адреса вместо сайта и фишинг — ChatGuard их не пропустит, в чате появится системное сообщение. Сторонние эмодзи (Win+.) не поддерживаются. Картинки тяжелее 4 МБ не отправятся. Сейчас сообщения хранятся только у тебя — доставка между компьютерами появится вместе с сервером друзей.\n\nСтатусы в сети (цветная точка у аватара):\n\U0001F7E2 В сети\n\U0001F534 Не был(а) в сети 5 минут — 6 часов\n\U0001F7E3 Не был(а) в сети 6 — 24 часа\n\U0001F7E1 Не был(а) в сети 1 — 5 дней\n\u26AA Не был(а) в сети больше 5 дней"},
    'profile_info_title': {"ru": "Об аватаре и профиле"},
    'profile_info_body': {"ru": "Что МОЖНО:\nСоздать профиль без входа (имя задаётся один раз) или войти через Яндекс / Google — имя и аватар подтянутся из аккаунта. Сменить или убрать аватар: до 5 МБ, форматы PNG, JPG, WebP. Картинка проверяется на правила содержания — при нарушении появится сообщение «Упс..вы нарушаете правила, смените аватар!».\n\nЕщё можно: сохранить прогресс в облако (библиотека, часы, тема — откроются на другом компьютере), экспортировать профиль в файл profile_backup.json и импортировать его обратно, выйти из профиля.\n\nЧто НЕЛЬЗЯ:\nИмя можно сменить кнопкой «Сменить ник» — смена сохраняется и не перезаписывается при повторном входе через сервис. Перенести прогресс без облака или экспортированного файла нельзя. Кнопка «Выйти» удаляет локальный профиль, но копия в облаке остаётся."},
    'create_info_title': {"ru": "О создании профиля"},
    'create_info_body': {"ru": "Профиль работает без входа в аккаунт: придумайте имя и нажмите «Создать». Позже можно сменить аватар, сохранить прогресс в облако, экспортировать или импортировать профиль и выйти из него."},
    'sidebar_steam': {
        "ru": "Steam apps",
        "uk": "Steam apps",
        "en": "Steam apps",
        "es": "Steam apps",
        "pt": "Steam apps",
        "de": "Steam apps",
        "pl": "Steam apps",
        "fr": "Steam apps",
        "tr": "Steam apps",
        "it": "Steam apps",
    },
    'sidebar_music': {
        "ru": "Музыка",
        "uk": "Музика",
        "en": "Music",
        "es": "Música",
        "pt": "Música",
        "de": "Musik",
        "pl": "Muzyka",
        "fr": "Musique",
        "tr": "Müzik",
        "it": "Musica",
    },
    'sidebar_weather': {
        "ru": "Погода",
        "uk": "Погода",
        "en": "Weather",
        "es": "Clima",
        "pt": "Clima",
        "de": "Wetter",
        "pl": "Pogoda",
        "fr": "Météo",
        "tr": "Hava durumu",
        "it": "Meteo",
    },
    'sidebar_friends': {
        "ru": "Друзья",
        "uk": "Друзі",
        "en": "Friends",
        "es": "Amigos",
        "pt": "Amigos",
        "de": "Freunde",
        "pl": "Znajomi",
        "fr": "Amis",
        "tr": "Arkadaşlar",
        "it": "Amici",
    },
    'sidebar_time': {
        "ru": "Time App",
        "uk": "Time App",
        "en": "Time App",
        "es": "Time App",
        "pt": "Time App",
        "de": "Time App",
        "pl": "Time App",
        "fr": "Time App",
        "tr": "Time App",
        "it": "Time App",
    },
    'sidebar_extras': {
        "ru": "Бонус",
        "uk": "Бонус",
        "en": "Extras",
        "es": "Extras",
        "pt": "Extras",
        "de": "Extras",
        "pl": "Bonus",
        "fr": "Bonus",
        "tr": "Ekstralar",
        "it": "Extra",
    },
    'chat_sys_spam': {
        "ru": "Слишком быстро! Подожди пару секунд",
        "uk": "Занадто швидко! Зачекай пару секунд",
        "en": "Too fast! Wait a couple of seconds",
        "es": "¡Demasiado rápido! Espera un par de segundos",
        "pt": "Rápido demais! Espere alguns segundos",
        "de": "Zu schnell! Warte ein paar Sekunden",
        "pl": "Za szybko! Poczekaj chwilę",
        "fr": "Trop vite ! Attends quelques secondes",
        "tr": "Çok hızlı! Birkaç saniye bekle",
        "it": "Troppo veloce! Aspetta un paio di secondi",
    },
    'sidebar_updates': {
        "ru": "Обновления",
        "uk": "Оновлення",
        "en": "Updates",
        "es": "Actualizaciones",
        "pt": "Atualizações",
        "de": "Updates",
        "pl": "Aktualizacje",
        "fr": "Mises à jour",
        "tr": "Güncellemeler",
        "it": "Aggiornamenti",
    },
    'sidebar_settings': {
        "ru": "Настройки",
        "uk": "Налаштування",
        "en": "Settings",
        "es": "Ajustes",
        "pt": "Configurações",
        "de": "Einstellungen",
        "pl": "Ustawienia",
        "fr": "Paramètres",
        "tr": "Ayarlar",
        "it": "Impostazioni",
    },
    'settings_title': {
        "ru": "Настройки",
        "uk": "Налаштування",
        "en": "Settings",
        "es": "Ajustes",
        "pt": "Configurações",
        "de": "Einstellungen",
        "pl": "Ustawienia",
        "fr": "Paramètres",
        "tr": "Ayarlar",
        "it": "Impostazioni",
    },
    'tab_look': {
        "ru": "Оформление",
        "uk": "Оформлення",
        "en": "Appearance",
        "es": "Apariencia",
        "pt": "Aparência",
        "de": "Darstellung",
        "pl": "Wygląd",
        "fr": "Apparence",
        "tr": "Görünüm",
        "it": "Aspetto",
    },
    'tab_account': {
        "ru": "Аккаунт",
        "uk": "Акаунт",
        "en": "Account",
        "es": "Cuenta",
        "pt": "Conta",
        "de": "Konto",
        "pl": "Konto",
        "fr": "Compte",
        "tr": "Hesap",
        "it": "Account",
    },
    'tab_lang': {
        "ru": "Язык",
        "uk": "Мова",
        "en": "Language",
        "es": "Idioma",
        "pt": "Idioma",
        "de": "Sprache",
        "pl": "Język",
        "fr": "Langue",
        "tr": "Dil",
        "it": "Lingua",
    },
    'lang_hint': {
        "ru": "Выбор сохраняется сразу и применяется ко всему приложению",
        "uk": "Вибір зберігається одразу і застосовується до всього застосунку",
        "en": "Your choice is saved instantly and applied across the whole app",
        "es": "La elección se guarda al instante y se aplica en toda la aplicación",
        "pt": "A escolha é salva na hora e aplicada em todo o aplicativo",
        "de": "Die Auswahl wird sofort gespeichert und auf die gesamte App angewendet",
        "pl": "Wybór jest zapisywany od razu i stosowany w całej aplikacji",
        "fr": "Le choix est enregistré instantanément et appliqué à toute l'application",
        "tr": "Seçim anında kaydedilir ve tüm uygulamaya uygulanır",
        "it": "La scelta viene salvata all'istante e applicata a tutta l'app",
    },
    'chat_hint': {
        "ru": "Сообщение... (Enter — отправить, Shift+Enter — новая строка)",
        "uk": "Повідомлення... (Enter — надіслати, Shift+Enter — новий рядок)",
        "en": "Message... (Enter — send, Shift+Enter — new line)",
        "es": "Mensaje... (Enter — enviar, Shift+Enter — nueva línea)",
        "pt": "Mensagem... (Enter — enviar, Shift+Enter — nova linha)",
        "de": "Nachricht... (Enter — senden, Shift+Enter — neue Zeile)",
        "pl": "Wiadomość... (Enter — wyślij, Shift+Enter — nowa linia)",
        "fr": "Message... (Entrée — envoyer, Maj+Entrée — nouvelle ligne)",
        "tr": "Mesaj... (Enter — gönder, Shift+Enter — yeni satır)",
        "it": "Messaggio... (Invio — invia, Shift+Invio — nuova riga)",
    },
    'chat_close': {
        "ru": "Закрыть",
        "uk": "Закрити",
        "en": "Close",
        "es": "Cerrar",
        "pt": "Fechar",
        "de": "Schließen",
        "pl": "Zamknij",
        "fr": "Fermer",
        "tr": "Kapat",
        "it": "Chiudi",
    },
    'chat_sys_unsupported': {
        "ru": "данный формат не поддерживается.",
        "uk": "даний формат не підтримується.",
        "en": "this format is not supported.",
        "es": "este formato no es compatible.",
        "pt": "este formato não é compatível.",
        "de": "dieses Format wird nicht unterstützt.",
        "pl": "ten format nie jest obsługiwany.",
        "fr": "ce format n'est pas pris en charge.",
        "tr": "bu biçim desteklenmiyor.",
        "it": "questo formato non è supportato.",
    },
    'chat_sys_malware': {
        "ru": "Один из пользователей пытался отправить вредоносное ПО/Ссылку.",
        "uk": "Один із користувачів намагався надіслати шкідливе ПЗ/Посилання.",
        "en": "One of the users tried to send malicious software or a link.",
        "es": "Uno de los usuarios intentó enviar software malicioso o un enlace.",
        "pt": "Um dos usuários tentou enviar software malicioso ou um link.",
        "de": "Einer der Nutzer versuchte, Schadsoftware oder einen Link zu senden.",
        "pl": "Jeden z użytkowników próbował wysłać złośliwe oprogramowanie lub link.",
        "fr": "L'un des utilisateurs a tenté d'envoyer un logiciel malveillant ou un lien.",
        "tr": "Kullanıcılardan biri kötü amaçlı yazılım veya bağlantı göndermeye çalıştı.",
        "it": "Uno degli utenti ha tentato di inviare malware o un collegamento.",
    },
    'chat_footer': {
        "ru": "Доставка между компьютерами появится вместе с сервером друзей",
        "uk": "Доставка між комп'ютерами з'явиться разом із сервером друзів",
        "en": "Delivery between computers will arrive together with the friends server",
        "es": "La entrega entre computadoras llegará junto con el servidor de amigos",
        "pt": "A entrega entre computadores chegará junto com o servidor de amigos",
        "de": "Die Zustellung zwischen Computern kommt zusammen mit dem Freunde-Server",
        "pl": "Dostawa między komputerami pojawi się wraz z serwerem znajomych",
        "fr": "La livraison entre ordinateurs arrivera avec le serveur d'amis",
        "tr": "Bilgisayarlar arası teslimat arkadaş sunucusuyla birlikte gelecek",
        "it": "La consegna tra computer arriverà insieme al server degli amici",
    },
    'presence_online': {
        "ru": "В сети",
        "uk": "У мережі",
        "en": "Online",
        "es": "En línea",
        "pt": "Online",
        "de": "Online",
        "pl": "Online",
        "fr": "En ligne",
        "tr": "Çevrimiçi",
        "it": "Online",
    },
    'presence_idle5': {
        "ru": "Не был(а) в сети 5 минут — 6 часов",
        "uk": "Бездіє понад 5 хвилин",
        "en": "Inactive for over 5 minutes",
        "es": "Inactivo por más de 5 minutos",
        "pt": "Inativo por mais de 5 minutos",
        "de": "Seit über 5 Minuten inaktiv",
        "pl": "Nieaktywny ponad 5 minut",
        "fr": "Inactif depuis plus de 5 minutes",
        "tr": "5 dakikadır boşta",
        "it": "Inattivo da oltre 5 minuti",
    },
    'presence_hours': {
        "ru": "Не был(а) в сети 6 — 24 часа",
        "uk": "Неактивний кілька годин",
        "en": "Inactive for several hours",
        "es": "Inactivo por varias horas",
        "pt": "Inativo por várias horas",
        "de": "Seit Stunden inaktiv",
        "pl": "Nieaktywny od kilku godzin",
        "fr": "Inactif depuis plusieurs heures",
        "tr": "Birkaç saattir etkin değil",
        "it": "Inattivo da diverse ore",
    },
    'presence_3days': {
        "ru": "Не был(а) в сети 1 — 5 дней",
        "uk": "Був(ла) у мережі 3 дні тому",
        "en": "Last seen 3 days ago",
        "es": "Visto hace 3 días",
        "pt": "Visto há 3 dias",
        "de": "Zuletzt online vor 3 Tagen",
        "pl": "Ostatnio widziany 3 dni temu",
        "fr": "Vu il y a 3 jours",
        "tr": "Son 3 gün önce görüldü",
        "it": "Visto 3 giorni fa",
    },
    'presence_long': {
        "ru": "Не был(а) в сети больше 5 дней",
        "uk": "Був(ла) у мережі давно",
        "en": "Last seen a long time ago",
        "es": "Visto hace mucho tiempo",
        "pt": "Visto há muito tempo",
        "de": "Lange nicht mehr online",
        "pl": "Dawno niewidziany",
        "fr": "Vu il y a longtemps",
        "tr": "Uzun süre önce görüldü",
        "it": "Visto molto tempo fa",
    },
    'friends_title': {
        "ru": "Друзья",
        "uk": "Друзі",
        "en": "Friends",
        "es": "Amigos",
        "pt": "Amigos",
        "de": "Freunde",
        "pl": "Znajomi",
        "fr": "Amis",
        "tr": "Arkadaşlar",
        "it": "Amici",
    },
    'my_id': {
        "ru": "Твой ID (вечный):",
        "uk": "Твій ID (вічний):",
        "en": "Your ID (permanent):",
        "es": "Tu ID (permanente):",
        "pt": "Seu ID (permanente):",
        "de": "Deine ID (dauerhaft):",
        "pl": "Twój ID (stały):",
        "fr": "Ton ID (permanent) :",
        "tr": "Senin ID'n (kalıcı):",
        "it": "Il tuo ID (permanente):",
    },
    'copy_btn': {
        "ru": "Копировать",
        "uk": "Копіювати",
        "en": "Copy",
        "es": "Copiar",
        "pt": "Copiar",
        "de": "Kopieren",
        "pl": "Kopiuj",
        "fr": "Copier",
        "tr": "Kopyala",
        "it": "Copia",
    },
    'add_btn': {
        "ru": "Добавить",
        "uk": "Додати",
        "en": "Add",
        "es": "Añadir",
        "pt": "Adicionar",
        "de": "Hinzufügen",
        "pl": "Dodaj",
        "fr": "Ajouter",
        "tr": "Ekle",
        "it": "Aggiungi",
    },
    'add_field_hint': {
        "ru": "ID друга (12 знаков)",
        "uk": "ID друга (12 знаків)",
        "en": "Friend's ID (12 characters)",
        "es": "ID del amigo (12 caracteres)",
        "pt": "ID do amigo (12 caracteres)",
        "de": "ID des Freundes (12 Zeichen)",
        "pl": "ID znajomego (12 znaków)",
        "fr": "ID de l'ami (12 caractères)",
        "tr": "Arkadaşın ID'si (12 karakter)",
        "it": "ID dell'amico (12 caratteri)",
    },
    'accept_btn': {
        "ru": "Принять",
        "uk": "Прийняти",
        "en": "Accept",
        "es": "Aceptar",
        "pt": "Aceitar",
        "de": "Annehmen",
        "pl": "Akceptuj",
        "fr": "Accepter",
        "tr": "Kabul et",
        "it": "Accetta",
    },
    'deny_btn': {
        "ru": "Отказать",
        "uk": "Відхилити",
        "en": "Decline",
        "es": "Rechazar",
        "pt": "Recusar",
        "de": "Ablehnen",
        "pl": "Odrzuć",
        "fr": "Refuser",
        "tr": "Reddet",
        "it": "Rifiuta",
    },
    'remove_btn': {
        "ru": "Удалить",
        "uk": "Видалити",
        "en": "Remove",
        "es": "Eliminar",
        "pt": "Remover",
        "de": "Entfernen",
        "pl": "Usuń",
        "fr": "Supprimer",
        "tr": "Kaldır",
        "it": "Rimuovi",
    },
    'chat_btn_tt': {
        "ru": "Чат",
        "uk": "Чат",
        "en": "Chat",
        "es": "Chat",
        "pt": "Chat",
        "de": "Chat",
        "pl": "Czat",
        "fr": "Discussion",
        "tr": "Sohbet",
        "it": "Chat",
    },
    'sent_pending': {
        "ru": "Заявка отправлена:",
        "uk": "Заявку надіслано:",
        "en": "Request sent:",
        "es": "Solicitud enviada:",
        "pt": "Pedido enviado:",
        "de": "Anfrage gesendet:",
        "pl": "Zaproszenie wysłane:",
        "fr": "Demande envoyée :",
        "tr": "İstek gönderildi:",
        "it": "Richiesta inviata:",
    },
}

def load_lang():
    try:
        return load_settings().get("lang") or "ru"
    except Exception:
        return "ru"


CURRENT_LANG = load_lang()


def set_lang(code):
    """Сохраняем язык в settings.json — переживает перезапуск."""
    global CURRENT_LANG
    CURRENT_LANG = code
    try:
        d = load_settings()
        d["lang"] = code
        save_settings(d)
    except Exception as e:
        print("Не удалось сохранить язык:", e)


def T(key):
    """Строка интерфейса на выбранном языке. Нет ключа или языка —
    тихий фолбэк на русский, ничего не роняет."""
    row = UI.get(key)
    if not row:
        return key
    return row.get(CURRENT_LANG) or row.get("ru") or key


TRANSLATE_CACHE = {}


def translate_text(text):
    """Автоперевод на выбранный язык. Русский — без сетевых запросов.
    Сбой сети возвращает оригинал: чат не падает, просто без перевода."""
    try:
        if not text or CURRENT_LANG == "ru":
            return text
        ck = (CURRENT_LANG, text)
        if ck in TRANSLATE_CACHE:
            return TRANSLATE_CACHE[ck]
        url = ("https://translate.googleapis.com/translate_a/single"
               "?client=gtx&sl=auto&tl=" + CURRENT_LANG + "&dt=t&q=" +
               urllib.parse.quote(text))
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=5) as r:
            data = json.loads(r.read().decode("utf-8"))
        out = "".join(part[0] for part in data[0] if part and part[0])
        out = out.strip() or text
        TRANSLATE_CACHE[ck] = out
        return out
    except Exception as e:
        print("Переводчик недоступен, показываю оригинал:", e)
        return text



# ================= 2. ТЕМЫ И ФОН =================

def _hex_to_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _rgb_to_hex(rgb):
    return "#%02X%02X%02X" % tuple(max(0, min(255, int(v))) for v in rgb)


def _mix(c1, c2, k):
    return tuple(c1[i] + (c2[i] - c1[i]) * k for i in range(3))


def cycle_colors(t):
    """Четыре цвета градиента для момента t.

    Точки едут по кольцу цветов ТЕКУЩЕЙ темы (её ключ seed; если его
    нет — общий ANIM_SEED) и вдобавок «дышат»: то сжимаются друг к
    другу (цвета сливаются во вспышку), то отскакивают обратно —
    как волна о скалу. Вторая гармоника с золотым сечением делает
    отскоки неровными.
    """
    seed = PAL.get("seed") or ANIM_SEED
    n = len(seed)

    def color_at(phase):
        phase %= n
        i = int(phase) % n
        f = phase - int(phase)
        k = (1 - math.cos(f * math.pi)) / 2
        return _rgb_to_hex(_mix(seed[i], seed[(i + 1) % n], k))

    base = (t / ANIM_PERIOD) * n
    colors = list()
    for j in range(4):
        wobble = math.sin(2 * math.pi * t / WOBBLE_PERIOD + j * 1.7) * WOBBLE_AMP
        wobble += 0.5 * math.sin(2 * math.pi * t / (WOBBLE_PERIOD * 1.618) + j * 2.3)
        colors.append(color_at(base + j * n / 4 + wobble))
    return colors


def static_gradient():
    return ft.LinearGradient(
        begin=ft.alignment.top_left,
        end=ft.alignment.bottom_right,
        colors=PAL["bg"],
    )


def apply_theme(name):
    PAL.clear()
    PAL.update(PALETTES.get(name, PALETTES["dark"]))
    data = load_settings()
    data["theme"] = name
    save_settings(data)


# ================= 2.5. НОВОГОДНИЙ РЕЖИМ =================
def festive_by_date():
    t = time.localtime()
    return t.tm_mon == 12 or (t.tm_mon == 1 and t.tm_mday <= 14)


def festive_active():
    try:
        return bool(load_settings().get("festive", festive_by_date()))
    except Exception:
        return festive_by_date()


GARLAND_COLORS = ["#FF5252", "#FFD740", "#69F0AE", "#40C4FF", "#B388FF"]


def build_garland():
    """Каждая лампочка дышит по своей синусоиде: свои фаза и скорость,
    плюс случайные вспышки-иски. Живой свет, не «бегущий огонёк»."""
    lights, meta = [], []
    rnd = random.Random(777)
    for i in range(18):
        col = GARLAND_COLORS[i % len(GARLAND_COLORS)]
        c = ft.Container(
            width=9, height=9, border_radius=5,
            bgcolor=ft.Colors.with_opacity(0.4, col),
            shadow=ft.BoxShadow(blur_radius=6, color=col,
                                offset=ft.Offset(0, 0)))
        lights.append(c)
        meta.append({"col": col, "ph": rnd.uniform(0, 6.28),
                     "spd": rnd.uniform(0.9, 2.2),
                     "next_flash": rnd.uniform(2, 8)})

    garland = ft.Container(
        content=ft.Row(lights, alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
        padding=ft.padding.only(left=20, right=20, top=2),
    )

    def loop():
        t0 = time.monotonic()
        while True:
            t = time.monotonic() - t0
            for i, c in enumerate(lights):
                m = meta[i]
                glow = 0.30 + 0.70 * (0.5 + 0.5 *
                       math.sin(t * m["spd"] * 2 + m["ph"]))
                if t >= m["next_flash"]:
                    glow = 1.0
                    m["next_flash"] = t + random.uniform(3, 9)
                c.bgcolor = ft.Colors.with_opacity(
                    0.25 + 0.75 * glow, m["col"])
                c.shadow = ft.BoxShadow(
                    blur_radius=4 + 12 * glow, color=m["col"],
                    offset=ft.Offset(0, 0))
            # один апдейт на все 18 лампочек: ~4 кадра в секунду —
            # глазу разницы не видно, а окну заметно легче
            try:
                garland.update()
            except Exception:
                pass
            time.sleep(0.25)

    threading.Thread(target=loop, daemon=True).start()
    return garland



def build_snow_overlay():
    """Слой падающего снега поверх окна: 48 снежинок, честные 30 кадров
    в секунду (поток спит ровно столько, сколько осталось до кадра),
    движение по реальному времени — полёт плавный на любой машине.
    Слой не перехватывает клики и обновляет только себя."""
    rnd = random.Random(2024)
    flakes, meta = [], []
    W, H = 1280.0, 720.0
    for _ in range(48):
        glyph = rnd.choice(["❄", "❅", "❆", "•", "•"])
        size = rnd.randint(8, 16)
        op = rnd.uniform(0.25, 0.85)
        f = ft.Container(
            content=ft.Text(glyph, size=size,
                            color=ft.Colors.with_opacity(op, "#FFFFFF")),
            rotate=0)
        flakes.append(f)
        meta.append({
            "x": rnd.uniform(0, W), "y": rnd.uniform(-H, 0),
            "spd": rnd.uniform(28, 75),        # пикселей в секунду вниз
            "amp": rnd.uniform(8, 30),         # размах покачивания
            "ph": rnd.uniform(0, 6.28),        # фаза качания
            "sway": rnd.uniform(0.4, 1.2),     # скорость качания
            "rot": rnd.uniform(0.5, 2.0),      # скорость вращения
        })

    layer = ft.Stack(flakes, expand=True)
    last = {"t": time.time()}

    def loop():
        frame = 1.0 / 30.0
        while True:
            t0 = time.time()
            dt = min(0.1, t0 - last["t"])
            last["t"] = t0
            for f, m in zip(flakes, meta):
                m["y"] += m["spd"] * dt
                if m["y"] > H + 12:
                    m["y"] = -14
                    m["x"] = rnd.uniform(0, W)
                m["x"] += math.sin(t0 * m["sway"] + m["ph"]) * m["amp"] * dt
                f.left = max(-12, m["x"] % (W + 24))
                f.top = m["y"]
                try:
                    f.rotate = (t0 * m["rot"]) % 6.28
                except Exception:
                    pass
            try:
                layer.update()
            except Exception:
                pass
            spent = time.time() - t0
            time.sleep(max(0.0, frame - spent))

    threading.Thread(target=loop, daemon=True).start()
    return layer


def find_steam_root():
    """Настоящий путь установки Steam из реестра Windows."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
            return winreg.QueryValueEx(k, "SteamPath")[0]
    except OSError:
        return None


def find_installed_appids():
    installed = set()
    roots = []
    steam_root = find_steam_root()
    if steam_root:
        roots.append(steam_root)
    # запасные варианты, если реестр вдруг не ответил
    roots += [
        r"C:\Program Files (x86)\Steam",
        r"C:\Program Files\Steam",
    ]
    for root in roots:
        vdf_path = os.path.join(root, "steamapps", "libraryfolders.vdf")
        if not os.path.exists(vdf_path):
            continue
        try:
            with open(vdf_path, "r", encoding="utf-8", errors="ignore") as f:
                text = f.read()
            # все библиотеки, которые Steam сам прописал в своём конфиге
            libs = re.findall(r'"path"\s+"([^"]+)"', text)
            libs.append(root)
            for lib in libs:
                steamapps = os.path.join(lib.replace("\\\\", "\\"), "steamapps")
                if not os.path.isdir(steamapps):
                    continue
                for fname in os.listdir(steamapps):
                    if fname.startswith("appmanifest_") and fname.endswith(".acf"):
                        try:
                            installed.add(int(fname.replace("appmanifest_", "").replace(".acf", "")))
                        except ValueError:
                            pass
        except Exception as e:
            print("Не удалось прочитать библиотеки Steam:", e)
    return installed


def load_from_cache(fresh_only=False):
    if not os.path.exists(CACHE_FILE):
        return None
    try:
        with open(CACHE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if fresh_only and time.time() - data.get("ts", 0) > CACHE_TTL_SEC:
            return None
        return data.get("games", list())
    except Exception:
        pass
    return None


def save_to_cache(games):
    try:
        with open(CACHE_FILE, "w", encoding="utf-8") as f:
            json.dump({"ts": time.time(), "games": games}, f)
    except Exception as e:
        print("Не удалось сохранить кэш:", e)


def load_games(api_key, steamid, progress=None):
    # Загрузка библиотеки: сначала Steam API (если есть ключ и SteamID),
    # при любой неудаче — игры, найденные на дисках (appmanifest_*.acf).
    last_error = ""

    cached = load_from_cache(fresh_only=True)
    if cached is not None:
        print("Steam: библиотека загружена из кэша")
        return cached, ""

    steamid = (steamid or "").strip()
    can_api = bool(re.fullmatch(r"\d{17}", steamid)) and steam_key_valid(api_key)

    if can_api:
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                url_games = (
                    "https://api.steampowered.com/IPlayerService/GetOwnedGames/v1/"
                    f"?key={api_key}&steamid={steamid}"
                    "&include_appinfo=true&include_played_free_games=true&format=json"
                )
                req = urllib.request.Request(url_games,
                                             headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=TIMEOUT_SEC) as resp:
                    data = json.loads(resp.read())

                resp_obj = data.get("response", dict())
                if "games" not in resp_obj:
                    # у профиля закрыты «Детали игры» — Steam отдал пустой ответ
                    last_error = ("Профиль закрыт: «Детали игры» не публичны. "
                                  "Steam > Настройки > Конфиденциальность > "
                                  "«Детали игры» (Публично)")
                    break

                raw = resp_obj.get("games", list())
                installed_ids = find_installed_appids()
                games = list()
                for g in raw:
                    appid = str(g["appid"])
                    icon_hash = g.get("img_icon_url", "")
                    small_icon = ""
                    if icon_hash:
                        small_icon = ("https://media.steampowered.com/steamcommunity/"
                                      f"public/images/apps/{appid}/{icon_hash}.jpg")
                    minutes = g.get("playtime_forever", 0)
                    games.append({
                        "appid": appid,
                        "name": g.get("name", "Без названия"),
                        "logo": "https://cdn.cloudflare.steamstatic.com/steam/apps/"
                                f"{appid}/header.jpg",
                        "small_icon": small_icon,
                        "hours": minutes // 60,
                        "hours_text": (f"{minutes // 60} ч" if minutes >= 60
                                       else (f"{minutes} мин" if minutes > 0
                                             else "не запускалась")),
                        "installed": int(appid) in installed_ids,
                    })
                print(f"Steam: успех с попытки №{attempt}. Игр: {len(games)}")
                save_to_cache(games)
                return games, ""

            except urllib.error.HTTPError as e:
                if e.code == 403:
                    last_error = "Ключ API неверный или отозван (ошибка 403)"
                    break
                if e.code == 429:
                    last_error = "Слишком много запросов к Steam. Попробуйте позже."
                    break
                last_error = f"HTTP {e.code}"
            except Exception:
                last_error = "Нет соединения с сервером Steam"

            if progress is not None:
                try:
                    progress(attempt, MAX_ATTEMPTS)
                except Exception:
                    pass
            if attempt < MAX_ATTEMPTS:
                time.sleep(RETRY_DELAY)
    else:
        if not steam_key_valid(api_key):
            last_error = "Ключ API не введён"
        else:
            last_error = "SteamID не определён"

    stale = load_from_cache(fresh_only=False)
    if stale is not None:
        print("Steam: показана сохранённая библиотека (API недоступен)")
        reason = f"{last_error} — " if last_error else ""
        return stale, f"{reason}показана сохранённая библиотека"

    # ---- Резерв: игры с дисков ----
    disk = scan_installed_games()
    if disk:
        reason = last_error or "Steam API недоступен"
        print(f"Steam: API недоступен ({reason}), показываю игры с дисков: {len(disk)}")
        return disk, f"Steam API недоступен ({reason}) — показаны игры с дисков"

    return list(), last_error or "Не удалось загрузить библиотеку"



# ================= 3.5. ВХОД ПО API-КЛЮЧУ STEAM (экран «Steam App») =================
#
# Ключ больше не вшит в код: пользователь вводит его сам, приложение
# проверяет ключ живым запросом к Steam (поиск «в реальном времени»,
# от 3 до 10 секунд) и сохраняет профиль в settings.json. Значок «i»
# в правом верхнем углу открывает инструкцию: где взять ключ, как
# его достать, где он используется, чего делать не стоит и куда вставлять.

STEAM_KEY_HELP = [
    ("Где взять",
     "Открой в браузере steamcommunity.com/dev/apikey под своим аккаунтом "
     "Steam. Придумай любое имя ключа (например, ContRolleR) и нажми "
     "Register — ключ появится на странице, скопируй его."),
    ("Что вводить",
     "Одно поле принимает два варианта: ключ API (32 символа) или твой "
     "SteamID — 17 цифр из адреса профиля (steamcommunity.com/profiles/7656119…). "
     "С ключом приложение найдёт профиль само; без ключа нужен SteamID."),
    ("Где используется",
     "Ключ нужен, чтобы читать твою библиотеку и профиль через официальный "
     "Steam Web API. Хранится только на этом компьютере в settings.json. "
     "Если библиотека недоступна (закрытые «Детали игры», нет сети), "
     "приложение покажет игры, найденные на дисках."),
    ("Что не рекомендуется",
     "Не показывай ключ никому и не публикуй его: по нему можно смотреть твою "
     "библиотеку и активность. Если ключ засветился — на той же странице Steam "
     "нажми Regenerate: старый ключ перестанет работать."),
]


def open_dialog(page, dlg):
    try:
        page.open(dlg)
    except Exception:
        page.dialog = dlg
        dlg.open = True
        try:
            page.update()
        except Exception:
            pass


def close_dialog(dlg):
    try:
        dlg.open = False
        dlg.update()
    except Exception:
        try:
            dlg.page.update()
        except Exception:
            pass


def open_info_dialog(page, title, body):
    dlg = ft.AlertDialog(
        modal=True,
        bgcolor=PAL["card"],
        title=ft.Text(title, size=18, weight=ft.FontWeight.BOLD,
                      color=PAL["text"]),
        content=ft.Text(body, size=14, color=PAL["text_sec"]),
        actions=[ft.TextButton(T("chat_close"),
                               on_click=lambda e: close_dialog(dlg))],
        actions_alignment=ft.MainAxisAlignment.END,
    )
    try:
        open_dialog(page, dlg)
    except Exception:
        pass


def _info_btn(tkey, bkey):
    return ft.IconButton(
        icon=ft.Icons.INFO_OUTLINED, icon_size=18,
        icon_color=PAL["text_sec"], tooltip=T(tkey),
        on_click=lambda ev: open_info_dialog(
            ev.page, T(tkey), T(bkey)))


def steam_key_valid(key):
    # настоящий ключ Steam — ровно 32 шестнадцатеричных символа
    return bool(re.fullmatch(r"[0-9A-Fa-f]{32}", (key or "").strip()))


def steam_input_kind(value):
    # одно поле принимает два формата: ключ (32 символа) или SteamID (17 цифр)
    value = (value or "").strip()
    if re.fullmatch(r"[0-9A-Fa-f]{32}", value):
        return "key"
    if re.fullmatch(r"\d{17}", value):
        return "steamid"
    return None


def detect_local_steamid():
    # читает config/loginusers.vdf: кто последний входил в Steam на этом ПК
    try:
        root = find_steam_root()
        if not root:
            return ""
        path = os.path.join(root, "config", "loginusers.vdf")
        if not os.path.exists(path):
            return ""
        text = open(path, encoding="utf-8", errors="ignore").read()
        best, best_time = "", -1
        for sid, body in re.findall(r'"(\d{17})"\s*\{([^}]*)\}', text):
            most = re.search(r'"MostRecent"\s+"(\d+)"', body)
            stamp = re.search(r'"Timestamp"\s+"(\d+)"', body)
            if most and most.group(1) == "1":
                return sid
            t = int(stamp.group(1)) if stamp else 0
            if t > best_time:
                best, best_time = sid, t
        return best
    except Exception:
        return ""


def fetch_profile_by_id(steamid):
    # профиль по SteamID без ключа: открытая страница steamcommunity (xml)
    try:
        url = f"https://steamcommunity.com/profiles/{steamid}?xml=1"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=TIMEOUT_SEC) as resp:
            text = resp.read().decode("utf-8", "ignore")
        name_m = re.search(r"<steamID><!\[CDATA\[(.*?)\]\]></steamID>", text)
        av_m = re.search(r"<avatarFull><!\[CDATA\[(.*?)\]\]></avatarFull>", text)
        name = name_m.group(1) if name_m else "Профиль Steam"
        avatar = av_m.group(1) if av_m else ""
        return name, avatar
    except Exception:
        return "Профиль Steam", ""


# служебные пакеты Steam, которые не являются играми
SERVICE_WORDS = ("steamworks", "redistributable", "directx", ".net", "physx",
                 "desktop video", "openal", "open al", "prerequisite",
                 "steam client", "bootstrapper", "webhelper", "steam runtime",
                 "proton", "eac", "easy anti-cheat", "battlEye")

def scan_installed_games():
    # резерв: игры, установленные на дисках (appmanifest_*.acf во всех
    # библиотеках Steam — из реестра, libraryfolders.vdf и Program Files)
    games, seen = list(), set()
    roots = list()
    root = find_steam_root()
    if root:
        roots.append(root)
    roots += [r"C:\Program Files (x86)\Steam", r"C:\Program Files\Steam"]
    libs = list()
    for root_dir in roots:
        vdf_path = os.path.join(root_dir, "steamapps", "libraryfolders.vdf")
        if os.path.exists(vdf_path):
            try:
                text = open(vdf_path, encoding="utf-8", errors="ignore").read()
                libs += re.findall(r'"path"\s+"([^"]+)"', text)
            except Exception:
                pass
        libs.append(root_dir)
    bs = chr(92)  # обратный слэш — так надёжнее для путей из VDF
    for lib in libs:
        steamapps = os.path.join(lib.replace(bs + bs, bs), "steamapps")
        if not os.path.isdir(steamapps):
            continue
        try:
            manifests = os.listdir(steamapps)
        except Exception:
            continue
        for fname in manifests:
            if not (fname.startswith("appmanifest_") and fname.endswith(".acf")):
                continue
            appid = fname.replace("appmanifest_", "").replace(".acf", "")
            if appid in seen:
                continue
            try:
                body = open(os.path.join(steamapps, fname),
                            encoding="utf-8", errors="ignore").read()
            except Exception:
                continue
            name_m = re.search(r'"name"\s+"([^"]+)"', body)
            name = name_m.group(1) if name_m else ""
            low = name.lower()
            if not name or any(w in low for w in SERVICE_WORDS):
                continue
            seen.add(appid)
            games.append({
                "appid": appid,
                "name": name,
                "logo": "https://cdn.cloudflare.steamstatic.com/steam/apps/"
                        f"{appid}/header.jpg",
                "small_icon": "",
                "hours": 0,
                "hours_text": "",
                "installed": True,
            })
    games.sort(key=lambda g: g["name"].lower())
    return games


def fetch_steam_profile(api_key, steamid):
    # проверяет ключ: тянет профиль по уже известному SteamID
    # возвращает (steamid, имя, аватар, "") либо (None, None, None, ошибка)
    try:
        url = ("https://api.steampowered.com/ISteamUser/GetPlayerSummaries/v2/"
               f"?key={api_key}&steamids={steamid}")
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=TIMEOUT_SEC) as resp:
            data = json.loads(resp.read())
        players = data.get("response", dict()).get("players", list())
        if not players:
            return None, None, None, "Профиль недоступен (приватный или не существует)."
        return (steamid, players[0].get("personaname", "Профиль Steam"),
                players[0].get("avatarfull", ""), "")
    except urllib.error.HTTPError as e:
        if e.code == 403:
            return None, None, None, "Ключ неверный или отозван (ошибка 403)."
        if e.code == 429:
            return None, None, None, "Слишком много запросов к Steam. Попробуй позже."
        return None, None, None, f"Steam ответил ошибкой HTTP {e.code}."
    except Exception:
        return None, None, None, "Нет соединения с сервером Steam."

def build_steam_gate(page, set_status):
    # Экран «Steam App»: ввод ключа, подтверждение и живой поиск профиля
    holder = {"view": None}
    state = {"busy": False}

    error_txt = ft.Text("", size=13, color="#FF7B7B",
                        text_align=ft.TextAlign.CENTER, visible=False)
    ring = ft.ProgressRing(width=22, height=22, stroke_width=3, visible=False,
                           color=PAL["accent"])
    timer_txt = ft.Text("", size=12, color=PAL["text_sec"])
    btn = ft.ElevatedButton("Подтвердить", width=200, height=44,
                            bgcolor=PAL["accent"], color=ft.Colors.WHITE)
    key_field = ft.TextField(
        label="Введите свой API токен Steam",
        hint_text="Ключ из 32 символов",
        width=340, text_align=ft.TextAlign.CENTER,
        border_color=ft.Colors.with_opacity(0.2, PAL["text"]),
        color=PAL["text"],
    )

    def info_text(title, body):
        return ft.Column([
            ft.Text(title, size=14, weight=ft.FontWeight.BOLD, color=PAL["text"]),
            ft.Text(body, size=12, color=PAL["text_sec"]),
        ], spacing=2)

    def open_info(e=None):
        dlg = ft.AlertDialog(
            modal=True,
            title=ft.Text("Где взять ключ Steam", weight=ft.FontWeight.BOLD),
            content=ft.Container(
                width=430,
                content=ft.Column([
                    info_text(title, body) for title, body in STEAM_KEY_HELP
                ], spacing=10, scroll=ft.ScrollMode.AUTO, height=380),
            ),
            actions=[ft.TextButton("Понятно", on_click=lambda e: close_dialog(dlg))],
            actions_alignment=ft.MainAxisAlignment.END,
        )
        open_dialog(page, dlg)

    info_btn = ft.IconButton(icon=ft.Icons.INFO_OUTLINE, icon_color=PAL["text_sec"],
                             tooltip="Где взять ключ и как им пользоваться",
                             on_click=open_info)

    card = ft.Container(
        width=470,
        bgcolor=PAL["card"],
        border_radius=16,
        padding=28,
        shadow=ft.BoxShadow(blur_radius=24,
                            color=ft.Colors.with_opacity(0.35, PAL["accent"]),
                            offset=ft.Offset(0, 6)),
        content=ft.Column([
            ft.Row([ft.Container(expand=True), info_btn]),   # значок «i» справа сверху
            ft.Text("Steam App", size=30, weight=ft.FontWeight.BOLD,
                    color=PAL["text"], text_align=ft.TextAlign.CENTER),
            ft.Container(height=6),
            key_field,
            ft.Container(height=4),
            error_txt,
            ft.Row([ring, timer_txt], alignment=ft.MainAxisAlignment.CENTER,
                   spacing=10),
            ft.Container(height=6),
            btn,
        ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=10),
    )

    root = ft.Container(content=card, expand=True, alignment=ft.alignment.center)
    holder["view"] = root

    def show_error(text):
        error_txt.value = text
        error_txt.visible = True
        ring.visible = False
        timer_txt.value = ""
        btn.disabled = False
        state["busy"] = False
        try:
            error_txt.update(); ring.update(); timer_txt.update(); btn.update()
        except Exception:
            pass

    def confirm(e=None):
        if state["busy"]:
            return
        value = (key_field.value or "").strip()
        kind = steam_input_kind(value)
        if kind is None:
            show_error("Введи ключ API Steam (32 символа: цифры и буквы A–F) "
                       "или свой SteamID (17 цифр из адреса твоего профиля).")
            return
        key = value if kind == "key" else ""
        state["busy"] = True
        btn.disabled = True
        error_txt.visible = False
        ring.visible = True
        try:
            error_txt.update(); ring.update(); btn.update()
        except Exception:
            pass

        def work():
            t0 = time.time()
            box = {"done": False, "data": None}

            def run():
                if key:
                    steamid = detect_local_steamid()
                    if not steamid:
                        box["data"] = (None, None, None,
                                       "Не нашёл профиль Steam на этом ПК. Введи "
                                       "свой SteamID — 17 цифр из адреса профиля "
                                       "(steamcommunity.com/profiles/7656119…).")
                    else:
                        box["data"] = fetch_steam_profile(key, steamid)
                else:
                    name, avatar = fetch_profile_by_id(value)
                    box["data"] = (value, name, avatar, "")
                box["done"] = True

            threading.Thread(target=run, daemon=True).start()

            # «живой» поиск: счётчик тикает от 3 до 10 секунд
            while not box["done"] and time.time() - t0 < STEAM_GATE_MAX_SEC:
                timer_txt.value = f"Ищу профиль… {time.time() - t0:.0f} с"
                try:
                    timer_txt.update()
                except Exception:
                    pass
                time.sleep(0.25)

            elapsed = time.time() - t0
            if not box["done"]:
                show_error("Поиск занял больше 10 секунд — проверь ключ и соединение.")
                return
            if elapsed < STEAM_GATE_MIN_SEC:
                time.sleep(STEAM_GATE_MIN_SEC - elapsed)   # минимум 3 секунды поиска

            steamid, name, avatar, err = box["data"]
            if err:
                show_error(err)
                return

            data = load_settings()
            data["steam"] = {"key": key, "steamid": steamid,
                             "name": name, "avatar": avatar}
            save_settings(data)
            set_status("API подтвержден!" if key else "Локальный профиль")
            ring.visible = False
            timer_txt.value = ""
            try:
                ring.update(); timer_txt.update()
            except Exception:
                pass
            # вживую меняем экран входа на библиотеку
            holder["view"].content = build_steam_library(page, set_status)
            try:
                holder["view"].update()
            except Exception:
                pass

        page.run_thread(work)

    btn.on_click = confirm
    key_field.on_submit = confirm
    return root


# ================= 4. ОБЩИЕ ВИДЖЕТЫ =================

def game_image(g, width, height):
    img = ft.Image(
        src=g["logo"],
        width=width,
        height=height,
        fit=ft.ImageFit.COVER,
        border_radius=8,
    )

    def on_error(e):
        if g.get("small_icon"):
            img.src = g["small_icon"]
            img.fit = ft.ImageFit.CONTAIN
            img.on_error = None
            try:
                img.update()
            except Exception:
                pass

    img.on_error = on_error
    return img


# ==== 4.1 УСТАНОВЩИК ИГР: диски, папка ContRolleR_downoload, прогресс ====
# Манифест установки — JSON со списком файлов игры, лежит на твоём
# controlleronline.ru. Как только адрес впишем, кнопка «Установить»
# качает файлы сама; пока адрес пуст — честно передаём установку Steam.
INSTALL_MANIFEST_URL = ""
INSTALL_DIR_NAME = "ContRolleR_downoload"
PAGE_HOLDER = {"page": None}

# ==== угловые уведомления о новых сообщениях ====
TAB_HOOK = {}                      # главное окно регистрирует здесь switch
PENDING_CHAT_OPEN = {"fid": None}  # чат, который надо открыть после прыжка на Друзей
POPUP_STATE = {"ctrl": None}       # текущая карточка уведомления
OPEN_CHAT_STATE = {"fid": None}    # чат, открытый прямо сейчас
import shutil




def show_message_popup(fid, text=""):
    """Угловая карточка о новом сообщении: аватар, ник, превью текста.
    Живёт 6 секунд и тает сама; клик по телу — вкладка Друзья
    и автооткрытие чата; крестик — просто закрыть."""
    page = PAGE_HOLDER.get("page")
    if page is None:
        return
    try:
        # чат с этим человеком уже открыт — не дёргаем пользователя
        if OPEN_CHAT_STATE.get("fid") == fid:
            return
        # старую карточку, если висит, — снимаем
        old = POPUP_STATE.get("ctrl")
        if old is not None:
            try:
                page.overlay.remove(old)
            except Exception:
                pass

        nick = friend_title(fid)
        prev = (text or "").strip().replace(chr(10), " ")
        if len(prev) > 64:
            prev = prev[:64] + "…"

        def _remove(e=None):
            try:
                if POPUP_STATE.get("ctrl") is card:
                    try:
                        page.overlay.remove(card)
                    except Exception:
                        pass
                    POPUP_STATE["ctrl"] = None
                    page.update()
            except Exception:
                pass

        def _go(e=None):
            _remove()
            PENDING_CHAT_OPEN["fid"] = fid
            sw = TAB_HOOK.get("switch")
            if sw:
                try:
                    sw("friends")
                except Exception:
                    pass

        card = ft.Container(
            content=ft.Row([
                ft.Container(
                    content=ft.Row([
                        friend_avatar_widget(fid, radius=18),
                        ft.Column([
                            ft.Text(nick, size=13, weight=ft.FontWeight.BOLD,
                                    color=PAL["text"], max_lines=1,
                                    overflow=ft.TextOverflow.ELLIPSIS),
                            ft.Text(prev, size=12, color=PAL["text_sec"],
                                    max_lines=2,
                                    overflow=ft.TextOverflow.ELLIPSIS),
                        ], spacing=2, expand=True),
                    ], spacing=10),
                    expand=True,
                    on_click=_go,
                ),
                ft.IconButton(ft.Icons.CLOSE, icon_size=14,
                              icon_color=PAL["text_sec"],
                              tooltip="Закрыть", on_click=_remove),
            ], spacing=4),
            bgcolor=PAL["card"],
            border=ft.border.all(1, PAL.get("border", PAL["card"])),
            border_radius=12,
            padding=10,
            width=300,
            right=20,
            top=20,
            shadow=ft.BoxShadow(
                blur_radius=18, spread_radius=0,
                color=ft.Colors.with_opacity(0.35, "#000000"),
                offset=ft.Offset(0, 4)),
        )
        page.overlay.append(card)
        POPUP_STATE["ctrl"] = card
        try:
            page.update()
        except Exception:
            pass

        def _fade():
            try:
                time.sleep(6)
                if POPUP_STATE.get("ctrl") is card:
                    card.opacity = 0
                    try:
                        page.update()
                    except Exception:
                        pass
                    time.sleep(0.3)
                    _remove()
            except Exception:
                pass

        threading.Thread(target=_fade, daemon=True).start()
    except Exception as ex:
        print("Уведомление: ошибка:", ex)


def list_windows_drives():
    """Все логические диски Windows со свободным местом в байтах.
    Вызовы ядра напрямую — без сторонних зависимостей."""
    out = []
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        buf = ctypes.create_unicode_buffer(2048)
        n = k32.GetLogicalDriveStringsW(2047, buf)
        if n:
            # ВАЖНО: .value обрезает список по первому нулевому символу,
            # поэтому читаем сырые байты целиком — так видны ВСЕ диски.
            raw = ctypes.string_at(ctypes.addressof(buf), int(n) * 2)
            for d in raw.decode("utf-16-le", errors="ignore").split("\x00"):
                if not d or not d.endswith("\\"):
                    continue
                try:
                    if k32.GetDriveTypeW(ctypes.c_wchar_p(d)) == 5:
                        continue  # CD/DVD-привод — игры туда не ставят
                except Exception:
                    pass
                free = ctypes.c_ulonglong(0)
                total = ctypes.c_ulonglong(0)
                if k32.GetDiskFreeSpaceExW(ctypes.c_wchar_p(d),
                                           ctypes.byref(free),
                                           ctypes.byref(total), None):
                    out.append({"path": d, "free": free.value})
    except Exception:
        pass
    if not out:
        for d in ("C:\\", "D:\\"):
            if os.path.isdir(d):
                out.append({"path": d, "free": 0})
    return out


def _fmt_size(n):
    n = float(n)
    for unit in ("Б", "КБ", "МБ", "ГБ"):
        if n < 1024 or unit == "ГБ":
            return f"{int(n)} Б" if unit == "Б" else f"{n:.1f} {unit}"
        n /= 1024


def _fmt_eta(sec):
    sec = int(sec)
    if sec <= 0:
        return ""
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h} ч {m} мин"
    if m:
        return f"{m} мин {s} с"
    return f"{s} с"


def _safe_name(name):
    keep = "".join(ch if (ch.isalnum() or ch in " ._-()") else "_"
                   for ch in str(name))
    return (keep.strip()[:60] or "game").strip(" .")


def _install_start(page, game_name, appid, drive):
    """Папка на выбранном диске + панель прогресса + загрузка в фоне."""
    urls = []
    if INSTALL_MANIFEST_URL:
        try:
            url = INSTALL_MANIFEST_URL.replace("{appid}", str(appid))
            with urllib.request.urlopen(url, timeout=15) as r:
                data = json.loads(r.read().decode("utf-8"))
            urls = [f for f in data.get("files", []) if f.get("url")]
        except Exception as ex:
            print("Манифест установки недоступен:", ex)
    if not urls:
        webbrowser.open(f"steam://install/{appid}")
        return

    total = sum(int(f.get("size", 0)) for f in urls) or 1
    if drive.get("free") and total > drive["free"]:
        err = ft.AlertDialog(
            modal=True, title=ft.Text("Недостаточно места"),
            content=ft.Text(f"Нужно {_fmt_size(total)}, а на {drive['path']} "
                            f"свободно {_fmt_size(drive['free'])}."),
            actions=[ft.TextButton("Понятно",
                                   on_click=lambda e: close_dialog(err))])
        open_dialog(page, err)
        return

    target = os.path.join(drive["path"], INSTALL_DIR_NAME,
                          _safe_name(game_name))
    st = {"cancel": False, "pct": 0.0, "label": "Подготовка…",
          "speed": "", "eta": ""}
    progress = ft.ProgressBar(width=330, value=0, color="#9D7BFF",
                              bgcolor=ft.Colors.with_opacity(0.18, "#FFFFFF"))
    lbl = ft.Text("Подготовка…", size=11, color="#CFC7FF")
    stat = ft.Text("", size=11, color="#9A90C0")

    def refresh():
        progress.value = st["pct"]
        lbl.value = st["label"]
        stat.value = st["speed"] + (f"  ·  {st['eta']}" if st["eta"] else "")
        try:
            progress.update()
            lbl.update()
            stat.update()
        except Exception:
            pass

    panel = ft.Container(
        content=ft.Column([
            ft.Text(f"Установка: {game_name}", size=13,
                    weight=ft.FontWeight.BOLD, color=ft.Colors.WHITE),
            progress, lbl, stat,
            ft.Row([ft.ElevatedButton(
                "Отменить", bgcolor="#5B2A44", color=ft.Colors.WHITE,
                on_click=lambda e: st.__setitem__("cancel", True))],
                alignment=ft.MainAxisAlignment.END),
        ], spacing=6, tight=True),
        bgcolor=ft.Colors.with_opacity(0.93, "#171126"),
        border_radius=14, padding=14, right=20, bottom=20, width=380,
    )

    def remove_panel():
        try:
            page.overlay.remove(panel)
            page.update()
        except Exception:
            pass

    def cleanup():
        shutil.rmtree(target, ignore_errors=True)

    def worker():
        done = 0
        try:
            os.makedirs(target, exist_ok=True)
        except Exception as ex:
            st["label"] = f"Нет доступа к {drive['path']}: {ex}"
            refresh()
            return
        for i, f in enumerate(urls):
            if st["cancel"]:
                break
            rel = str(f.get("path") or os.path.basename(str(f.get("url", "file.bin"))))
            rel = rel.replace("\\", "/").lstrip("/").replace("..", "_")
            dst = os.path.join(target, rel)
            try:
                os.makedirs(os.path.dirname(dst) or target, exist_ok=True)
            except Exception:
                pass
            st["label"] = f"Файл {i + 1} из {len(urls)}: {os.path.basename(rel)}"
            refresh()
            try:
                req = urllib.request.Request(
                    f["url"], headers={"User-Agent": "ContRolleR/" + APP_VERSION})
                with urllib.request.urlopen(req, timeout=30) as r, \
                        open(dst, "wb") as w:
                    lt, lb, sp = time.time(), 0, 0.0
                    while True:
                        if st["cancel"]:
                            break
                        chunk = r.read(65536)
                        if not chunk:
                            break
                        w.write(chunk)
                        done += len(chunk)
                        lb += len(chunk)
                        now = time.time()
                        if now - lt >= 0.4:
                            sp = lb / max(now - lt, 0.001)
                            lt, lb = now, 0
                            st["pct"] = done / total
                            st["speed"] = f"{_fmt_size(sp)}/с"
                            st["eta"] = _fmt_eta((total - done) / sp) if sp else ""
                            refresh()
            except Exception as ex:
                st["label"] = f"Ошибка загрузки: {ex}"
                st["speed"] = st["eta"] = ""
                refresh()
                time.sleep(2.5)
                cleanup()
                remove_panel()
                return
        if st["cancel"]:
            cleanup()
            remove_panel()
            return
        st["pct"] = 1.0
        st["label"] = f"Готово! Файлы в {target}"
        st["speed"] = st["eta"] = ""
        refresh()
        time.sleep(4)
        remove_panel()
        try:
            os.startfile(target)
        except Exception:
            pass

    page.overlay.append(panel)
    try:
        page.update()
    except Exception:
        pass
    threading.Thread(target=worker, daemon=True).start()


def install_game_flow(game_name, appid):
    """Диалог выбора диска, затем установка с прогрессом."""
    page = PAGE_HOLDER.get("page")
    if page is None:
        webbrowser.open(f"steam://install/{appid}")
        return
    drives = list_windows_drives()
    if not drives:
        webbrowser.open(f"steam://install/{appid}")
        return
    holder = {"dlg": None}

    def pick(drive):
        close_dialog(holder["dlg"])
        _install_start(page, game_name, appid, drive)

    buttons = [ft.ElevatedButton(
        f"{d['path']}   —   " +
        (_fmt_size(d['free']) if d.get('free')
         else "свободное место неизвестно"),
        width=340, on_click=lambda e, dd=d: pick(dd))
        for d in drives]
    holder["dlg"] = ft.AlertDialog(
        modal=True,
        title=ft.Text(f"Куда установить «{game_name}»?",
                      weight=ft.FontWeight.BOLD, size=16),
        content=ft.Container(width=380,
                             content=ft.Column(buttons, spacing=8, tight=True)),
        actions=[ft.TextButton("Отмена",
                               on_click=lambda e: close_dialog(holder["dlg"]))],
        actions_alignment=ft.MainAxisAlignment.END,
    )
    open_dialog(page, holder["dlg"])


def action_button(g, big=False):
    if g["installed"]:
        return ft.ElevatedButton(
            "Запустить",
            height=40 if big else 28,
            bgcolor=PAL["ok"],
            color=ft.Colors.WHITE,
            on_click=lambda e, a=g["appid"]: webbrowser.open(f"steam://rungameid/{a}"),
        )
    return ft.ElevatedButton(
        "Установить",
        height=40 if big else 28,
        bgcolor=PAL["accent_dim"],
        color=ft.Colors.WHITE,
        on_click=lambda e, a=g["appid"], n=g.get("name", "игра"): install_game_flow(n, a),
    )


# --- Проверка сети Valve для кнопки «Повторить» ---

def valve_network_check():
    """Быстрая проверка сети Valve: три запроса напрямую к серверам Steam,
    суммарно 3-5 секунд. Возвращает вердикт:
      'bad'  — серверы отвечают с ошибками/очень медленно (высокая активность);
      'ok'   — отвечают нормально или с лёгкой нестабильностью;
      'none' — не отвечают вовсе."""
    probes = [
        ("https://api.steampowered.com/ISteamWebAPIUtil/GetServerInfo/v1/", 4.0),
        ("https://store.steampowered.com/api/appdetails?appids=730", 4.0),
        ("https://steamcommunity.com/", 4.0),
    ]
    ok, slow, dead = 0, 0, 0
    for url, tmo in probes:
        t0 = time.time()
        try:
            req = urllib.request.Request(
                url, headers={"User-Agent": "ContRolleR/" + APP_VERSION})
            with urllib.request.urlopen(req, timeout=tmo) as r:
                r.read(256)
            dt = time.time() - t0
            if dt > 2.5:
                slow += 1
            else:
                ok += 1
        except urllib.error.HTTPError:
            # сервер жив и дал ответ (даже 4xx) — сеть до Valve работает
            dt = time.time() - t0
            if dt > 2.5:
                slow += 1
            else:
                ok += 1
        except Exception:
            dead += 1
    if dead >= 2:
        return "none"
    if dead >= 1 or slow >= 2:
        return "bad"
    return "ok"


# ================= 5. ВКЛАДКА STEAM =================

def build_steam_library(page, set_status, saved=None):
    saved = saved or load_settings().get("steam") or {}
    games = list()
    loaded = threading.Event()
    load_error = {"text": ""}
    detail_open = {"game": None}
    sort_mode = {"value": "hours"}

    content = ft.Container(expand=True)

    def refresh():
        try:
            content.update()
        except Exception:
            pass

    def sorted_games():
        if sort_mode["value"] == "az":
            return sorted(games, key=lambda g: g["name"].lower())
        if sort_mode["value"] == "za":
            return sorted(games, key=lambda g: g["name"].lower(), reverse=True)
        return sorted(games, key=lambda g: (-g["hours"], g["name"].lower()))

    def apply_glow(t, on):
        t.shadow = ft.BoxShadow(
            spread_radius=1 if on else 0,
            blur_radius=25 if on else 8,
            color=ft.Colors.with_opacity(0.6, PAL["accent"]) if on
            else ft.Colors.with_opacity(0.2, PAL["accent"]),
            offset=ft.Offset(0, 4),
        )
        t.scale = 1.05 if on else 1.0
        try:
            t.update()
        except Exception:
            pass

    def game_tile(g):
        tile = ft.Container(
            content=ft.Column(
                [
                    game_image(g, 140, 66),
                    ft.Text(g["name"], size=12, color=PAL["text"],
                            max_lines=1, overflow=ft.TextOverflow.ELLIPSIS,
                            text_align=ft.TextAlign.CENTER),
                    ft.Text(g["hours_text"], size=10, color=PAL["text_sec"],
                            text_align=ft.TextAlign.CENTER),
                ],
                spacing=4,
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            padding=8,
            border_radius=12,
            bgcolor=PAL["card"],
            shadow=ft.BoxShadow(blur_radius=8,
                                color=ft.Colors.with_opacity(0.2, PAL["accent"]),
                                offset=ft.Offset(0, 3)),
            animate_scale=ft.Animation(150, ft.AnimationCurve.EASE_OUT),
            tooltip="Нажми, чтобы открыть карточку игры",
        )
        tile.on_hover = lambda e: apply_glow(tile, e.data == "true")
        tile.on_click = lambda e, gg=g: open_detail(gg)
        return tile

    def open_detail(g):
        detail_open["game"] = g
        render()
        refresh()

    def back_to_library():
        detail_open["game"] = None
        render()
        refresh()

    def detail_widget(g):
        return ft.Column(
            [
                ft.Row(
                    [ft.TextButton("← Назад", icon=ft.Icons.ARROW_BACK,
                                   icon_color=PAL["text_sec"],
                                   on_click=lambda e: back_to_library())],
                    alignment=ft.MainAxisAlignment.START,
                ),
                ft.Container(
                    content=ft.Row(
                        [
                            game_image(g, 320, 150),
                            ft.Column(
                                [
                                    ft.Text(g["name"], size=26, weight=ft.FontWeight.BOLD,
                                            color=PAL["text"], max_lines=2,
                                            overflow=ft.TextOverflow.ELLIPSIS),
                                    ft.Text(f"Наиграно: {g['hours_text']}",
                                            size=14, color=PAL["text_sec"]),
                                    ft.Container(width=10),
                                    ft.Row(
                                        [
                                            action_button(g, big=True),
                                            ft.OutlinedButton(
                                                "Страница в Steam",
                                                icon=ft.Icons.OPEN_IN_NEW,
                                                on_click=lambda e, a=g["appid"]:
                                                    webbrowser.open(
                                                        f"https://store.steampowered.com/app/{a}"),
                                            ),
                                        ],
                                        spacing=10,
                                    ),
                                ],
                                spacing=8,
                            ),
                        ],
                        spacing=24,
                    ),
                    bgcolor=PAL["card"],
                    padding=20,
                    border_radius=14,
                    shadow=ft.BoxShadow(blur_radius=20,
                                        color=ft.Colors.with_opacity(0.3, PAL["accent"]),
                                        offset=ft.Offset(0, 6)),
                ),
            ],
            spacing=16,
        )

    def library_widget():
        sugg_row = ft.Row(spacing=16)

        def set_suggestion(g):
            sugg_row.controls = [
                game_image(g, 220, 100),
                ft.Column(
                    [
                        ft.Text("Случайная игра:", size=12, color=PAL["text_sec"]),
                        ft.Text(g["name"], size=22, weight=ft.FontWeight.BOLD,
                                color=PAL["text"]),
                        ft.Text(f"Наиграно: {g['hours_text']}", size=13, color=PAL["text_sec"]),
                        ft.Row(
                            [action_button(g, big=True),
                             ft.TextButton("Другая", icon=ft.Icons.CASINO,
                                           on_click=reroll)],
                            spacing=8,
                        ),
                    ],
                    spacing=6,
                ),
            ]
            if sugg_row.page:
                sugg_row.update()

        def reroll(e=None):
            if games:
                set_suggestion(random.choice(games))

        if games:
            set_suggestion(random.choice(games))

        def _dd_opt(k, t):
            try:
                return ft.dropdown.Option(k, t)
            except Exception:
                return ft.DropdownOption(k, t)

        sort_dd = ft.Dropdown(
            width=230,
            value=sort_mode["value"],
            border_color=ft.Colors.with_opacity(0.2, PAL["text"]),
            text_size=13,
            options=[_dd_opt("hours", "Сначала больше часов"),
                     _dd_opt("az", "А – Я"),
                     _dd_opt("za", "Я – А")],
            on_change=lambda e: (sort_mode.update({"value": e.control.value}),
                                 render(), refresh()),
        )

        count_text = ft.Text(
            f"Игр: {len(games)} · Установлено: {sum(1 for g in games if g['installed'])}",
            size=12, color=PAL["text_sec"],
        )

        grid = ft.GridView(expand=True, max_extent=180,
                           child_aspect_ratio=0.75, spacing=8, run_spacing=8)
        for g in sorted_games():
            grid.controls.append(game_tile(g))

        return ft.Column(
            [
                steam_profile_banner(saved),
                ft.Container(content=sugg_row, bgcolor=PAL["card"], padding=16,
                             border_radius=14,
                             shadow=ft.BoxShadow(blur_radius=16,
                                                 color=ft.Colors.with_opacity(0.25, PAL["accent"]),
                                                 offset=ft.Offset(0, 4))),
                ft.Row([count_text, ft.Container(expand=True), sort_dd]),
                ft.Container(content=grid, expand=True),
            ],
            expand=True,
            spacing=12,
        )

    def swap_to_gate():
        # ключ отозван/неверный — возвращаемся к экрану входа «Steam App»
        data = load_settings()
        data.pop("steam", None)
        save_settings(data)
        games.clear()
        load_error["text"] = ""
        detail_open["game"] = None
        content.content = build_steam_gate(page, set_status)
        refresh()

    retry_status = {"text": ""}

    def retry_click(e=None):
        """«Повторить»: сначала быстрая проверка сети Valve напрямую
        (3-5 секунд), затем вердикт и, если сеть жива, новая загрузка."""
        def work():
            retry_status["text"] = "Проверяю связь с Valve…"
            try:
                render()
            except Exception:
                pass
            verdict = valve_network_check()
            if verdict == "bad":
                retry_status["text"] = ("Упс...похоже у Steam некоторые "
                                        "проблемы в базе...загрузите позже :D")
                try:
                    render()
                except Exception:
                    pass
                return
            retry_status["text"] = ("Пробую загрузиться ещё раз.... :0"
                                    if verdict == "ok"
                                    else "Сейчас пробьёмся! }:)")
            try:
                render()
            except Exception:
                pass
            time.sleep(0.8)
            load_error["text"] = ""
            loaded.clear()
            threading.Thread(target=start_load, daemon=True).start()
            try:
                render()
            except Exception:
                pass
        threading.Thread(target=work, daemon=True).start()

    def render():
        try:
            render_inner()
            try:
                content.update()
            except Exception:
                pass
        except Exception as ex:
            content.content = ft.Column(
                [ft.Icon(ft.Icons.ERROR_OUTLINE, size=48, color="#FF7B7B"),
                 ft.Text("Ошибка отрисовки библиотеки", size=18,
                         weight=ft.FontWeight.BOLD, color=PAL["text"]),
                 ft.Text(f"{type(ex).__name__}: {ex}", size=12,
                         color=PAL["text_sec"], text_align=ft.TextAlign.CENTER,
                         width=480)],
                alignment=ft.MainAxisAlignment.CENTER,
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                expand=True,
            )
            try:
                content.update()
            except Exception:
                pass

    def render_inner():
        if not loaded.is_set():
            content.content = ft.Column(
                [ft.ProgressRing(),
                 ft.Text("Загружаю библиотеку Steam…", size=15, color=PAL["text_sec"])],
                alignment=ft.MainAxisAlignment.CENTER,
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                expand=True,
            )
        elif detail_open["game"] is not None:
            content.content = detail_widget(detail_open["game"])
        elif games:
            content.content = library_widget()
        elif load_error["text"]:
            key_issue = any(s in load_error["text"] for s in ("403", "ключ", "Ключ"))
            content.content = ft.Column(
                [
                    ft.Icon(ft.Icons.CLOUD_OFF, size=48, color=PAL["text_sec"]),
                    ft.Text("Ошибка загрузки", size=20, weight=ft.FontWeight.BOLD,
                            color=PAL["text"]),
                    ft.Text(load_error["text"], size=14, color=PAL["text_sec"],
                            text_align=ft.TextAlign.CENTER, width=420),
                    ft.Text(retry_status["text"], size=13, color=PAL["text"],
                            text_align=ft.TextAlign.CENTER, width=420),
                    ft.Container(height=10),
                    ft.ElevatedButton("Повторить", icon=ft.Icons.REFRESH,
                                      bgcolor=PAL["accent_dim"], color=ft.Colors.WHITE,
                                      on_click=retry_click),
                ]
                + ([ft.TextButton("Ввести ключ заново", icon=ft.Icons.KEY,
                                  on_click=lambda e: swap_to_gate())]
                   if key_issue else []),
                alignment=ft.MainAxisAlignment.CENTER,
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                expand=True,
            )
        else:
            content.content = ft.Column(
                [ft.Icon(ft.Icons.GAME, size=48, color=PAL["text_sec"]),
                 ft.Text("Библиотека пуста", size=18, color=PAL["text"])],
                alignment=ft.MainAxisAlignment.CENTER,
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                expand=True,
            )

    def start_load():
        def report(attempt, total):
            # живой статус, пока Steam не отвечает: видно, что поиск идёт
            set_status(f"Steam: загрузка… попытка {attempt} из {total}")

        try:
            result, err = load_games(saved.get("key", ""), saved.get("steamid", ""),
                                     progress=report)
        except Exception as ex:
            result, err = list(), f"Внутренняя ошибка: {type(ex).__name__}: {ex}"
        games.clear()
        games.extend(result)
        load_error["text"] = err
        loaded.set()
        if result:
            set_status(f"Библиотека загружена: {len(result)} игр")
        elif err:
            set_status(f"Steam: {err}")
        render()
        refresh()

    render()

    def watchdog():
        if loaded.is_set():
            return
        load_error["text"] = (load_error["text"] or
                              "Steam не ответил вовремя. Нажми «Повторить».")
        loaded.set()
        set_status("Steam: время ожидания истекло")
        render()
        refresh()

    guard = threading.Timer(60.0, watchdog)
    guard.daemon = True
    guard.start()

    threading.Thread(target=start_load, daemon=True).start()

    return ft.Container(content=content, expand=True)


# ================= 5.1. ВХОД В ВКЛАДКУ STEAM =================

def build_steam_view(page, set_status):
    # Входная точка вкладки: без ключа — экран входа, с ключом — библиотека
    saved = load_settings().get("steam") or {}
    if not saved.get("key") and not saved.get("steamid"):
        return build_steam_gate(page, set_status)
    return build_steam_library(page, set_status, saved)


def steam_profile_banner(saved):
    # Полоска профиля: аватар, ник, ID и зелёная метка «API подтвержден!»
    avatar = (saved.get("avatar") or "").strip()
    name = saved.get("name") or "Локальный профиль"
    if avatar:
        av = ft.Image(src=avatar, width=52, height=52,
                      fit=ft.ImageFit.COVER, border_radius=26)
    else:
        av = ft.CircleAvatar(
            content=ft.Text(name[:1].upper(), color=ft.Colors.WHITE), radius=26)
    return ft.Container(
        content=ft.Row([
            av,
            ft.Column([
                ft.Text(name, size=16, weight=ft.FontWeight.BOLD, color=PAL["text"]),
                ft.Text(f"ID: {saved.get('steamid', '')}", size=12,
                        color=PAL["text_sec"], selectable=True),
            ], spacing=2),
            ft.Container(expand=True),
            ft.Container(
                content=ft.Text("API подтвержден!" if saved.get("key")
                                else "Локальный профиль", size=13,
                                weight=ft.FontWeight.W_600, color=ft.Colors.WHITE),
                bgcolor=PAL["ok"],
                padding=ft.padding.symmetric(8, 14),
                border_radius=20,
            ),
        ], spacing=14),
        bgcolor=PAL["card"],
        padding=14,
        border_radius=14,
        shadow=ft.BoxShadow(blur_radius=14,
                            color=ft.Colors.with_opacity(0.25, PAL["accent"]),
                            offset=ft.Offset(0, 4)),
    )


# ================= 6. ВКЛАДКА МУЗЫКА =================
#
# Как это работает (без API-ключей!):
#   Windows сама знает, что играет в ЛЮБОМ плеере — включая нативный
#   клиент Яндекс Музыки — через системный медиа-интерфейс.
#   Читаем оттуда название трека, исполнителя и статус,
#   и через него же управляем: плей/пауза, вперёд, назад.
#   Для этого нужен пакет winsdk:  pip install winsdk
#   Если пакет не установлен — вкладка подскажет и всё равно откроет плеер.

def build_music_view(page):
    try:
        from winsdk.windows.media.control import (
            GlobalSystemMediaTransportControlsSessionManager as MediaManager,
        )
        HAS_WINSDK = True
    except ImportError:
        HAS_WINSDK = False

    title_txt = ft.Text("—", size=22, weight=ft.FontWeight.BOLD,
                        color=PAL["text"], text_align=ft.TextAlign.CENTER)
    artist_txt = ft.Text("", size=15, color=PAL["text_sec"],
                         text_align=ft.TextAlign.CENTER)
    status_txt = ft.Text("" if HAS_WINSDK else "Пакет winsdk не установлен — трек не виден",
                         size=12, color=PAL["text_sec"])

    cover_holder = {"src": ""}          # base64 обложки текущего трека
    live = {"pos": 0.0, "pos_at": 0.0, "dur": 0.0, "playing": False}
    drag = {"active": False, "value": 0.0}   # пользователь тянет ползунок

    def cover_widget():
        # обложка: фото трека из системного медиа-интерфейса, иначе нота
        if cover_holder.get("src"):
            try:
                return ft.Image(src_base64=cover_holder["src"],
                                width=96, height=96, fit=ft.ImageFit.COVER,
                                border_radius=14)
            except Exception:
                pass
        return ft.Icon(ft.Icons.MUSIC_NOTE, size=44, color=PAL["accent"])

    cover_box = ft.Container(content=cover_widget())
    remain_txt = ft.Text("", size=13, color=PAL["text_sec"],
                         text_align=ft.TextAlign.CENTER)
    track_slider = ft.Slider(min=0, max=1.0, value=0, width=340,
                             active_color=PAL["accent"],
                             inactive_color=ft.Colors.with_opacity(0.2, PAL["accent"]))

    def fmt_mmss(sec):
        m, s = divmod(max(0, int(sec)), 60)
        return f"{m}:{s:02d}"

    def shown_pos():
        # живая позиция: пока плеер играет, часы идут сами между опросами,
        # даже если медиа-сессия отдаёт одни и те же значения
        if live["playing"] and live["pos_at"]:
            if live["dur"]:
                return min(live["dur"],
                           live["pos"] + (time.time() - live["pos_at"]))
            return live["pos"]
        return live["pos"]

    def refresh_time():
        dur = live["dur"]
        if dur > 0:
            shown = drag["value"] if drag["active"] else shown_pos()
            if drag["active"]:
                remain_txt.value = (f"Выбран момент: {fmt_mmss(shown)} "
                                    f"из {fmt_mmss(dur)}")
            else:
                left = max(0.0, dur - shown)
                m, sec = divmod(int(left), 60)
                remain_txt.value = f"Осталось: {m} мин {sec:02d} сек"
            track_slider.value = min(1.0, shown / dur)
        else:
            remain_txt.value = ""
            track_slider.value = 0

    def get_current():
        """Спрашивает у Windows, что играет. Работает синхронно через run_sync."""
        import asyncio
        loop = asyncio.new_event_loop()
        try:
            return loop.run_until_complete(_async_current())
        except Exception:
            return None
        finally:
            loop.close()

    async def _async_current():
        mgr = await MediaManager.request_async()
        sessions = mgr.get_sessions()
        if not sessions:
            return None
        # берём самую свежую сессию (последний запущенный плеер)
        s = sessions[sessions.size - 1]
        info = await s.try_get_media_properties_async()
        # обложка трека: миниатюра читается в байты -> base64
        thumb_b64 = ""
        try:
            stream = await info.thumbnail.open_read_async()
            from winsdk.windows.storage.streams import Buffer
            size = stream.size
            buf = Buffer(size)
            await stream.read_async(buf, size, 0)  # 0 = InputStreamOptions.NONE
            thumb_b64 = base64.b64encode(bytes(buf)).decode()
        except Exception:
            thumb_b64 = ""
        # позиция и длительность трека — для баннера времени
        pos, dur = 0.0, 0.0
        try:
            tl = s.get_timeline_properties()
            pos = tl.position.total_seconds()
            dur = tl.end_time.total_seconds()
        except Exception:
            try:
                tl = await s.get_timeline_properties_async()
                pos = tl.position.total_seconds()
                dur = tl.end_time.total_seconds()
            except Exception:
                pass
        return {
            "title": info.title,
            "artist": info.artist,
            "playing": s.get_playback_info().playback_status == 4,  # 4 = PLAYING
            "session": s,
            "cover": thumb_b64,
            "pos": pos,
            "dur": dur,
        }

    def update_labels():
        try:
            cur = get_current()
        except Exception:
            cur = None
        if cur is not None:
            new_pos = float(cur.get("pos", 0.0) or 0.0)
            playing = bool(cur.get("playing"))
            # якорь времени переставляем, только если позиция реально
            # изменилась или сменился статус — иначе часы идут сами
            if (new_pos != live["pos"]) or (playing != live["playing"]) \
                    or live["pos_at"] == 0:
                live["pos"], live["pos_at"] = new_pos, time.time()
            live["playing"] = playing
            live["dur"] = float(cur.get("dur", 0.0) or 0.0)
            title_txt.value = cur.get("title") or "—"
            artist_txt.value = cur.get("artist") or ""
            play_icon["name"] = "pause" if playing else "play"
            play_btn.icon = ft.Icons.PAUSE if playing else ft.Icons.PLAY_ARROW
            # обложка обновляется, только когда поменялась — без лишних миганий
            if cur.get("cover") and cur["cover"] != cover_holder.get("src"):
                cover_holder["src"] = cur["cover"]
                cover_box.content = cover_widget()
        elif not title_txt.value or title_txt.value == "—":
            title_txt.value = "Ничего не играет"
            artist_txt.value = "Запусти любой плеер — и трек появится здесь"
        refresh_time()
        try:
            title_txt.update()
            artist_txt.update()
            play_btn.update()
            cover_box.update()
            remain_txt.update()
            track_slider.update()
        except Exception:
            pass

    def send_media(kind):
        cur = get_current()
        if cur is None:
            return
        s = cur["session"]
        import asyncio
        loop = asyncio.new_event_loop()
        try:
            if kind == "play":
                # сама сессия выбирает: если играет — пауза, если стоит — плей
                if cur["playing"]:
                    loop.run_until_complete(s.try_pause_async())
                else:
                    loop.run_until_complete(s.try_play_async())
            elif kind == "next":
                loop.run_until_complete(s.try_skip_next_async())
            elif kind == "prev":
                loop.run_until_complete(s.try_skip_previous_async())
        except Exception as e:
            status_txt.value = f"Не получилось: {e}"
        finally:
            loop.close()
        time.sleep(0.4)
        update_labels()
        try:
            status_txt.update()
        except Exception:
            pass

    prev_btn = ft.IconButton(ft.Icons.SKIP_PREVIOUS,
                             icon_color=PAL["text"], icon_size=26,
                             tooltip="Предыдущий трек")
    next_btn = ft.IconButton(ft.Icons.SKIP_NEXT,
                             icon_color=PAL["text"], icon_size=26,
                             tooltip="Следующий трек")
    play_btn = ft.IconButton(ft.Icons.PLAY_ARROW, icon_color="#FFFFFF",
                             bgcolor=PAL["accent"], icon_size=30,
                             width=56, height=56, tooltip="Плей/пауза")
    play_icon = {"name": "play"}

    play_btn.on_click = lambda e: send_media("play")
    next_btn.on_click = lambda e: send_media("next")
    prev_btn.on_click = lambda e: send_media("prev")

    def media_btn_hover(btn):
        def on_hover(e):
            btn.scale = 1.15 if e.data == "true" else 1.0
            try:
                btn.update()
            except Exception:
                pass
        return on_hover

    for b in (play_btn, prev_btn, next_btn):
        b.on_hover = media_btn_hover(b)

    def slider_drag(e):
        # тянем ползунок — баннер показывает выбранный момент
        drag["active"] = True
        drag["value"] = float(track_slider.value or 0) * live["dur"]
        refresh_time()
        try:
            remain_txt.update()
        except Exception:
            pass

    def slider_drop(e):
        # отпустили — возвращаемся к реальной позиции: Windows не даёт
        # стороннему окну выставлять позицию в чужом плеере
        drag["active"] = False
        refresh_time()
        try:
            remain_txt.update()
        except Exception:
            pass

    track_slider.on_change = slider_drag
    track_slider.on_change_end = slider_drop

    def info_dlg(e=None):
        dlg = ft.AlertDialog(
            modal=True,
            title=ft.Text("Как работает «Музыка»", size=17,
                          weight=ft.FontWeight.BOLD, color=PAL["text"]),
            content=ft.Container(
                ft.Text(
                    "Приложение читает сведения о треке у системного "
                    "медиа-интерфейса Windows. Он один на все программы: "
                    "Яндекс Музыка, Chrome, Firefox и даже игры — вкладка "
                    "видит всё, что играет сейчас.\n\n"
                    "Ползунок можно тянуть: баннер покажет выбранный момент, "
                    "а после отпускания вернётся к реальной позиции — "
                    "Windows не разрешает сторонним окнам перематывать чужой "
                    "плеер, это ограничение самой системы.",
                    size=13, color=PAL["text"]),
                width=380),
            actions=[ft.TextButton("Понятно",
                                   on_click=lambda e: close_dialog(dlg))],
        )
        open_dialog(page, dlg)

    # фоновая петля: раз в секунду обновляем «что играет».
    # Каждая итерация в страховке — один сбой не убивает поток,
    # и время не застывает навсегда.
    def poll_loop():
        while True:
            time.sleep(1)
            if not HAS_WINSDK:
                continue
            try:
                update_labels()
            except Exception:
                pass

    threading.Thread(target=poll_loop, daemon=True).start()
    if HAS_WINSDK:
        try:
            update_labels()
        except Exception:
            pass

    return ft.Column(
        [
            ft.Row(
                [ft.Text("Музыка", size=26, weight=ft.FontWeight.BOLD,
                         color=PAL["text"]),
                 ft.IconButton(ft.Icons.INFO_OUTLINE, tooltip="Как это работает",
                               icon_color=PAL["text_sec"], on_click=info_dlg)],
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            ),
            # --- карточка текущего трека ---
            ft.Container(
                content=ft.Column(
                    [
                        cover_box,
                        title_txt,
                        artist_txt,
                        track_slider,
                        remain_txt,
                        ft.Row(
                            [prev_btn, play_btn, next_btn],
                            alignment=ft.MainAxisAlignment.CENTER,
                            spacing=8,
                        ),
                    ],
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    spacing=8,
                ),
                bgcolor=PAL["card"],
                padding=24,
                border_radius=16,
                shadow=ft.BoxShadow(blur_radius=18,
                                    color=ft.Colors.with_opacity(0.25, PAL["accent"]),
                                    offset=ft.Offset(0, 5)),
            ),
            status_txt,
        ],
        spacing=14,
        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
    )


# ================= 7. НАСТРОЙКИ (шестерёнка) =================

def build_settings_view(page, current_theme, on_pick, on_lang_applied=None, open_tab=None):
    swatches = {
        "dark": ["#0A0A0A", "#14101F", "#1E1A2E"],
        "light": ["#F4F4FA", "#E8E6F4", "#E2DEF0"],
        "purple": ["#1A0F2E", "#2E1A3F", "#3E2260"],
        "rgb": ["#0A0A1A", "#2E1050", "#121A52", "#5E1026"],
        "rgb_fire": ["#1A0606", "#6E160A", "#B43C12", "#5A0C1A"],
        "rgb_ice": ["#061020", "#104678", "#3C8CB4"],
        "rgb_emerald": ["#04140C", "#0E5A34", "#1E9E5A", "#0A3C28"],
        "rgb_sunset": ["#1E0A1E", "#781E3C", "#DC5028", "#F08C3C"],
        "rgb_aurora": ["#061218", "#0A5046", "#14967A", "#285AA0"],
    }

    def theme_card(key):
        p = PALETTES[key]
        selected = current_theme == key
        return ft.Container(
            content=ft.Row(
                [
                    ft.Container(
                        width=60, height=40, border_radius=10,
                        gradient=ft.LinearGradient(
                            colors=swatches[key],
                            begin=ft.alignment.top_left,
                            end=ft.alignment.bottom_right,
                        ),
                        border=ft.border.all(2, PAL["accent"]) if selected else None,
                    ),
                    ft.Column(
                        [
                            ft.Text(p["name"], size=16, weight=ft.FontWeight.BOLD,
                                    color=PAL["text"]),
                            ft.Text("Анимированный фон" if p.get("animated")
                                    else "Статичный градиент",
                                    size=12, color=PAL["text_sec"]),
                        ],
                        spacing=2,
                    ),
                ],
                spacing=14,
            ),
            bgcolor=PAL["card"],
            padding=14,
            border_radius=14,
            on_click=lambda e, k=key: on_pick(k),
            ink=True,
        )

    def toggle_fullscreen(e):
        on = bool(e.control.value)
        data = load_settings()
        data["fullscreen"] = on
        save_settings(data)
        def _flip():
            try:
                page.window.full_screen = on
                page.update()   # свойства окна применяются через page
            except Exception as ex:
                print("Полный экран:", ex)

        page.run_thread(_flip)  # вне потока интерфейса — окно не виснет

    fullscreen_card = ft.Container(
        content=ft.Row(
            [
                ft.Column(
                    [
                        ft.Text("Открывать на весь экран", size=16,
                                weight=ft.FontWeight.BOLD, color=PAL["text"]),
                        ft.Text("F11 переключает режим в любой момент",
                                size=12, color=PAL["text_sec"]),
                    ],
                    spacing=2,
                ),
                ft.Container(expand=True),
                ft.Switch(value=load_settings().get("fullscreen", True),
                          on_change=toggle_fullscreen,
                          active_color=PAL["accent"]),
            ],
        ),
        bgcolor=PAL["card"], padding=14, border_radius=14,
    )

    def toggle_festive(e):
        d = load_settings()
        d["festive"] = bool(e.control.value)
        save_settings(d)

    festive_card = ft.Container(
        content=ft.Row(
            [
                ft.Column(
                    [
                        ft.Text("Новогодний режим", size=16,
                                weight=ft.FontWeight.BOLD, color=PAL["text"]),
                        ft.Text("Гирлянда, снегопад и 🎅 у заголовка. "
                                "С 1 декабря до 14 января включается сам",
                                size=12, color=PAL["text_sec"]),
                    ],
                    spacing=2,
                ),
                ft.Container(expand=True),
                ft.Switch(value=festive_active(), on_change=toggle_festive,
                          active_color=PAL["accent"]),
            ],
        ),
        bgcolor=PAL["card"], padding=14, border_radius=14,
    )

    # --- карточка «Связи»: Telegram-канал и поддержка ---
    def _contact_row(bg, icon, label, url):
        inner = [ft.Container(
            content=ft.Icon(icon, size=15, color=ft.Colors.WHITE),
            bgcolor=bg, width=28, height=28, border_radius=14,
            alignment=ft.alignment.center,
        )] if icon is not None else [
            ft.Container(
                content=ft.Text("G", size=15, weight=ft.FontWeight.BOLD,
                                color="#4285F4"),
                bgcolor="#FFFFFF", width=28, height=28, border_radius=14,
                alignment=ft.alignment.center,
            )]
        inner.append(ft.Text(label, size=13, color=PAL["text"]))
        return ft.Container(
            content=ft.Row(inner, spacing=10),
            on_click=lambda e, u=url: webbrowser.open(u),
            ink=True, border_radius=10,
            padding=2,
        )

    contacts_card = ft.Container(
        content=ft.Column(
            [
                ft.Text("Связи", size=16, weight=ft.FontWeight.BOLD,
                        color=PAL["text"]),
                _contact_row("#229ED9", ft.Icons.SEND,
                             "ContRolleR — Telegram-канал",
                             "https://t.me/ContRolleR_Company"),
                _contact_row("#FFFFFF", None,
                             "Написать в поддержку: controllercomany@gmail.com",
                             "mailto:controllercomany@gmail.com"),
            ],
            spacing=10,
        ),
        bgcolor=PAL["card"], padding=14, border_radius=14,
    )

    theme_col = ft.Column(
        [
            ft.Text("Тема оформления — применяется сразу и сохраняется",
                    size=13, color=PAL["text_sec"]),
            fullscreen_card,
            festive_card,
            contacts_card,
        ]
        + [theme_card(k) for k in PALETTES],
        spacing=12,
        scroll=ft.ScrollMode.AUTO,
        expand=True,
    )
    account_col = ft.Container(
        content=ft.Column([build_account_view(page)],
                          scroll=ft.ScrollMode.AUTO, expand=True),
        expand=True)

    mode = {"name": "look"}
    btn_look = ft.ElevatedButton(T("tab_look"), bgcolor=PAL["accent"],
                                 color=ft.Colors.WHITE,
                                 on_click=lambda e: pick_tab("look"))
    btn_acc = ft.ElevatedButton(T("tab_account"), bgcolor=PAL["accent_dim"],
                                color=ft.Colors.WHITE,
                                on_click=lambda e: pick_tab("account"))
    btn_lang = ft.ElevatedButton(T("tab_lang"), bgcolor=PAL["accent_dim"],
                                 color=ft.Colors.WHITE,
                                 on_click=lambda e: pick_tab("lang"))
    btn_row = ft.Row([btn_look, btn_acc, btn_lang],
                     alignment=ft.MainAxisAlignment.CENTER, spacing=10)
    stack = ft.Container(content=theme_col, expand=True)

    def apply_lang(code):
        set_lang(code)
        if on_lang_applied:
            # мгновенная пересборка вкладки тем же приёмом, что и у темы;
            # флаг заставит switch() открыть подвкладку «Язык»
            try:
                LANG_REOPEN["flag"] = True
                on_lang_applied()
            except Exception:
                pass
            return
        lang_col.content = build_lang_col()
        btn_look.text = T("tab_look")
        btn_acc.text = T("tab_account")
        btn_lang.text = T("tab_lang")
        pick_tab("lang")
        try:
            page.update()
        except Exception:
            pass

    def build_lang_col():
        cards = [ft.Text(T("lang_hint"), size=13, color=PAL["text_sec"])]
        for code, name in LANGS:
            cards.append(ft.Container(
                content=ft.Row(
                    [ft.Text(name, size=16, weight=ft.FontWeight.BOLD,
                             color=PAL["text"]),
                     ft.Icon(ft.Icons.CHECK_CIRCLE,
                             visible=code == CURRENT_LANG,
                             color="#4FDF8F")],
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                bgcolor=PAL["accent_dim"] if code == CURRENT_LANG
                else PAL["card"],
                padding=14, border_radius=12, width=520,
                on_click=lambda e, c=code: apply_lang(c)))
        return ft.Column(cards, spacing=10, scroll=ft.ScrollMode.AUTO,
                         expand=True)

    lang_col = ft.Container(content=build_lang_col(), expand=True)

    def pick_tab(t):
        mode["name"] = t
        stack.content = (theme_col if t == "look"
                         else lang_col if t == "lang" else account_col)
        btn_look.bgcolor = PAL["accent"] if t == "look" else PAL["accent_dim"]
        btn_acc.bgcolor = PAL["accent"] if t == "account" else PAL["accent_dim"]
        btn_lang.bgcolor = PAL["accent"] if t == "lang" else PAL["accent_dim"]
        try:
            btn_row.update()
            stack.update()
        except Exception:
            pass

    if open_tab in ("look", "account", "lang"):
        pick_tab(open_tab)

    return ft.Column(
        [
            ft.Text(T("settings_title"), size=26, weight=ft.FontWeight.BOLD, color=PAL["text"]),
            btn_row,
            stack,
        ],
        spacing=12,
        expand=True,
    )


# ================= 7.45. TIME APP =================
# Учёт времени в приложении: пишем в time_stats.json каждые 15 секунд
# и при закрытии окна. Секунды не задваиваются: каждый раз запоминаем
# момент записи и считаем только дельту.


def time_add_now():
    now = time.time()
    try:
        with open(TIME_STATS_FILE, "r", encoding="utf-8") as f:
            d = json.load(f)
    except Exception:
        d = {"days": {}}
    d.setdefault("days", {})
    k = time.strftime("%Y-%m-%d")
    d["days"][k] = round(d["days"].get(k, 0) + now - SESSION_STARTED, 1)
    with open(TIME_STATS_FILE, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    globals()["SESSION_STARTED"] = now


def build_timeapp_view(page):
    def fmt(sec):
        h, m = divmod(int(sec) // 60, 60)
        return f"{h} ч {m:02d} мин"

    box = ft.Column([], spacing=12,
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    scroll=ft.ScrollMode.AUTO, expand=True)

    def build():
        try:
            with open(TIME_STATS_FILE, "r", encoding="utf-8") as f:
                d = json.load(f).get("days", {})
        except Exception:
            d = {}
        bars = []
        max_sec = max(list(d.values()) + [3600.0])
        for i in range(6, -1, -1):
            day = time.strftime("%Y-%m-%d",
                                time.localtime(time.time() - i * 86400))
            sec = d.get(day, 0)
            if i == 0:
                sec = round(sec + time.time() - SESSION_STARTED, 1)
            frac = min(1.0, sec / max_sec)
            lbl = ("Сегодня" if i == 0 else
                   time.strftime("%d.%m",
                                 time.localtime(time.time() - i * 86400)))
            bars.append(ft.Column(
                [ft.Text(lbl, size=10, color=PAL["text_sec"]),
                 ft.Container(width=30, height=10 + int(100 * frac),
                              border_radius=6,
                              bgcolor=PAL["accent"] if i == 0 else PAL["accent_dim"]),
                 ft.Text(fmt(sec), size=9, color=PAL["text_sec"])],
                horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=4))
        yest = d.get(time.strftime("%Y-%m-%d",
                    time.localtime(time.time() - 86400)), 0)
        today = round(d.get(time.strftime("%Y-%m-%d"), 0) +
                      time.time() - SESSION_STARTED, 1)
        return [
            ft.Text("Time App", size=26, weight=ft.FontWeight.BOLD,
                    color=PAL["text"]),
            ft.Container(
                content=ft.Column(
                    [ft.Text(f"Сегодня в приложении: {fmt(today)}",
                             size=18, color=PAL["text"]),
                     ft.Text(f"Текущий сеанс: {fmt(time.time() - SESSION_STARTED)}",
                             size=14, color=PAL["text_sec"])],
                    spacing=6,
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER),
                bgcolor=PAL["card"], padding=20, border_radius=14),
            ft.Container(
                content=ft.Text(f"Итог вчера: {fmt(yest)}", size=14,
                                weight=ft.FontWeight.BOLD, color=PAL["text"]),
                bgcolor=PAL["accent_dim"], padding=14, border_radius=12),
            ft.Row(bars, alignment=ft.MainAxisAlignment.CENTER, spacing=10),
            ft.ElevatedButton("Обновить", icon=ft.Icons.REFRESH,
                              bgcolor=PAL["accent_dim"], color=ft.Colors.WHITE,
                              on_click=refresh),
        ]

    def refresh(e=None):
        box.controls = build()
        try:
            box.update()
        except Exception:
            pass

    refresh()

    def saver():
        while True:
            time.sleep(15)
            try:
                time_add_now()
            except Exception:
                pass

    threading.Thread(target=saver, daemon=True).start()
    return box


# ================= 7.47. ПРОФИЛЬ В ЦИФРАХ =================


def build_stats_card():
    try:
        with open(CACHE_FILE, "r", encoding="utf-8") as f:
            games = json.load(f).get("games", list())
    except Exception:
        games = []
    if not games:
        return None
    total_h = sum(int(g.get("hours", 0)) for g in games)
    top = sorted(games, key=lambda g: -int(g.get("hours", 0)))[:5]

    genre_txt = ""
    try:
        try:
            with open(STATS_GENRE_FILE, "r", encoding="utf-8") as f:
                gc = json.load(f)
        except Exception:
            gc = {}
        if not gc:
            for g in top:
                try:
                    url = (f"https://store.steampowered.com/api/appdetails"
                           f"?appids={g['appid']}&filters=genres")
                    with urllib.request.urlopen(url, timeout=6) as r:
                        data = json.load(r).get(str(g["appid"]), {}).get("data", {})
                    for gen in data.get("genres", []):
                        nm = gen.get("description", "")
                        if nm:
                            gc[nm] = gc.get(nm, 0) + 1
                except Exception:
                    pass
            if gc:
                with open(STATS_GENRE_FILE, "w", encoding="utf-8") as f:
                    json.dump(gc, f)
        if gc:
            genre_txt = "Любимый жанр: " + max(gc.items(), key=lambda kv: kv[1])[0]
    except Exception:
        pass

    rows = [ft.Text("Профиль в цифрах", size=16, weight=ft.FontWeight.BOLD,
                    color=PAL["text"]),
            ft.Row([ft.Text(f"Всего часов: {total_h}", color=PAL["text"]),
                    ft.Text(f"Игр: {len(games)}", color=PAL["text"])])]
    if genre_txt:
        rows.append(ft.Text(genre_txt, color=PAL["text"]))
    rows.append(ft.Text("Топ-5 по времени:", size=13, color=PAL["text_sec"]))
    for i, g in enumerate(top, 1):
        rows.append(ft.Text(f"{i}. {g.get('name', '?')} — {g.get('hours_text', '')}",
                            color=PAL["text"]))
    return ft.Container(content=ft.Column(rows, spacing=6),
                        bgcolor=PAL["card"], padding=16,
                        border_radius=14, width=460)


# ================= 7.49. ДРУЗЬЯ =================
# Пока FRIENDS_SERVER_URL пуст, всё работает локально и честно об этом
# говорит. Сетевая логика уже готова: как только впишем адрес сервера,
# заявки поедут по сети без правок интерфейса.

FRIENDS_ID_CHARS = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"


def _my_steamid():
    try:
        with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
            s = json.load(f)
        return (s.get("steam") or {}).get("steamid") or ""
    except Exception:
        return ""


def my_friends_id():
    # персональный ID закреплён за аккаунтом владельца
    if OWNER_STEAMID and _my_steamid() == OWNER_STEAMID:
        return PERSONAL_FRIEND_ID
    grant = GRANT_IDS.get(_my_steamid())
    if grant and grant.get("friend_id"):
        return grant["friend_id"]   # вечный код из гранта
    try:
        with open(FRIENDS_FILE, "r", encoding="utf-8") as f:
            d = json.load(f)
    except Exception:
        d = {}
    if not d.get("my_id"):
        d["my_id"] = "".join(random.choice(FRIENDS_ID_CHARS)
                             for _ in range(12))
        with open(FRIENDS_FILE, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)
    return d["my_id"]


# ==== ПРОФИЛИ ДРУЗЕЙ (локальные, до появления сервера) ====
# Известные профили: ID приглашения -> ник, SteamID и аватар.
# Профили друзей наполняются в рантайме (бот добавляет свой при старте).
# Личные профили в публичный код не вшиваем — только локально/через сервер.
FRIEND_PROFILES = {}


def friend_profile(fid):
    """Профиль друга по ID приглашения (или None)."""
    return FRIEND_PROFILES.get(fid)


def friend_avatar_widget(fid, radius=18):
    """Кружок аватара друга: фото из профиля, иначе первая буква ID.
    В flet у CircleAvatar нет src_base64 — фото кладём внутрь как ft.Image
    с круговой обрезкой (как у аватара аккаунта)."""
    p = friend_profile(fid)
    if p and p.get("avatar_b64"):
        try:
            return ft.CircleAvatar(
                radius=radius,
                content=ft.Image(
                    src_base64=p["avatar_b64"],
                    width=radius * 2, height=radius * 2,
                    fit=ft.ImageFit.COVER,
                    border_radius=radius,
                ),
            )
        except Exception:
            pass
    return ft.CircleAvatar(
        content=ft.Text(fid[0].upper(), color=ft.Colors.WHITE),
        radius=radius)


def friend_title(fid):
    """Ник друга, если профиль известен, иначе сам ID."""
    p = friend_profile(fid)
    return p["name"] if p and p.get("name") else fid


# ==== КАРТОЧКА ПРОФИЛЯ (уровень, эмблема, статистика) ====
# Показывается: клик по эмблеме в шапке — свой профиль, клик по
# кнопке-человечку у друга — его профиль. Для друзей, пока данные
# приходят только через сервер, честные прочерки.

def show_profile_card(page, fid=None):
    """Диалог профиля: ник, аватар, дата присоединения, игры, часы,
    друзья и эмблема уровня. fid=None — свой профиль."""
    own = fid is None
    if own:
        acc = load_settings().get("account") or {}
        name = acc.get("name") or "Без имени"
        created = acc.get("created") or "—"
        prov = (load_settings().get("provider")
                or acc.get("provider") or "локально")
        games, hours = _cache_stats()
        try:
            with open(FRIENDS_FILE, "r", encoding="utf-8") as f:
                nfriends = len(json.load(f).get("friends", []))
        except Exception:
            nfriends = 0
        xp = levels.load_levels()["xp"]
        lvl = levels.level_of(xp)
        avatar = friend_avatar_widget("__me__", radius=36)
        if os.path.exists(AVATAR_FILE):
            try:
                with open(AVATAR_FILE, "rb") as f:
                    b64 = base64.b64encode(f.read()).decode()
                avatar = ft.Container(
                    width=72, height=72, border_radius=36,
                    content=ft.Image(src_base64=b64, width=72, height=72,
                                     fit=ft.ImageFit.COVER, border_radius=36))
            except Exception:
                pass
        rows = [
            ("Присоединился", created),
            ("Аккаунт", prov),
            ("Игр в библиотеке", str(games)),
            ("Часов наиграно", str(round(hours, 1))),
            ("Друзей", str(nfriends)),
        ]
    else:
        p = friend_profile(fid) or {}
        name = friend_title(fid)
        created = p.get("joined") or "—"
        games = hours = None
        xp = p.get("xp")
        lvl = p.get("level") if p.get("level") is not None else None
        avatar = friend_avatar_widget(fid, radius=36)
        rows = [
            ("Присоединился", created),
            ("Аккаунт", "—"),
            ("Игр в библиотеке", str(games) if games is not None else "—"),
            ("Часов наиграно", str(hours) if hours is not None else "—"),
            ("Друзей", "—"),
        ]

    if xp is not None and lvl is not None:
        level_line = ft.Text(levels.profile_lines(xp), size=13,
                             color=PAL["text_sec"])
        emblem = levels.badge(lvl, xp=xp, radius=30)
    else:
        level_line = ft.Text("Уровень: — (данные появятся вместе с сетью)",
                             size=13, color=PAL["text_sec"])
        emblem = ft.Container(width=66, height=66, border_radius=33,
                              bgcolor=ft.Colors.with_opacity(0.25, "#1A1A2E"),
                              alignment=ft.alignment.center,
                              content=ft.Text("?", size=26,
                                              color=PAL["text_sec"]))

    stat_col = ft.Column(
        [ft.Row([ft.Text(k + ":", size=13, color=PAL["text_sec"]),
                 ft.Text(v, size=13, color=PAL["text"])], spacing=8)
         for k, v in rows],
        spacing=6)

    dlg = ft.AlertDialog(
        modal=True,
        title=ft.Text(name, size=20, weight=ft.FontWeight.BOLD,
                      color=PAL["text"]),
        content=ft.Container(width=340, content=ft.Column(
            [ft.Row([avatar, emblem],
                    spacing=16, alignment=ft.MainAxisAlignment.CENTER),
             level_line,
             ft.Container(height=4),
             stat_col],
            spacing=10, tight=True)),
        actions=[ft.TextButton("Закрыть",
                               on_click=lambda e: close_dialog(dlg))],
    )
    open_dialog(page, dlg)



# ================= 7.48. ДРУЗЬЯ: БОТ, СТАТУСЫ, ЧАТ, BASEFRIEND =================

BOT_ID = "NN7QW9KT4MXD"          # единственный тестовый бот (всего 1)
OLD_BOTS = ["NN4KD8RQ2XV7"]      # следы прошлых ботов вычищаются на старте
# Личные данные владельца НЕ вшиваем в публичный код: они читаются
# из settings.json (секция "owner") и в GitHub-копию не попадают.
def _owner_config():
    try:
        with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
            return json.load(f).get("owner") or {}
    except Exception:
        return {}

OWNER_STEAMID = _owner_config().get("steamid", "")
PERSONAL_FRIEND_ID = _owner_config().get("friend_id", "")
BASEFRIEND_PUBLIC_URL = _owner_config().get("basefriend_url", "")
BOT_STEAMID = "76561199000000001"

# ==== ГРАНТЫ: вечные коды друзей и уровни по SteamID ====
# Выдаются при старте, если SteamID текущего ПК совпал. Код друга
# закреплён навсегда (не зависит от friends.json), XP — не ниже гранта.
GRANT_IDS = {
    "76561199228274946": {
        "friend_id": "000AA00AA00A",   # вечный код друга
        "xp": 100000,                  # уровень 50 · Легенда
    },
}
GRANTED_FRIEND_IDS = {g.get("friend_id") for g in GRANT_IDS.values()
                      if g.get("friend_id")}
FRIEND_ID_EXCEPTIONS = {PERSONAL_FRIEND_ID} | GRANTED_FRIEND_IDS
FRIEND_ID_EXCEPTIONS.discard("")


def apply_level_grants():
    try:
        g = GRANT_IDS.get(_my_steamid())
        if g and g.get("xp"):
            levels.ensure_xp(int(g["xp"]))
            print("Грант: уровень выдан по SteamID "
                  f"({levels.profile_lines(levels.load_levels()['xp'])})")
    except Exception as ex:
        print("Гранты уровня:", ex)


BOT_AVATAR_B64 = "iVBORw0KGgoAAAANSUhEUgAAAEAAAABACAIAAAAlC+aJAAACuklEQVR4nO1ay1LbMBQVTT6hJQkEyqKfwSK0nRZY8AglSwJb+J2U6TJ00zdT2g6v4TEMfAYUAiE8+gmN3S48zRhbku+9kiU79IyXPrrn3CvJkqyeh8MTLM14YFuAKv4bsI2s9haH62vyF47mJzWG69EyiCNFi6BuRtUAWbofKjboBkTSI9WQiVxQDHAVEMJraQdtIBBVy4hUaRNnwB9J72RCbhxqII7Ea4kC+pCZUR9uGTLFRVcg1m6jHhSxlDCmHhUrwkAnEybVByLKO5LMgJavrBZIlAgNWOn6AfjjijxEjwFb6oHR+QYsdv0w5IMh9RsajoFEpd+DpAhdV4HkTJ0iBBQKKyDqP8eHa96z++5NJpMJv7BQmfBe0EWU66F3ocfFwtSLkkkiF0QDx2cXjLGlaoWbyziIItwxAJ9/Vjf2Wje/Bvvz0y9LqHhkIhPMRcQK/G63l99+Yvhckoki0MfA5/Wd5vXtQF++PDpihsgF3UC77SyvfGT4XJKJXCh9yL5s7DWvboqFXHnsqRliGEoGHMd57eVybjabReSSTAxDdSmxurl/fnldLOTKo7hckokBqBro5HKxWqEVAUsMQMNi7uvWfqN5Vcz3zow9M0P0Q4MBx3VrKx8YY4vYkUAl+qFnOf1t++D0otWf7301/twMsYM7BoAnGWE4rlur/8slZmpHEbkrHW0bmu87Bz/PL/tyj2bGcR2aTPSgzYDr/qnV3zPGngwNmCF6AJ0LAfFj9/Ck0SSIgBBFejiHuwnc1DOxqq7b1DOFuSg+SDpFN1aAJawI8jEZXQG7HiKjg86FbHmAHPHLKpCcaVSiJKILWRwMwM8RYhYy6QEeC/Sj29h/YkIsUAUI/59pIGTq3tyV4IZBRYqpzft3X0geHqLA/o0tiBoU7NyZ8yPFtxbDSOW9UYvo0g1NivAX/oigax2oClAAAAAASUVORK5CYII="
BOT_REPLIES = [
    "Привет! Я тестовый бот NN.",
    "Слышу тебя! Доставка между людьми заработает вместе с сервером друзей.",
    "Это демо-чат: сообщения пока хранятся только у тебя.",
    "Вот так выглядит чат — просто и по делу.",
    "Пинг! Проверка связи прошла.",
]

# статусы присутствия: (цвет точки, подсказка)
PRESENCE = [
    ("#3DDC5A", "presence_online"),
    ("#FF5A5A", "presence_idle5"),
    ("#B388FF", "presence_hours"),
    ("#FFD54F", "presence_3days"),
    ("#9E9E9E", "presence_long"),
]

def _friends_data():
    try:
        with open(FRIENDS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}

def _friends_save(d):
    with open(FRIENDS_FILE, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)

def presence_status(fid):
    # (цвет, подпись) точки у аватара. У бота — цикл по запускам,
    # у людей — из last_seen профиля (придёт вместе с сервером друзей).
    if fid == BOT_ID:
        try:
            i = int(_friends_data().get("bot_launch_count", 0)) % len(PRESENCE)
        except Exception:
            i = 0
        return PRESENCE[i]
    # друг в одной сети и его ContRolleR открыт — горит зелёным
    try:
        if localnet.is_online(fid):
            return PRESENCE[0]
    except Exception:
        pass
    p = friend_profile(fid) or {}
    ls = p.get("last_seen") or 0
    if not ls:
        return PRESENCE[4]
    age = time.time() - ls
    if age < 300:
        return PRESENCE[0]
    if age < 6 * 3600:
        return PRESENCE[1]
    if age < 24 * 3600:
        return PRESENCE[2]
    if age < 5 * 24 * 3600:
        return PRESENCE[3]
    return PRESENCE[4]

def presence_dot(fid, avatar):
    # кружок статуса в правом нижнем углу аватара
    color, key = presence_status(fid)
    dot = ft.Container(width=12, height=12, border_radius=6, bgcolor=color,
                       border=ft.border.all(2, PAL["card"]), tooltip=T(key),
                       right=0, bottom=0)
    return ft.Stack([avatar, dot])

def twin_check(fid, d):
    # защита от двойников: совпадение SteamID среди друзей
    sp = (friend_profile(fid) or {}).get("steamid")
    if not sp:
        return ""
    for fr in d.get("friends", []):
        if fr == fid:
            continue
        other = (friend_profile(fr) or {}).get("steamid")
        if other and other == sp:
            return f"Двойник: этот SteamID уже у {friend_title(fr)} — заявка отклонена"
    return ""

def _bf_entry(fid):
    p = friend_profile(fid) or {}
    return {"id": fid, "steamid": p.get("steamid", ""),
            "name": friend_title(fid)}


def basefriend_sync():
    # строгая папка базы друзей: /BaseFriend/User/base.json
    # файл: /BaseFriend/User/base.json — обычный json-файл;
    # для каждого пользователя ТОЛЬКО ID, SteamID и никнейм;
    # попадают и принятые, и отклонённые (даже при отказе от друзей)
    try:
        d = _friends_data()
        blob = json.dumps(
            {"users": [_bf_entry(f) for f in d.get("friends", [])],
             "declined": [_bf_entry(f) for f in d.get("rejected", [])],
             "updated": time.strftime("%Y-%m-%d %H:%M:%S")},
            ensure_ascii=False).encode("utf-8")
        try:
            with open(_data_file("basefriend.json"), "wb") as f:
                f.write(blob)
        except Exception:
            pass
        token = provider_token("Яндекс")
        if not token:
            print("BaseFriend: нет входа через Яндекс — база только локально")
            return False
        for folder in ("/BaseFriend", "/BaseFriend/User"):
            req = urllib.request.Request(
                "https://cloud-api.yandex.net/v1/disk/resources?path="
                + urllib.parse.quote(folder), method="PUT",
                headers={"Authorization": "OAuth " + token})
            try:
                urllib.request.urlopen(req, timeout=TIMEOUT_SEC)
            except urllib.error.HTTPError as e:
                if e.code != 409:
                    raise
        path = urllib.parse.quote("/BaseFriend/User/base.json")
        req = urllib.request.Request(
            "https://cloud-api.yandex.net/v1/disk/resources/upload"
            f"?overwrite=true&path={path}",
            headers={"Authorization": "OAuth " + token})
        href = json.loads(urllib.request.urlopen(req, timeout=TIMEOUT_SEC).read())["href"]
        urllib.request.urlopen(urllib.request.Request(href, data=blob, method="PUT"),
                               timeout=TIMEOUT_SEC)
        print("BaseFriend: база выгружена" +
              (f" — {BASEFRIEND_PUBLIC_URL}" if BASEFRIEND_PUBLIC_URL else ""))
        return True
    except Exception as e:
        print("BaseFriend: синхронизация не удалась:", e)
        return False

def friends_bootstrap():
    # старт: чистим следы старых ботов; счётчик запусков крутит статус;
    # демо-заявка — один раз НА КАЖДОГО бота (флаг привязан к ID),
    # поэтому новый бот сам отправит заявку даже после старого удаления;
    # затем выгрузка базы друзей в строго заданную папку
    d = _friends_data()
    d.setdefault("friends", []); d.setdefault("incoming", [])
    d.setdefault("outgoing", [])
    for ob in OLD_BOTS:
        for k in ("friends", "incoming", "outgoing", "rejected"):
            if ob in d.get(k, []):
                d[k].remove(ob)
                print(f"Друзья: вычищен след старого бота {ob} ({k})")
    d["bot_launch_count"] = int(d.get("bot_launch_count", 0)) + 1
    if BOT_ID not in d["friends"] and BOT_ID not in d["incoming"]             and d.get("bot_demo_done_id") != BOT_ID:
        d["incoming"].append(BOT_ID)
        d["bot_demo_done_id"] = BOT_ID
        print(f"Друзья: тестовый бот {BOT_ID} (NN Bot) отправил заявку")
    _friends_save(d)
    threading.Thread(target=basefriend_sync, daemon=True).start()
    # локальная сеть: анонсы, приём заявок и чата между ПК
    try:
        localnet.start(my_id=my_friends_id(),
                       name=_net_display_name(),
                       steamid=_my_steamid(),
                       on_event=net_event)
    except Exception as ex:
        print("Локальная сеть не стартовала:", ex)

FRIEND_PROFILES.update({BOT_ID: {'name': 'NN Bot', 'steamid': BOT_STEAMID,
                          'avatar_b64': BOT_AVATAR_B64}})

def _net_display_name():
    # ник для анонса по сети: из профиля, иначе — свой ID
    try:
        st = load_settings()
        nm = ((st.get("profile") or {}).get("name")
              or (st.get("account") or {}).get("name") or "").strip()
        if nm:
            return nm
    except Exception:
        pass
    return my_friends_id()


def net_event(kind, ev):
    """События локальной сети: заявка, ответ, отмена, чат."""
    try:
        fid = ev.get("from") or ""
        if not fid:
            return
        d = _friends_data()
        d.setdefault("friends", [])
        d.setdefault("incoming", [])
        d.setdefault("outgoing", [])
        if kind == "invite":
            if fid in d["friends"] or fid in d["incoming"] or fid in d["outgoing"]:
                return
            twin = twin_check(fid, d)
            if twin:
                return
            d["incoming"].append(fid)
            if ev.get("name"):
                FRIEND_PROFILES[fid] = {
                    "name": ev.get("name"), "steamid": ev.get("steamid") or ""}
        elif kind == "accept":
            if fid in d["outgoing"]:
                d["outgoing"].remove(fid)
            if fid not in d["friends"]:
                d["friends"].append(fid)
            if ev.get("name"):
                FRIEND_PROFILES[fid] = {
                    "name": ev.get("name"), "steamid": ev.get("steamid") or ""}
        elif kind == "deny":
            if fid in d["outgoing"]:
                d["outgoing"].remove(fid)
        elif kind == "cancel":
            if fid in d["incoming"]:
                d["incoming"].remove(fid)
        elif kind == "chat":
            text = (ev.get("text") or "").strip()
            if not text:
                return
            d.setdefault("chats", {}).setdefault(fid, []).append(
                {"from": fid, "text": text, "t": time.time()})
        else:
            return
        _friends_save(d)
        if kind == "chat":
            try:
                if (OPEN_CHAT_STATE.get("fid") == fid
                        and OPEN_CHAT_STATE.get("render")):
                    OPEN_CHAT_STATE["render"]()
            except Exception:
                pass
            try:
                show_message_popup(fid, text)
            except Exception:
                pass
        try:
            play_notify("friend" if kind != "chat" else "msg")
        except Exception:
            pass
    except Exception as ex:
        print("Сеть: событие не обработано:", ex)


def build_friends_view(page):
    """Страховка: вкладка «Друзья» открывается всегда — при любой ошибке
    внутри покажем внятное сообщение, а не молчаливо застрявшую вкладку."""
    try:
        return build_friends_view_inner(page)
    except Exception as ex:
        import traceback
        print("Друзья: ошибка отрисовки вкладки:", ex)
        traceback.print_exc()
        try:
            pal_text = PAL["text"]; pal_sec = PAL["text_sec"]
        except Exception:
            pal_text, pal_sec = "#FFFFFF", "#A0A0A0"
        return ft.Container(
            content=ft.Column(
                [ft.Icon(ft.Icons.ERROR_OUTLINE, size=40, color="#FF7B7B"),
                 ft.Text("Не удалось открыть вкладку «Друзья»", size=18,
                         weight=ft.FontWeight.BOLD, color=pal_text),
                 ft.Text(f"{type(ex).__name__}: {ex}", size=12,
                         color=pal_sec, text_align=ft.TextAlign.CENTER,
                         width=380)],
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                alignment=ft.MainAxisAlignment.CENTER),
            alignment=ft.alignment.center, expand=True)


def build_friends_view_inner(page):
    box = ft.Column([], spacing=12,
                    horizontal_alignment=ft.CrossAxisAlignment.END,
                    scroll=ft.ScrollMode.AUTO, expand=True)
    add_field = ft.TextField(label=T("add_field_hint"), width=260,
                             color=PAL["text"],
                             border_color=ft.Colors.with_opacity(0.25, PAL["text"]))
    status = ft.Text("", size=12, color=PAL["text_sec"],
                     text_align=ft.TextAlign.CENTER)

    def data():
        try:
            with open(FRIENDS_FILE, "r", encoding="utf-8") as f:
                d = json.load(f)
        except Exception:
            d = {}
        d["my_id"] = my_friends_id()
        d.setdefault("friends", [])
        d.setdefault("outgoing", [])
        d.setdefault("incoming", [])
        return d

    def save(d):
        with open(FRIENDS_FILE, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)

    def set_msg(t):
        status.value = t
        try:
            status.update()
        except Exception:
            pass

    def copy_id(e=None):
        try:
            page.set_clipboard(my_friends_id())
            set_msg("ID скопирован!")
        except Exception:
            set_msg("Не вышло скопировать — выдели ID вручную")

    def send_invite_net(d, fid):
        try:
            body = json.dumps({"from": d["my_id"], "to": fid}).encode()
            req = urllib.request.Request(
                FRIENDS_SERVER_URL + "/invite", data=body,
                headers={"Content-Type": "application/json"})
            urllib.request.urlopen(req, timeout=8)
        except Exception:
            pass

    def add_friend(e=None):
        fid = (add_field.value or "").strip().upper()
        if len(fid) != 12 or (fid not in FRIEND_ID_EXCEPTIONS and
                              any(c not in FRIENDS_ID_CHARS for c in fid)):
            set_msg("ID должен быть ровно 12 знаков (буквы и цифры)")
            return
        d = data()
        if fid == d["my_id"]:
            set_msg("Это твой собственный ID :)")
            return
        if fid in d["friends"] or fid in d["outgoing"]:
            set_msg("Такой ID уже есть в списке")
            return
        twin = twin_check(fid, d)
        if twin:
            set_msg(twin)
            return
        if fid in d["incoming"]:
            d["incoming"].remove(fid)
            d["friends"].append(fid)
            save(d)
            set_msg(f"Приняли приглашение от {fid}!")
            add_field.value = ""
            refresh()
            return
        d["outgoing"].append(fid)
        save(d)
        add_field.value = ""
        ok = localnet.send("invite", fid,
                           name=_net_display_name(),
                           steamid=_my_steamid())
        set_msg("Заявка отправлена по локальной сети!" if ok else
                "Друг не в сети — заявка уйдёт, как только "
                "он откроет ContRolleR")
        refresh()

    def accept(fid):
        d = data()
        if fid not in d["incoming"]:
            return
        twin = twin_check(fid, d)
        if twin:
            set_msg(twin)
            return
        d["incoming"].remove(fid)
        if fid not in d["friends"]:
            d["friends"].append(fid)
        save(d)
        set_msg(f"{fid} теперь у тебя в друзьях!")
        localnet.send("accept", fid, name=_net_display_name(),
                      steamid=_my_steamid())
        refresh()
        threading.Thread(target=basefriend_sync,
                         daemon=True).start()

    def deny(fid):
        d = data()
        if fid in d["incoming"]:
            d["incoming"].remove(fid)
            d.setdefault("rejected", [])
            if fid not in d["rejected"]:
                d["rejected"].append(fid)
            save(d)
            localnet.send("deny", fid)
            set_msg(f"{fid} — заявка отклонена, пользователь внесён в BaseFriend")
            refresh()
            threading.Thread(target=basefriend_sync,
                             daemon=True).start()

    def remove(fid):
        d = data()
        d["friends"] = [f for f in d["friends"] if f != fid]
        save(d)
        refresh()

    def cancel_req(fid):
        # отмена зависшей заявки: снимается и здесь, и у второй стороны
        d = data()
        if fid in d["outgoing"]:
            d["outgoing"].remove(fid)
            save(d)
        localnet.send("cancel", fid)
        set_msg(f"Заявка к {fid} отменена")
        refresh()


    def open_chat(fid):
        OPEN_CHAT_STATE["fid"] = fid
        try:
            _open_chat_inner(fid)
        except Exception as ex:
            import traceback
            traceback.print_exc()
            try:
                dlg = ft.AlertDialog(
                    modal=True,
                    title=ft.Text("Чат", color=PAL["text"]),
                    content=ft.Text(f"Не удалось открыть чат: {ex}",
                                    color=PAL["text"]),
                    actions=[ft.TextButton("Закрыть",
                                           on_click=lambda e: close_dialog(dlg))],
                )
                open_dialog(page, dlg)
            except Exception:
                pass

    def _open_chat_inner(fid):
        def load_chat():
            return data().get("chats", {}).get(fid, [])

        def save_chat(h):
            d = data()
            d.setdefault("chats", {})[fid] = h
            save(d)

        # персональные эмодзи приложения: только они разрешены в чате
        EMOJI = [
            ("[:Snowie:]", "\u2603\ufe0f"),
            ("[:NewyearTree:]", "\U0001F384"),
            ("[:Scarf:]", "\U0001F9E3"),
            ("[:Deer:]", "\U0001F98C"),
            ("[:Klaus:]", "\U0001F385\U0001F3FB"),
        ]
        # любые другие эмодзи (Win+., Win+Ю и прочие) — под фильтр
        EMOJI_RE = re.compile(
            "[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF"
            "\uFE0F\u200D\U0001F1E6-\U0001F1FF]+")

        def to_display(text):
            # токены -> эмодзи для показа в пузыре
            for tok, ch in EMOJI:
                text = text.replace(tok, ch)
            return text

        # ---- ChatGuard: проверка ссылок на безопасность ----
        URL_RE = re.compile(r'(?:https?://|www\.)[^\s<>"\']+', re.IGNORECASE)
        TRUSTED_DOMAINS = {
            "yandex.ru", "ya.ru", "dzen.ru", "passport.yandex.ru", "disk.yandex.ru",
            "google.com", "youtube.com", "gmail.com", "chromium.org",
            "mail.ru", "rambler.ru", "vk.com", "ok.ru",
            "steampowered.com", "steamcommunity.com", "steamstatic.com",
            "github.com", "gitlab.com", "stackoverflow.com", "wikipedia.org",
            "gosuslugi.ru", "mos.ru", "python.org", "pypi.org", "flet.dev",
            "microsoft.com", "live.com", "office.com", "apple.com", "icloud.com",
            "adobe.com", "nvidia.com", "amd.com", "intel.com",
            "virustotal.com", "openphish.com", "avast.com", "kaspersky.ru", "drweb.ru",
            "ozon.ru", "wildberries.ru", "avito.ru", "sberbank.ru", "tbank.ru",
            "alfa-bank.ru", "vtb.ru", "kinopoisk.ru", "twitch.tv", "discord.com",
            "telegram.org", "whatsapp.com", "reddit.com", "x.com", "twitter.com",
        }
        _phish_cache = {"t": 0.0, "domains": set()}

        def check_url(url):
            """(ok, причина) для ссылки. False — ссылку нельзя отправлять."""
            u = url.strip().lower()
            host = urllib.parse.urlparse(u if "://" in u else "http://" + u).netloc
            host = host.split("@")[-1].split(":")[0]
            if not host:
                return False, "не удалось разобрать адрес"
            base = host[4:] if host.startswith("www.") else host
            if "xn--" in base:
                return False, "punycode-подделка домена"
            if re.fullmatch(r"(\d{1,3}\.){3}\d{1,3}", base):
                return False, "IP-адрес вместо домена"
            for d in TRUSTED_DOMAINS:
                if base == d or base.endswith("." + d):
                    return True, "надёжный домен"
            now = time.time()
            if now - _phish_cache["t"] > 1800:
                try:
                    req = urllib.request.Request(
                        "https://openphish.com/feed.txt",
                        headers={"User-Agent": "ContRolleR"})
                    with urllib.request.urlopen(req, timeout=8) as r:
                        data = r.read().decode("utf-8", "ignore")
                    doms = set()
                    for line in data.splitlines():
                        p = urllib.parse.urlparse(line.strip().lower())
                        ph = p.netloc.split("@")[-1].split(":")[0]
                        if ph:
                            doms.add(ph[4:] if ph.startswith("www.") else ph)
                    _phish_cache["domains"] = doms
                    _phish_cache["t"] = now
                except Exception as e:
                    print("ChatGuard: фид OpenPhish недоступен:", e)
                    _phish_cache["t"] = now
            if base in _phish_cache["domains"]:
                return False, "адрес в списке фишинга OpenPhish"
            tld = base.rsplit(".", 1)[-1]
            if tld in {"tk", "ml", "ga", "cf", "gq", "xyz", "top", "click",
                       "link", "fit", "work", "surf", "rest", "bar", "buzz",
                       "cam", "cfd", "icu", "monster", "quest", "sbs"}:
                return False, "подозрительный домен верхнего уровня"
            for sh in {"bit.ly", "cutt.ly", "tinyurl.com", "shorturl.at",
                       "is.gd", "rb.gy", "rebrand.ly", "clck.ru", "u.to",
                       "tiny.cc", "ow.ly", "buff.ly", "shorte.st", "shrinkme.io"}:
                if base == sh or base.endswith("." + sh):
                    return False, "сокращённая ссылка"
            return False, "неизвестный или непопулярный сайт без надёжной защиты"

        def sanitize(text):
            # 1) свои токены прячем под маркеры, чтобы фильтр их не трогал
            for i, (tok, ch) in enumerate(EMOJI):
                text = text.replace(tok, "\x00" + str(i) + "\x00")
            # 2) чужие эмодзи просто убираем — текст остаётся нетронутым
            text = EMOJI_RE.sub("", text)
            # 3) маркеры возвращаем в виде токенов (в истории храним токены)
            for i, (tok, ch) in enumerate(EMOJI):
                text = text.replace("\x00" + str(i) + "\x00", tok)
            return text

        stick = {"on": True}   # «приклеен к низу», пока читаем последние

        def _chat_scroll(e):
            try:
                stick["on"] = (e.max_scroll_extent - e.scroll_offset) < 60
            except Exception:
                stick["on"] = True

        try:
            list_col = ft.ListView([], spacing=8, height=380, width=560,
                                   on_scroll=_chat_scroll, auto_scroll=True)
        except TypeError:
            # очень старая версия flet без auto_scroll — без него
            list_col = ft.ListView([], spacing=8, height=380, width=560,
                                   on_scroll=_chat_scroll)
        try:
            msg_field = ft.TextField(hint_text=T("chat_hint"),
                                     width=560, multiline=True, min_lines=1,
                                     max_lines=6, shift_enter=True,
                                     color=PAL["text"],
                                     border_color=ft.Colors.with_opacity(
                                         0.25, PAL["text"]))
        except TypeError:
            # старая версия flet без shift_enter: поле работает,
            # Enter добавляет строку, отправка — через Ctrl+Enter
            msg_field = ft.TextField(hint_text=T("chat_hint"),
                                     width=560, multiline=True, min_lines=1,
                                     max_lines=6, color=PAL["text"],
                                     border_color=ft.Colors.with_opacity(
                                         0.25, PAL["text"]))

        def pix(b64):
            # «искажённое» превью: пикселизация через Pillow (если есть);
            # без Pillow — просто оригинал, flet сжмёт сам
            try:
                import io
                from PIL import Image
                img = Image.open(io.BytesIO(base64.b64decode(b64))).convert("RGB")
                img.thumbnail((400, 400))
                small = img.resize((48, 32), Image.NEAREST)
                back = small.resize((220, 150), Image.NEAREST)
                buf = io.BytesIO()
                back.save(buf, format="PNG")
                return base64.b64encode(buf.getvalue()).decode("ascii")
            except Exception:
                return b64

        def open_full(b64):
            dlg = ft.AlertDialog(
                modal=True,
                title=ft.Text("Картинка", size=18,
                              weight=ft.FontWeight.BOLD, color=PAL["text"]),
                content=ft.Image(src_base64=b64, width=560, height=440,
                                 fit="contain"),
                actions=[ft.TextButton(T("chat_close"),
                                       on_click=lambda e: close_dialog(dlg))])
            open_dialog(page, dlg)

        def render():
            bubbles = []
            for m in load_chat():
                ts = time.strftime("%H:%M", time.localtime(m.get("t", 0)))
                if m.get("from") == "sys":
                    # информатор: мелкая серая строка по центру
                    bubbles.append(ft.Row(
                        [ft.Container(
                            ft.Text(to_display(m.get("text", "")),
                                    size=10, italic=True,
                                    color=PAL["text_sec"]))],
                        alignment=ft.MainAxisAlignment.CENTER))
                    continue
                mine = m.get("from") == "me"
                if m.get("img"):
                    imgw = ft.GestureDetector(
                        content=ft.Container(
                            ft.Image(src_base64=pix(m["img"]), width=220,
                                     height=150, fit="cover",
                                     border_radius=12), padding=2),
                        on_tap=lambda e, b=m["img"]: open_full(b))
                    if mine:
                        bubbles.append(ft.Row([
                            ft.Text(ts, size=9, color=PAL["text_sec"]), imgw],
                            alignment=ft.MainAxisAlignment.END))
                    else:
                        who = friend_title(fid)
                        av = ft.Container(
                            ft.Text(("".join(w[0] for w in who.split()[:2])
                                     .upper() or "?"), size=11,
                                    weight=ft.FontWeight.BOLD, color="#FFFFFF"),
                            width=30, height=30, border_radius=15,
                            bgcolor=PAL["accent_dim"],
                            alignment=ft.alignment.center)
                        bubbles.append(ft.Row([
                            av, imgw,
                            ft.Text(ts, size=9, color=PAL["text_sec"])],
                            alignment=ft.MainAxisAlignment.START))
                    continue
                if mine:
                    bubbles.append(ft.Row([
                        ft.Text(ts, size=9, color=PAL["text_sec"]),
                        ft.Container(
                            ft.Text(to_display(m.get("text", "")),
                                    color="#FFFFFF", size=13,
                                    selectable=True),
                            padding=ft.Padding(left=12, top=8,
                                               right=12, bottom=8),
                            bgcolor=PAL["accent"],
                            border_radius=ft.border_radius.only(
                                top_left=16, top_right=16,
                                bottom_left=16, bottom_right=4)),
                    ], alignment=ft.MainAxisAlignment.END))
                else:
                    who = friend_title(fid)
                    initials = "".join(w[0] for w in who.split()[:2]).upper() or "?"
                    av = ft.Container(
                        ft.Text(initials, size=11, weight=ft.FontWeight.BOLD,
                                color="#FFFFFF"),
                        width=30, height=30, border_radius=15,
                        bgcolor=PAL["accent_dim"],
                        alignment=ft.alignment.center)
                    bubbles.append(ft.Row([
                        av,
                        ft.Container(
                            ft.Column([
                                ft.Text(who, size=10, color=PAL["text_sec"]),
                                ft.Text(to_display(m.get("text", "")),
                                        color=PAL["text"], size=13,
                                        selectable=True),
                                *([ft.Text(to_display(m["orig"]), size=9,
                                           italic=True,
                                           color=PAL["text_sec"])]
                                  if m.get("orig") else []),
                            ], spacing=2),
                            padding=ft.Padding(left=12, top=8,
                                               right=12, bottom=8),
                            bgcolor=PAL["card"],
                            border_radius=ft.border_radius.only(
                                top_left=16, top_right=16,
                                bottom_left=4, bottom_right=16),
                            shadow=ft.BoxShadow(
                                blur_radius=10,
                                color=ft.Colors.with_opacity(0.2, "#000000"),
                                offset=ft.Offset(0, 3))),
                        ft.Text(ts, size=9, color=PAL["text_sec"]),
                    ], alignment=ft.MainAxisAlignment.START))
            list_col.controls = bubbles
            try:
                list_col.update()
            except Exception:
                pass

            def _to_bottom():
                try:
                    list_col.scroll_to(offset=-1, duration=250,
                                       curve=ft.AnimationCurve.EASE_OUT)
                except Exception:
                    pass
            if stick["on"]:
                _to_bottom()

                # страховка: повторный докрут, когда раскладка новых
                # сообщений точно посчитана окном
                def _late():
                    try:
                        time.sleep(0.15)
                        if stick["on"]:
                            _to_bottom()
                    except Exception:
                        pass
                threading.Thread(target=_late, daemon=True).start()

        def add_token(tok):
            msg_field.value = (msg_field.value or "") + tok
            try:
                msg_field.update()
            except Exception:
                pass

        def do_send(e=None):
            raw = (msg_field.value or "").strip()
            if not raw:
                return
            # анти-спам: не чаще, чем раз в CHAT_MIN_INTERVAL (extras.py)
            if not extras.chat_can_send():
                try:
                    h = load_chat()
                    spam_txt = T("chat_sys_spam")
                    if not (h and h[-1].get("from") == "sys"
                            and h[-1].get("text") == spam_txt
                            and time.time() - h[-1].get("t", 0) < 5):
                        h.append({"from": "sys", "text": spam_txt,
                                  "t": time.time()})
                        save_chat(h)
                    msg_field.value = ""
                    render()
                    try:
                        list_col.update()
                    except Exception:
                        pass
                except Exception:
                    pass
                return
            masked = raw
            for i, (tok, ch) in enumerate(EMOJI):
                masked = masked.replace(tok, "\x00" + str(i) + "\x00")
            foreign = bool(EMOJI_RE.search(masked))
            core = EMOJI_RE.sub("", masked).strip()
            # ссылки сначала проходит ChatGuard: заблокированное
            # не отправляется никому — ни отправителю, ни получателю
            for url in URL_RE.findall(raw):
                ok, why = check_url(url)
                if not ok:
                    h = load_chat()
                    h.append({"from": "sys",
                              "text": T("chat_sys_malware"),
                              "t": time.time()})
                    save_chat(h)
                    msg_field.value = ""
                    render()
                    try:
                        list_col.update()
                    except Exception:
                        pass
                    try:
                        msg_field.update()
                    except Exception:
                        pass
                    print(f"ChatGuard: заблокирована ссылка ({why}): {url}")
                    return
            t = sanitize(raw)
            h = load_chat()
            if core:
                # пустой пузырь не создаём: если после фильтра не осталось
                # ни текста, ни персональных эмодзи — только информатор
                h.append({"from": "me", "text": t, "t": time.time()})
            if foreign:
                h.append({"from": "sys",
                          "text": T("chat_sys_unsupported"),
                          "t": time.time()})
            if not core and not foreign:
                return
            save_chat(h)
            msg_field.value = ""
            # реальное сообщение (не системное) уходит по локальной сети
            if core:
                try:
                    localnet.send("chat", fid, text=t, ts=time.time())
                except Exception:
                    pass
            render()
            try:
                list_col.update()
            except Exception:
                pass
            try:
                msg_field.update()
            except Exception:
                pass

            def reply():
                time.sleep(1)
                if fid == BOT_ID:
                    h2 = load_chat()
                    orig = random.choice(BOT_REPLIES)
                    h2.append({"from": fid,
                               "text": translate_text(orig),
                               "orig": orig if CURRENT_LANG != "ru" else "",
                               "t": time.time()})
                    save_chat(h2)
                    play_notify("msg")
                    render()
                    try:
                        show_message_popup(fid, translate_text(orig))
                    except Exception:
                        pass
                try:
                    list_col.update()
                except Exception:
                    pass

            threading.Thread(target=reply, daemon=True).start()

        msg_field.on_submit = do_send
        OPEN_CHAT_STATE["render"] = render

        render()
        # строка присутствия: у бота — его статус, у людей — «был(а) в сети»
        color, key = presence_status(fid)
        head = ft.Row(
            [ft.Container(width=10, height=10, border_radius=5, bgcolor=color),
             ft.Text(T(key), size=12, color=PAL["text_sec"])],
            spacing=6)

        def send_image(e):
            try:
                picker.pick_files(allow_multiple=False,
                                  allowed_extensions=["png", "jpg", "jpeg",
                                                      "gif", "webp", "bmp"],
                                  dialog_title="Картинка")
            except Exception as ex:
                print("Картинка: не удалось открыть выбор файла:", ex)

        def pick_done(res):
            try:
                if not res or not res.files:
                    return
                f = res.files[0]
                with open(f.path, "rb") as fh:
                    raw = fh.read()
                if len(raw) > 4 * 1024 * 1024:
                    print("Картинка: файл больше 4 МБ — пропущен")
                    return
                b64 = base64.b64encode(raw).decode("ascii")
                h = load_chat()
                h.append({"from": "me", "img": b64, "t": time.time()})
                save_chat(h)
                render()
                try:
                    list_col.update()
                except Exception:
                    pass
            except Exception as ex:
                print("Картинка: ошибка загрузки:", ex)

        picker = ft.FilePicker(on_result=pick_done)
        try:
            page.overlay.append(picker)
        except Exception:
            pass

        def _chat_close(e=None):
            OPEN_CHAT_STATE["fid"] = None
            close_dialog(dlg)

        emoji_row = ft.Row(
            [ft.TextButton(ch, on_click=lambda e, t=tok: add_token(t))
             for tok, ch in EMOJI]
            + [ft.IconButton(ft.Icons.IMAGE_OUTLINED, icon_color=PAL["accent"],
                             tooltip="Картинка", on_click=send_image)],
            spacing=2)
        footer = None
        if fid != BOT_ID:
            footer = ft.Text(T("chat_footer"), size=10,
                             color=PAL["text_sec"])
        dlg = ft.AlertDialog(
            modal=True,
            title=ft.Text("Чат: " + friend_title(fid), size=18,
                          weight=ft.FontWeight.BOLD, color=PAL["text"]),
            content=ft.Column(
                [head, list_col, emoji_row, msg_field] +
                ([footer] if footer else []),
                spacing=8, tight=True),
            actions=[ft.TextButton(T("chat_close"),
                                   on_click=_chat_close)],
        )
        open_dialog(page, dlg)

    def build():
        d = data()
        items = []
        for fid in d["incoming"]:
            items.append(ft.Container(
                content=ft.Row(
                    [presence_dot(fid, friend_avatar_widget(fid)),
                     ft.Column([ft.Text(friend_title(fid), color=PAL["text"],
                                        weight=ft.FontWeight.BOLD),
                                ft.Text(f"ID: {fid}", size=11,
                                        color=PAL["text_sec"])],
                               spacing=2, expand=True),
                     ft.IconButton(ft.Icons.CHECK, icon_color="#4FDF8F",
                                   tooltip=T("accept_btn"),
                                   on_click=lambda e, f=fid: accept(f)),
                     ft.IconButton(ft.Icons.CLOSE, icon_color="#FF7B7B",
                                   tooltip=T("deny_btn"),
                                   on_click=lambda e, f=fid: deny(f))],
                    spacing=8),
                bgcolor=PAL["card"], padding=12, border_radius=12, width=420))
        for fr in d["friends"]:
            items.append(ft.Container(
                content=ft.Row(
                    [presence_dot(fr, friend_avatar_widget(fr)),
                     ft.Column(
                         [ft.Text(friend_title(fr), color=PAL["text"],
                                  weight=ft.FontWeight.BOLD),
                          ft.Text(f"ID: {fr}", size=11,
                                  color=PAL["text_sec"]),
                          *( [ft.Text(f"SteamID: "
                                      f"{friend_profile(fr)['steamid']}",
                                      size=11, color=PAL["text_sec"])]
                             if friend_profile(fr) and
                             friend_profile(fr).get("steamid") else [] )],
                         spacing=2),
                     ft.IconButton(ft.Icons.ADD_CIRCLE, icon_color="#4FDF8F",
                                   tooltip="Начать чат",
                                   on_click=lambda e, f=fr: open_chat(f)),
                     ft.IconButton(ft.Icons.CHAT, icon_color=PAL["accent"],
                                   tooltip=T("chat_btn_tt"),
                                   on_click=lambda e, f=fr: open_chat(f)),
                     ft.IconButton(ft.Icons.PERSON, icon_color="#B98CFF",
                                   tooltip="Профиль",
                                   on_click=lambda e, f=fr:
                                       show_profile_card(page, f)),
                     ft.IconButton(ft.Icons.CLOSE, icon_color="#FF7B7B",
                                   tooltip=T("remove_btn"),
                                   on_click=lambda e, f=fr: remove(f))],
                    spacing=8),
                bgcolor=PAL["card"], padding=12, border_radius=12, width=420))
        for fid in d["outgoing"]:
            items.append(ft.Container(
                content=ft.Row([friend_avatar_widget(fid, radius=14),
                                ft.Text(f"{T('sent_pending')} "
                                        f"{friend_title(fid)} ({fid})",
                                        color=PAL["text_sec"],
                                        expand=True),
                                ft.IconButton(ft.Icons.CLOSE,
                                              icon_color="#FF7B7B",
                                              tooltip="Отменить заявку",
                                              on_click=lambda e, f=fid:
                                                  cancel_req(f))],
                               spacing=8),
                bgcolor=PAL["card"], padding=12, border_radius=12, width=420))
        return [
            ft.Text(T("friends_title"), size=26, weight=ft.FontWeight.BOLD,
                    color=PAL["text"]),
            ft.Container(
                content=ft.Row(
                    [ft.Column([ft.Text(T("my_id"),
                                        size=13, color=PAL["text_sec"]),
                                ft.Text(my_friends_id(), size=24,
                                        weight=ft.FontWeight.BOLD,
                                        color=PAL["accent"])],
                               spacing=4),
                     ft.ElevatedButton(T("copy_btn"),
                                       icon=ft.Icons.CONTENT_COPY,
                                       bgcolor=PAL["accent_dim"],
                                       color=ft.Colors.WHITE,
                                       on_click=copy_id)],
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                bgcolor=PAL["card"], padding=16, border_radius=14, width=460),
            ft.Row([add_field,
                    ft.ElevatedButton(T("add_btn"), bgcolor=PAL["accent"],
                                      color=ft.Colors.WHITE,
                                      on_click=add_friend),
                           _info_btn("friends_info_title",
                                     "friends_info_body")],
                   spacing=10),
            status,
            ft.Text("Друзья и приглашения", size=16,
                    weight=ft.FontWeight.BOLD, color=PAL["text"]),
            *(items if items else [
                ft.Text("Пока пусто. Отправь другу свой ID — он введёт его "
                        "у себя, и вы подружитесь.",
                        color=PAL["text_sec"])]),
        ]

    def refresh(e=None):
        d_now = data()
        inc = set(d_now.get("incoming", []))
        if getattr(refresh, "_seen", None) is not None:
            new = inc - refresh._seen
            if new:
                play_notify("friend")
        refresh._seen = inc
        box.controls = build()
        try:
            box.update()
        except Exception:
            pass

    refresh()

    # автооткрытие чата по клику на угловое уведомление
    if PENDING_CHAT_OPEN.get("fid"):
        _fid_pending = PENDING_CHAT_OPEN["fid"]
        PENDING_CHAT_OPEN["fid"] = None

        def _open_pending(fid=_fid_pending):
            time.sleep(0.4)
            try:
                open_chat(fid)
            except Exception:
                pass

        threading.Thread(target=_open_pending, daemon=True).start()

    return box


# ================= 7.51. МУЗЫКА: УМНЫЙ ЗАПУСК =================


def music_installed():
    for exe in ("YandexMusic.exe", "YaMusic.exe"):
        try:
            r = os.popen(f'tasklist /FI "IMAGENAME eq {exe}" /NH').read().lower()
            if exe.lower() in r:
                return True
        except Exception:
            pass
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            k = winreg.OpenKey(hive,
                r"Software\Microsoft\Windows\CurrentVersion\Uninstall")
            for i in range(winreg.QueryInfoKey(k)[0]):
                try:
                    nm = winreg.QueryValueEx(
                        winreg.OpenKey(k, winreg.EnumKey(k, i)),
                        "DisplayName")[0].lower()
                    if "yandex.music" in nm or "яндекс музыка" in nm:
                        return True
                except OSError:
                    pass
        except OSError:
            pass
    return False


def open_music(status_txt=None):
    if music_installed():
        try:
            webbrowser.open("yandexmusic://")
            msg = "Запускаю приложение Яндекс Музыки"
        except Exception:
            webbrowser.open("https://music.yandex.ru")
            msg = "Открыл веб-версию"
    else:
        webbrowser.open("https://music.yandex.ru")
        msg = "Приложение не нашлось — открыл веб-версию"
    if status_txt is not None:
        try:
            status_txt.value = msg
            status_txt.update()
        except Exception:
            pass


# ================= 7.5. АККАУНТ =================
#
# Профиль живёт в settings.json на этом компьютере, а РАЗ в облако
# (Яндекс Диск — папка приложения, Google Drive — appDataFolder).
# Вход настоящий: OAuth-страница сервиса, токен ловится локальным
# мини-сервером на порту OAUTH_PORT.

ACCOUNT_EXPORT_FILE = "profile_backup.json"

# --- КЛЮЧИ: без них вход работать не будет! ---
YANDEX_CLIENT_ID = "66ae7b32c32141809a634dd066fe29af"   # <-- вставь ClientID с oauth.yandex.ru
YANDEX_CLIENT_SECRET = "74a49635f12b4f0ab0e8ba4d697ae7c5"
GOOGLE_CLIENT_ID = "1041644729537-165nbh5nh02um5tl0lfdmhv7ms0cj4bo.apps.googleusercontent.com"   # <-- вставь ClientID с console.cloud.google.com
GOOGLE_CLIENT_SECRET = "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"   # <-- вставь Client Secret оттуда же (тип Desktop app)
SIGHTENGINE_USER = ""   # необязательно: ключи AI-модератора аватаров
SIGHTENGINE_KEY = ""    # sightengine.com — бесплатный тариф
OAUTH_PORT = 8765
AVATAR_FILE = _data_file("avatar.png")
AVATAR_MAX_BYTES = 5 * 1024 * 1024


def sync_steam_avatar(force=False):
    """Аватар аккаунта = фото профиля Steam. Правильный путь по Steam API:
    GetPlayerSummaries возвращает avatarfull — полную ссылку на фото.
    Если пользователь ставил свой аватар (custom_avatar) — не трогаем.
    Скачанное фото проходит ту же проверку контента, что и ручная загрузка."""
    try:
        data = load_settings()
        acc = data.get("account") or {}
        if acc.get("custom_avatar") and not force:
            return
        st = data.get("steam") or {}
        steamid = st.get("steamid") or ""
        url = (st.get("avatar") or "").strip()
        # есть ключ — освежаем профиль: ник и фото в Steam могли смениться
        if steamid and st.get("key"):
            try:
                _sid, _name, fresh, _err = fetch_steam_profile(st.get("key"), steamid)
                if fresh:
                    url = fresh
                    st["avatar"] = fresh
                    save_settings(data)
            except Exception:
                pass  # сеть/ключ недоступны — работаем по сохранённой ссылке
        if not url and steamid:
            _, url = fetch_profile_by_id(steamid)
        if not url or not url.startswith("http"):
            return
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=TIMEOUT_SEC) as resp:
            blob = resp.read()
        if len(blob) > AVATAR_MAX_BYTES:
            return
        tmp = AVATAR_FILE + ".tmp"
        with open(tmp, "wb") as f:
            f.write(blob)
        ok_img, _reason = check_avatar_rules(tmp)
        if not ok_img:
            try:
                os.remove(tmp)
            except Exception:
                pass
            print("Аватар Steam: отклонён проверкой контента")
            return
        try:
            os.makedirs(os.path.dirname(AVATAR_FILE), exist_ok=True)
        except Exception:
            pass
        with open(AVATAR_FILE, "wb") as f:
            f.write(blob)
        try:
            os.remove(tmp)
        except Exception:
            pass
        print("Аватар Steam: обновлён")
    except Exception as e:
        print("Аватар Steam: не удалось синхронизировать (", e, ")")


# ================= 7.4. ВХОД ЧЕРЕЗ САЙТ (OAUTH) =================
#
# Приложение открывает браузер со страницей входа Яндекса/Google, а ответ
# ловит мини-сервером на localhost. Яндекс возвращает токен в #fragment —
# страницу-посредник с маленьким скриптом переправляет его серверу.
# Google работает по кодовому флоу (response_type=code): код обменивается
# на токены, в том числе на долгоживущий refresh_token — вход остаётся
# активным весь сеанс и после перезапуска.

OAUTH_RELAY_HTML = """<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>ContRolleR</title></head>
<body style="background:#14101F;color:#fff;font-family:sans-serif;
display:flex;align-items:center;justify-content:center;height:95vh">
<div id="msg">Передаю данные в ContRolleR…</div>
<script>
(function () {
  var m = window.location.hash.match(/access_token=([^&]+)/);
  var q = new URLSearchParams(window.location.search);
  if (q.get("access_token")) m = q.get("access_token");
  var err = window.location.hash.match(/error=([^&]+)/);
  var el = document.getElementById("msg");
  if (m) {
    fetch("/token?access_token=" + encodeURIComponent(m))
      .then(function () { el.textContent = "Готово! Это окно можно закрыть."; });
  } else if (err) {
    el.textContent = "Вход отменён: " + decodeURIComponent(err[1]);
  } else {
    el.textContent = "Ждём ответ сервиса…";
  }
})();
</script></body></html>
"""


def oauth_login(provider):
    """Открывает страницу входа и ловит ответ.

    Возвращает (access_token, refresh_token, текст_ошибки).
    Оба провайдера — кодовый флоу (response_type=code):
    Яндекс — обмен кода через https://oauth.yandex.ru/token,
    Google — через https://oauth2.googleapis.com/token.
    """
    if provider == "Яндекс":
        if not YANDEX_CLIENT_ID:
            return None, None, ("Вход через Яндекс заработает после регистрации "
                                "приложения: oauth.yandex.ru -> Создать новое "
                                "приложение, доступ «Яндекс Диск REST API», "
                                "redirect http://localhost:%d, ключ вставить в "
                                "YANDEX_CLIENT_ID." % OAUTH_PORT)
        auth_url = ("https://oauth.yandex.ru/authorize?response_type=code"
                    f"&client_id={YANDEX_CLIENT_ID}"
                    f"&redirect_uri=http://localhost:{OAUTH_PORT}")
    else:
        if not GOOGLE_CLIENT_ID or not GOOGLE_CLIENT_SECRET:
            return None, None, ("Вход через Google заработает после регистрации: "
                                "console.cloud.google.com -> OAuth consent screen "
                                "(добавь себя в Test users) -> Credentials -> "
                                "OAuth client ID (тип Desktop app). Ключи вставить "
                                "в GOOGLE_CLIENT_ID и GOOGLE_CLIENT_SECRET.")
        scope = urllib.parse.quote(
            "https://www.googleapis.com/auth/userinfo.profile "
            "https://www.googleapis.com/auth/userinfo.email "
            "https://www.googleapis.com/auth/drive.appdata")
        auth_url = ("https://accounts.google.com/o/oauth2/v2/auth"
                    f"?response_type=code&client_id={GOOGLE_CLIENT_ID}"
                    f"&redirect_uri=http://localhost:{OAUTH_PORT}"
                    f"&scope={scope}"
                    "&access_type=offline&prompt=consent%20select_account")

    holder = {"access_token": None, "refresh_token": None, "error": None}
    done = threading.Event()

    class Relay(http.server.BaseHTTPRequestHandler):
        def _send(self, html):
            blob = html.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(blob)))
            self.end_headers()
            try:
                self.wfile.write(blob)
            except Exception:
                pass

        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if q.get("code"):
                # сервис прислал код — меняем на токены
                # (одинаковый обмен и для Яндекса, и для Google)
                if provider == "Яндекс":
                    token_url = "https://oauth.yandex.ru/token"
                    client_id = YANDEX_CLIENT_ID
                    client_secret = YANDEX_CLIENT_SECRET
                else:
                    token_url = "https://oauth2.googleapis.com/token"
                    client_id = GOOGLE_CLIENT_ID
                    client_secret = GOOGLE_CLIENT_SECRET
                try:
                    body = urllib.parse.urlencode({
                        "code": q["code"][0],
                        "client_id": client_id,
                        "client_secret": client_secret,
                        "redirect_uri": f"http://localhost:{OAUTH_PORT}",
                        "grant_type": "authorization_code",
                    }).encode()
                    data = json.loads(urllib.request.urlopen(
                        urllib.request.Request(token_url, data=body),
                        timeout=TIMEOUT_SEC).read())
                    holder["access_token"] = data.get("access_token")
                    holder["refresh_token"] = data.get("refresh_token")
                    self._send("<html><body style='background:#14101F;color:#fff;"
                               "font-family:sans-serif;padding:40px'>Готово! "
                               "Это окно можно закрыть.</body></html>")
                except Exception as e:
                    holder["error"] = f"Обмен кода не удался: {e}"
                    self._send("<html><body style='background:#14101F;color:#fff;"
                               "font-family:sans-serif;padding:40px'>Не удалось "
                               "получить токен. Закрой окно и попробуй ещё раз."
                               "</body></html>")
                done.set()
                return
            if q.get("access_token"):
                # сюда приходит скрипт со страницы-посредника (Яндекс)
                holder["access_token"] = q["access_token"][0]
                self._send("<html><body style='background:#14101F;color:#fff;"
                           "font-family:sans-serif;padding:40px'>Готово! "
                           "Это окно можно закрыть.</body></html>")
                done.set()
            else:
                self._send(OAUTH_RELAY_HTML)

        def log_message(self, fmt, *args):
            pass

    try:
        server = http.server.HTTPServer(("127.0.0.1", OAUTH_PORT), Relay)
    except OSError:
        return None, None, (f"Порт {OAUTH_PORT} занят — возможно, вход уже открыт. "
                             "Закрой прошлую вкладку входа и попробуй снова.")
    server.timeout = 1

    def serve():
        while not done.is_set():
            server.handle_request()
        server.server_close()

    threading.Thread(target=serve, daemon=True).start()
    webbrowser.open(auth_url)
    done.wait(240)
    try:
        server.server_close()
    except Exception:
        pass
    if holder.get("error"):
        return None, None, holder["error"]
    return holder.get("access_token"), holder.get("refresh_token"), None


def fetch_provider_info(provider, token):
    """Имя и ссылка на аватар из аккаунта сервиса."""
    if provider == "Яндекс":
        req = urllib.request.Request(
            "https://login.yandex.ru/info?format=json",
            headers={"Authorization": f"OAuth {token}"})
        data = json.loads(urllib.request.urlopen(req, timeout=TIMEOUT_SEC).read())
        name = (data.get("display_name") or data.get("real_name")
                or data.get("login") or "Яндекс-игрок")
        avatar_url = ""
        if data.get("default_avatar_id"):
            avatar_url = ("https://avatars.yandex.net/get-yapic/"
                          f"{data['default_avatar_id']}/islands-200")
        return name, avatar_url
    req = urllib.request.Request(
        "https://www.googleapis.com/oauth2/v3/userinfo",
        headers={"Authorization": f"Bearer {token}"})
    data = json.loads(urllib.request.urlopen(req, timeout=TIMEOUT_SEC).read())
    name = data.get("name") or data.get("email") or "Google-игрок"
    return name, data.get("picture") or ""


# ================= 7.6. ОБЛАКО: СОХРАНЕНИЕ ПРОГРЕССА =================
#
# Один файл profile.json в облаке:
#   Яндекс — папка приложения «app:/ContRolleR» на Диске (видна только
#            этому приложению, пользователю не мешает).
#   Google — папка appDataFolder на Google Drive (то же самое).
# Туда кладём профиль (имя, дата, провайдер) и выбранную тему.
# На Яндексе токен живёт долго; у Google есть refresh_token — приложение
# само обновляет access_token, когда тот протухает.

CLOUD_DIR = "app:/ContRolleR"      # папка приложения на Диске Яндекса
CLOUD_FILE = "profile.json"


def save_token(provider, token_dict):
    d = load_settings()
    d["tokens"] = d.get("tokens", dict()) or dict()
    d["tokens"][provider] = token_dict
    save_settings(d)


def provider_token(provider):
    """Access-токен провайдера из настроек (или пустая строка)."""
    t = (load_settings().get("tokens", dict()) or dict()).get(provider)
    if isinstance(t, dict):
        return t.get("access_token") or ""
    return t or ""   # на случай старого формата (просто строка)


def cloud_blob():
    """Всё, что надо увезти в облако: профиль + тема."""
    return json.dumps({
        "account": load_settings().get("account", dict()),
        "theme": load_settings().get("theme"),
    }, ensure_ascii=False).encode("utf-8")


def cloud_restore(blob):
    """Мягко вливаем облако в локальные настройки: локальное значение
    сильнее — облако лишь восполняет пустые места."""
    try:
        data = json.loads(blob.decode("utf-8"))
    except Exception:
        return False
    d = load_settings()
    changed = False
    for key in ("account", "theme"):
        if data.get(key) and not d.get(key):
            d[key] = data[key]
            changed = True
    if changed:
        save_settings(d)
    return changed


# --- Яндекс Диск (REST API, только OAuth) ---
def yandex_put(token, blob):
    # 1. создаём папку приложения (409 = уже существует, это норма)
    req = urllib.request.Request(
        "https://cloud-api.yandex.net/v1/disk/resources?path="
        + urllib.parse.quote(CLOUD_DIR), method="PUT",
        headers={"Authorization": f"OAuth {token}"})
    try:
        urllib.request.urlopen(req, timeout=TIMEOUT_SEC)
    except urllib.error.HTTPError as e:
        if e.code != 409:
            raise
    # 2. получаем ссылку загрузки и заливаем файл
    path = urllib.parse.quote(CLOUD_DIR + "/" + CLOUD_FILE)
    req = urllib.request.Request(
        f"https://cloud-api.yandex.net/v1/disk/resources/upload"
        f"?overwrite=true&path={path}",
        headers={"Authorization": f"OAuth {token}"})
    href = json.loads(urllib.request.urlopen(req, timeout=TIMEOUT_SEC).read())["href"]
    urllib.request.urlopen(
        urllib.request.Request(href, data=blob, method="PUT"),
        timeout=TIMEOUT_SEC)


def yandex_get(token):
    path = urllib.parse.quote(CLOUD_DIR + "/" + CLOUD_FILE)
    req = urllib.request.Request(
        f"https://cloud-api.yandex.net/v1/disk/resources/download?path={path}",
        headers={"Authorization": f"OAuth {token}"})
    href = json.loads(urllib.request.urlopen(req, timeout=TIMEOUT_SEC).read())["href"]
    return urllib.request.urlopen(href, timeout=TIMEOUT_SEC).read()


# --- Google Drive (папка приложения appDataFolder) ---
def google_refresh(refresh_token):
    body = urllib.parse.urlencode({
        "client_id": GOOGLE_CLIENT_ID,
        "client_secret": GOOGLE_CLIENT_SECRET,
        "refresh_token": refresh_token,
        "grant_type": "refresh_token",
    }).encode()
    data = json.loads(urllib.request.urlopen(
        urllib.request.Request("https://oauth2.googleapis.com/token", data=body),
        timeout=TIMEOUT_SEC).read())
    return data.get("access_token")


def google_token():
    """Живой access_token Google: из настроек или по refresh_token."""
    t = (load_settings().get("tokens", dict()) or dict()).get("Google") or dict()
    if t.get("access_token") and t.get("exp", 0) > time.time() + 60:
        return t["access_token"]
    if t.get("refresh_token") and GOOGLE_CLIENT_SECRET:
        at = google_refresh(t["refresh_token"])
        if at:
            save_token("Google", {**t, "access_token": at,
                                  "exp": time.time() + 3500})
            return at
    return provider_token("Google") or None


def google_put(token, blob):
    b = "----ContRolleR" + str(int(time.time() * 1000))
    meta = json.dumps({"name": CLOUD_FILE, "parents": ["appDataFolder"]})
    body = (f"--{b}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n"
            f"{meta}\r\n--{b}\r\nContent-Type: application/octet-stream\r\n\r\n"
            ).encode() + blob + f"\r\n--{b}--\r\n".encode()
    req = urllib.request.Request(
        "https://www.googleapis.com/upload/drive/v3/files?uploadType=multipart",
        data=body, method="POST",
        headers={"Authorization": f"Bearer {token}",
                 "Content-Type": f"multipart/related; boundary={b}"})
    urllib.request.urlopen(req, timeout=TIMEOUT_SEC)


def google_get(token):
    q = urllib.parse.quote(f"name = '{CLOUD_FILE}' and trashed = false")
    req = urllib.request.Request(
        f"https://www.googleapis.com/drive/v3/files?q={q}&spaces=appDataFolder"
        f"&fields=files(id)", headers={"Authorization": f"Bearer {token}"})
    files = json.loads(urllib.request.urlopen(req, timeout=TIMEOUT_SEC).read()).get("files", [])
    if not files:
        return None
    fid = files[0]["id"]
    req = urllib.request.Request(
        f"https://www.googleapis.com/drive/v3/files/{fid}?alt=media",
        headers={"Authorization": f"Bearer {token}"})
    return urllib.request.urlopen(req, timeout=TIMEOUT_SEC).read()


def cloud_sync(provider):
    """Сохраняем прогресс в облако. Возвращает текст для статус-строки."""
    try:
        if provider == "Яндекс":
            token = provider_token("Яндекс")
            if not token:
                return "Сначала войди через Яндекс"
            yandex_put(token, cloud_blob())
        else:
            token = google_token()
            if not token:
                return "Сначала войди через Google"
            google_put(token, cloud_blob())
        print(f"Облако: профиль сохранён ({provider})")
        return f"Прогресс сохранён в {provider} ✔"
    except urllib.error.HTTPError as e:
        print("Облако: ошибка сохранения:", e)
        if e.code == 401:
            return "Токен не принят — войди заново"
        return f"Облако недоступно: HTTP {e.code}"
    except Exception as e:
        print("Облако: ошибка сохранения:", e)
        return f"Облако недоступно: {e}"


def cloud_restore_on_start():
    """При запуске подтягиваем профиль из облака, если вход уже был."""
    try:
        tokens = load_settings().get("tokens", dict()) or dict()
        if provider_token("Яндекс"):
            cloud_restore(yandex_get(provider_token("Яндекс")))
            return
        g = tokens.get("Google") or dict()
        if g.get("refresh_token") or g.get("access_token"):
            at = google_token()
            if at:
                blob = google_get(at)
                if blob:
                    cloud_restore(blob)
    except Exception as e:
        print("Облако: восстановление пропущено (", e, ") — стартуем локально")


def check_avatar_rules(path):
    """True — аватар можно ставить, False — нарушение правил.
    Без ключей работает грубый локальный предфильтр; с ключами
    Sightengine ловит обнажёнку и жёсткий контент по-настоящему."""
    if SIGHTENGINE_USER and SIGHTENGINE_KEY:
        try:
            return _sightengine_verdict(path)
        except Exception:
            pass  # сеть недоступна — остаётся локальная проверка
    try:
        from PIL import Image
    except Exception:
        return True, ""
    try:
        img = Image.open(path).convert("RGB").resize((64, 64))
        pix = list(img.getdata())
        # однотонные картинки (логотипы, плашки, заливки) не «телесные»:
        # у фотографии всегда есть перепады яркости, у заливки — нет
        lum = [sum(p) / 3 for p in pix]
        mean = sum(lum) / max(1, len(lum))
        var = sum((v - mean) ** 2 for v in lum) / max(1, len(lum))
        if var < 100:
            return True, ""
        skin = 0
        for r, g, b in pix:
            if (r > 95 and g > 40 and b > 20 and r > g and r > b
                    and (r - min(g, b)) > 15):
                skin += 1
        if skin / max(1, len(pix)) > 0.55:
            return False, "слишком много телесного"
        return True, ""
    except Exception:
        return True, ""


def _sightengine_verdict(path):
    boundary = "----ContRolleR" + str(int(time.time() * 1000))
    with open(path, "rb") as f:
        blob = f.read()
    body = (f"--{boundary}\r\n"
            "Content-Disposition: form-data; name=\"media\"; "
            "filename=\"avatar.png\"\r\n"
            "Content-Type: application/octet-stream\r\n\r\n").encode() \
        + blob + f"\r\n--{boundary}--\r\n".encode()
    url = ("https://api.sightengine.com/1/check?models=nudity-2.1,gore-2.0"
           f"&api_user={SIGHTENGINE_USER}&api_secret={SIGHTENGINE_KEY}")
    req = urllib.request.Request(
        url, data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    data = json.loads(urllib.request.urlopen(req, timeout=25).read())
    if data.get("status") != "success":
        return True, ""
    nud = data.get("nudity", {}) or {}
    if nud.get("sexual_activity", 0) > 0.5 or nud.get("porn", 0) > 0.5:
        return False, "запрещённый контент"
    gore = data.get("gore", {}) or {}
    if gore.get("prob", 0) > 0.6:
        return False, "жёсткий контент"
    return True, ""


def _cache_stats():
    try:
        with open(CACHE_FILE, "r", encoding="utf-8") as f:
            games = json.load(f).get("games", list())
        return len(games), sum(int(g.get("hours", 0)) for g in games)
    except Exception:
        return 0, 0


def build_account_view(page):
    status = ft.Text("", size=12, color=PAL["text_sec"],
                     text_align=ft.TextAlign.CENTER)
    name_field = ft.TextField(
        label="Как тебя звать?", width=300,
        border_color=ft.Colors.with_opacity(0.2, PAL["text"]),
        color=PAL["text"],
    )

    def save_account(acc):
        data = load_settings()
        data["account"] = acc
        save_settings(data)

    def pick_provider(p):
        d = load_settings()
        d["provider"] = p
        if d.get("account"):
            d["account"]["provider"] = p
        save_settings(d)
        redraw()

    def set_msg(text):
        status.value = text
        try:
            status.update()
        except Exception:
            pass

    def avatar_view(name):
        shadow = ft.BoxShadow(blur_radius=14,
                              color=ft.Colors.with_opacity(0.35, PAL["accent"]),
                              offset=ft.Offset(0, 4))
        if os.path.exists(AVATAR_FILE):
            try:
                with open(AVATAR_FILE, "rb") as f:
                    b64 = base64.b64encode(f.read()).decode()
                return ft.Container(
                    width=96, height=96, border_radius=48,
                    content=ft.Image(src_base64=b64, width=96, height=96,
                                     fit=ft.ImageFit.COVER, border_radius=48),
                    shadow=shadow,
                )
            except Exception:
                pass
        # локального файла нет — показываем фото прямо со Steam
        try:
            st = load_settings().get("steam") or {}
            url = (st.get("avatar") or "").strip()
            if url.startswith("http"):
                return ft.Container(
                    width=96, height=96, border_radius=48,
                    content=ft.Image(src=url, width=96, height=96,
                                     fit=ft.ImageFit.COVER, border_radius=48),
                    shadow=shadow,
                )
        except Exception:
            pass
        return ft.Container(
            width=96, height=96, border_radius=48,
            bgcolor=PAL["accent"], alignment=ft.alignment.center,
            content=ft.Text((name or "?")[:1].upper(), size=42,
                            weight=ft.FontWeight.BOLD, color=ft.Colors.WHITE),
            shadow=shadow,
        )

    def stat_box(label, value):
        return ft.Container(
            content=ft.Column(
                [
                    ft.Text(value, size=20, weight=ft.FontWeight.BOLD,
                            color=PAL["text"]),
                    ft.Text(label, size=11, color=PAL["text_sec"],
                            text_align=ft.TextAlign.CENTER),
                ],
                horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=2,
            ),
            width=170, padding=10, border_radius=10, bgcolor=PAL["sidebar"],
        )

    def create_profile(e=None):
        name = (name_field.value or "").strip()
        if not name:
            set_msg("Введи хотя бы выдуманное имя :)")
            return
        save_account({"name": name, "created": time.strftime("%d.%m.%Y"),
                      "provider": load_settings().get("provider", "локально")})
        set_msg(cloud_sync(load_settings().get("provider", "Яндекс")))
        redraw()

    name_field.on_submit = create_profile

    def do_login(provider):
        def work():
            set_msg(f"Открываю страницу входа {provider}…")
            access, refresh, err = oauth_login(provider)
            if not access and not refresh:
                set_msg(err or "Вход не удался — попробуй ещё раз")
                return
            set_msg("Получаю имя и аватар…")
            pname, avatar_url = "", ""
            if access:
                try:
                    pname, avatar_url = fetch_provider_info(provider, access)
                except Exception:
                    pass
            acc = load_settings().get("account") or {}
            if not acc.get("created"):
                acc["created"] = time.strftime("%d.%m.%Y")
            if pname and not acc.get("custom_name"):
                acc["name"] = pname
            acc["provider"] = provider
            acc["via_site"] = True
            save_account(acc)
            if avatar_url:
                try:
                    req = urllib.request.Request(
                        avatar_url, headers={"User-Agent": "Mozilla/5.0"})
                    with urllib.request.urlopen(req, timeout=TIMEOUT_SEC) as resp:
                        blob = resp.read()
                    if len(blob) <= AVATAR_MAX_BYTES:
                        with open(AVATAR_FILE, "wb") as f:
                            f.write(blob)
                except Exception:
                    pass
            # сохраняем токены: теперь вход жив весь сеанс и после перезапуска
            save_token(provider, {
                "access_token": access or "",
                "refresh_token": refresh or "",
                "exp": time.time() + 3500 if access else 0,
            })
            d = load_settings()
            d["provider"] = provider
            save_settings(d)
            set_msg("Синхронизирую прогресс…")
            set_msg(cloud_sync(provider))
            redraw()

        threading.Thread(target=work, daemon=True).start()

    def on_avatar_picked(e: ft.FilePickerResultEvent):
        if not e.files:
            return
        path = e.files[0].path
        if not path:
            return
        try:
            if os.path.getsize(path) > AVATAR_MAX_BYTES:
                set_msg("Файл больше 5 МБ — выбери поменьше :)")
                return
            ok, _reason = check_avatar_rules(path)
            if not ok:
                set_msg("Упс..вы нарушаете правила, смените аватар!")
                redraw()
                return
            with open(path, "rb") as f:
                blob = f.read()
            with open(AVATAR_FILE, "wb") as f:
                f.write(blob)
            acc = load_settings().get("account") or {}
            acc["custom_avatar"] = True
            save_account(acc)
            set_msg("Аватар обновлён!")
            redraw()
        except Exception as ex:
            set_msg(f"Не получилось: {ex}")

    def pick_avatar(e=None):
        if not getattr(page, "_avatar_picker", None):
            page._avatar_picker = ft.FilePicker(on_result=on_avatar_picked)
            page.overlay.append(page._avatar_picker)
            try:
                page.update()
            except Exception:
                pass
        page._avatar_picker.pick_files(
            dialog_title="Выбери аватар (PNG/JPG/WebP, до 5 МБ)",
            allowed_extensions=["png", "jpg", "jpeg", "webp"],
            allow_multiple=False,
        )

    def drop_avatar(e=None):
        if os.path.exists(AVATAR_FILE):
            try:
                os.remove(AVATAR_FILE)
            except Exception:
                pass
        acc = load_settings().get("account") or {}
        acc.pop("custom_avatar", None)
        save_account(acc)
        try:
            sync_steam_avatar()   # сразу возвращаем фото из Steam
        except Exception:
            pass
        set_msg("Аватар убран — вернётся фото из Steam")
        redraw()

    def logout(e=None):
        save_account({})
        # токены оставляем: при следующем входе не придётся заново логиниться
        if os.path.exists(AVATAR_FILE):
            try:
                os.remove(AVATAR_FILE)
            except Exception:
                pass
        set_msg("Профиль удалён (в облаке копия осталась)")
        redraw()

    def do_export(e=None):
        acc = load_settings().get("account") or {}
        if not acc.get("name"):
            set_msg("Сначала создай профиль")
            return
        try:
            with open(ACCOUNT_EXPORT_FILE, "w", encoding="utf-8") as f:
                json.dump(acc, f, ensure_ascii=False)
        except Exception as ex:
            set_msg(f"Не получилось: {ex}")
            return
        # файл готов + заодно сохраняем в облако выбранным способом
        set_msg(cloud_sync(load_settings().get("provider", "Яндекс")))

    def do_import(e=None):
        try:
            with open(ACCOUNT_EXPORT_FILE, "r", encoding="utf-8") as f:
                acc = json.load(f)
            if not acc.get("name"):
                raise ValueError("в файле нет профиля")
            acc["imported"] = True
            save_account(acc)
            redraw()
        except Exception as ex:
            set_msg(f"Не получилось: {ex}")

    def cloud_sync_btn(e=None):
        def work():
            set_msg("Сохраняю прогресс…")
            set_msg(cloud_sync(load_settings().get("provider", "Яндекс")))
        threading.Thread(target=work, daemon=True).start()

    def build_body():
        acc = load_settings().get("account") or {}
        name = acc.get("name", "")
        header = ft.Text("Аккаунт", size=26, weight=ft.FontWeight.BOLD,
                         color=PAL["text"])

        provider_now = (load_settings().get("provider")
                        or acc.get("provider") or "локально")
        provider_label = ft.Text(
            f"Сейчас: {provider_now}. Прогресс сохраняется в облако "
            f"{provider_now if provider_now != 'локально' else 'Яндекс/Google'} "
            "и восстанавливается при запуске на любом компьютере.",
            size=12, color=PAL["text_sec"],
            text_align=ft.TextAlign.CENTER, width=460,
        )

        def provider_btn(label):
            active = provider_now == label
            return ft.ElevatedButton(
                label,
                bgcolor=PAL["accent"] if active else PAL["accent_dim"],
                color=ft.Colors.WHITE,
                on_click=lambda e, p=label: pick_provider(p),
            )

        provider_card = ft.Container(
            content=ft.Column(
                [
                    ft.Text("Где хранить профиль", size=16,
                            weight=ft.FontWeight.BOLD, color=PAL["text"]),
                    provider_label,
                    ft.Row(
                        [provider_btn("Яндекс"), provider_btn("Google")],
                        alignment=ft.MainAxisAlignment.CENTER, spacing=10,
                    ),
                ],
                spacing=6,
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            bgcolor=PAL["card"], padding=16, border_radius=14,
            shadow=ft.BoxShadow(blur_radius=14,
                                color=ft.Colors.with_opacity(0.25, PAL["accent"]),
                                offset=ft.Offset(0, 4)),
        )

        login_row = ft.Row(
            [
                ft.ElevatedButton(
                    "Войти через Яндекс",
                    icon=ft.Icons.LOGIN,
                    bgcolor=PAL["accent_dim"], color=ft.Colors.WHITE,
                    on_click=lambda e: do_login("Яндекс")),
                ft.ElevatedButton(
                    "Войти через Google",
                    icon=ft.Icons.LOGIN,
                    bgcolor=PAL["accent_dim"], color=ft.Colors.WHITE,
                    on_click=lambda e: do_login("Google")),
            ],
            alignment=ft.MainAxisAlignment.CENTER, spacing=10,
        )
        login_hint = ft.Text(
            "Откроется официальная страница входа сервиса (тот самый экран "
            "«Уверены, что хотите продолжить?»). Приложение получит имя, "
            "аватар и право сохранять прогресс в вашем облаке.",
            size=12, color=PAL["text_sec"],
            text_align=ft.TextAlign.CENTER, width=460,
        )

        if not name:
            return ft.Column(
                [
                    header,
                    provider_card,
                    ft.Container(height=8),
                    login_row,
                    login_hint,
                    ft.Row(
                        [ft.Text("— или создай профиль без входа —",
                                 size=12, color=PAL["text_sec"])],
                        alignment=ft.MainAxisAlignment.CENTER,
                    ),
                    avatar_view(""),
                    ft.Row(
                        [name_field,
                         ft.ElevatedButton("Создать", bgcolor=PAL["accent_dim"],
                                           color=ft.Colors.WHITE,
                                           on_click=create_profile),
                         _info_btn("create_info_title",
                                   "create_info_body")],
                        alignment=ft.MainAxisAlignment.CENTER, spacing=10,
                    ),
                    status,
                ],
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                spacing=12,
            )

        via = " · вход через сайт" if acc.get("via_site") else ""
        games_n, hours_n = _cache_stats()
        theme_name = PALETTES.get(load_settings().get("theme", "dark"),
                                  PALETTES["dark"])["name"]
        # --- смена ника (доступна всем) ---
        nick_field = ft.TextField(
            label="Новый ник", width=220,
            border_color=ft.Colors.with_opacity(0.2, PAL["text"]),
            color=PAL["text"],
        )

        def change_name(e=None):
            new = (nick_field.value or "").strip()
            if not new:
                set_msg("Введи новый ник")
                return
            if len(new) > 32:
                set_msg("Ник слишком длинный — до 32 символов")
                return
            acc2 = load_settings().get("account") or {}
            acc2["name"] = new
            acc2["custom_name"] = True
            save_account(acc2)
            set_msg(cloud_sync(load_settings().get("provider", "Яндекс")))
            redraw()

        return ft.Column(
            [
                header,
                provider_card,
                avatar_view(name),
                build_stats_card() or ft.Container(height=1),
                ft.Text(name, size=24, weight=ft.FontWeight.BOLD,
                        color=PAL["text"]),
                ft.Text(f"Профиль с {acc.get('created', '—')}{via}",
                        size=12, color=PAL["text_sec"]),
                ft.Container(height=6),
                ft.Row(
                    [nick_field,
                     ft.ElevatedButton("Сменить ник",
                                       bgcolor=PAL["accent_dim"],
                                       color=ft.Colors.WHITE,
                                       on_click=change_name)],
                    alignment=ft.MainAxisAlignment.CENTER, spacing=10,
                ),
                ft.Container(
                    content=ft.Row(
                        [stat_box("Игр в библиотеке", str(games_n)),
                         stat_box("Часов наиграно", str(hours_n)),
                         stat_box("Тема", theme_name)],
                        alignment=ft.MainAxisAlignment.CENTER, spacing=12,
                    ),
                    bgcolor=PAL["card"], padding=16, border_radius=14,
                    shadow=ft.BoxShadow(
                        blur_radius=16,
                        color=ft.Colors.with_opacity(0.25, PAL["accent"]),
                        offset=ft.Offset(0, 4),
                    ),
                ),
                ft.ElevatedButton(
                    "Сохранить прогресс в облако",
                    icon=ft.Icons.CLOUD_UPLOAD,
                    bgcolor=PAL["accent"], color=ft.Colors.WHITE,
                    on_click=cloud_sync_btn,
                ),
                ft.Row(
                    [
                        ft.ElevatedButton("Сменить аватар",
                                          icon=ft.Icons.IMAGE,
                                          bgcolor=PAL["accent_dim"],
                                          color=ft.Colors.WHITE,
                                          on_click=pick_avatar),
                        ft.OutlinedButton("Убрать аватар", on_click=drop_avatar),
                        _info_btn("profile_info_title",
                                  "profile_info_body"),
                    ],
                    alignment=ft.MainAxisAlignment.CENTER, spacing=10,
                ),
                ft.Row(
                    [
                        ft.ElevatedButton("Экспорт профиля",
                                          icon=ft.Icons.SAVE_ALT,
                                          bgcolor=PAL["accent_dim"],
                                          color=ft.Colors.WHITE,
                                          on_click=do_export),
                        ft.ElevatedButton("Импорт профиля",
                                          icon=ft.Icons.UPLOAD,
                                          bgcolor=PAL["accent_dim"],
                                          color=ft.Colors.WHITE,
                                          on_click=do_import),
                        ft.OutlinedButton("Выйти", on_click=logout),
                    ],
                    alignment=ft.MainAxisAlignment.CENTER, spacing=10,
                ),
                status,
            ],
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            spacing=12,
        )

    body = ft.Container(content=build_body(), expand=True)

    def redraw():
        body.content = build_body()
        try:
            body.update()
        except Exception:
            pass

    return body

# ================= 7.7 ОБНОВЛЕНИЯ =================

def build_updates_view(page, refresh_badge=None):
    status = ft.Text("", size=14, color=PAL["text_sec"],
                     text_align=ft.TextAlign.CENTER)
    bar = ft.ProgressBar(width=320, visible=False, color=PAL["accent"])
    offer = ft.Container(visible=False)

    def safe_update():
        try:
            status.update()
            offer.update()
            bar.update()
        except Exception:
            pass

    def set_progress(got, total):
        if total:
            bar.value = min(1.0, got / total)
        try:
            bar.update()
        except Exception:
            pass

    def show_offer(manifest):
        size_txt = updater.human_size(updater.pick_size(manifest))
        offer.content = ft.Container(
            width=430,
            bgcolor=PAL["card"],
            border_radius=16,
            padding=20,
            content=ft.Column(
                [
                    ft.Text("Обновить?", size=20, weight=ft.FontWeight.BOLD,
                            color=PAL["text"], text_align=ft.TextAlign.CENTER),
                    ft.Text(f"Версия {manifest.get('version')} — у тебя {APP_VERSION}",
                            size=13, color=PAL["text_sec"],
                            text_align=ft.TextAlign.CENTER),
                    ft.Text("Место в памяти: " + (size_txt or "размер уточняется"),
                            size=13, color=PAL["text_sec"],
                            text_align=ft.TextAlign.CENTER),
                    ft.Container(height=6),
                    ft.ElevatedButton("Обновить", bgcolor=PAL["accent"],
                                      color=ft.Colors.WHITE, on_click=do_update),
                ],
                horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=5,
            ),
        )
        offer.visible = True

    def do_check(e=None):
        if not updater.UPDATE_PUBLIC:
            return
        status.value = "Проверяю…"
        offer.visible = False
        safe_update()

        def work():
            try:
                manifest = updater.check_update(updater.UPDATE_PUBLIC, APP_VERSION)
            except Exception as ex:
                status.value = f"Проверка не удалась: {ex}"
                safe_update()
                return
            UPDATE_STATE["available"] = manifest
            if refresh_badge:
                refresh_badge()
            if not manifest:
                status.value = "У тебя последняя версия ✔"
            else:
                status.value = "Доступно новое обновление"
                show_offer(manifest)
            safe_update()

        page.run_thread(work)

    def do_update(e=None):
        manifest = UPDATE_STATE.get("available")
        if not manifest:
            return
        status.value = "Скачиваю обновление…"
        bar.visible = True
        bar.value = 0.0 if manifest.get("size_bytes") else None
        safe_update()

        def work():
            try:
                new_exe = updater.download_update(
                    updater.UPDATE_PUBLIC, manifest, updater.temp_path(),
                    set_progress)
            except Exception as ex:
                status.value = f"Не удалось скачать: {ex}"
                bar.visible = False
                safe_update()
                return
            status.value = "Готовлю перезапуск…"
            try:
                status.update()
            except Exception:
                pass
            updater.save_notes(manifest)
            data = load_settings()
            data["just_updated"] = manifest.get("version", "")
            save_settings(data)
            time.sleep(0.7)
            if not updater.apply_and_restart(new_exe):
                bar.visible = False
                status.value = ("Обновление скачано в папку temp Windows. "
                                "Запусти его вручную (файл ContRolleR_new.exe).")
                safe_update()

        page.run_thread(work)

    def initial_check():
        if updater.UPDATE_PUBLIC:
            time.sleep(0.4)
            do_check()

    page.run_thread(initial_check)

    column = ft.Column(
        [
            ft.Container(height=30),
            ft.Icon(ft.Icons.UPDATE, size=48, color=PAL["accent"]),
            ft.Text("Обновления", size=26, weight=ft.FontWeight.BOLD,
                    color=PAL["text"]),
            ft.Text(f"Текущая версия: {APP_VERSION}", size=13,
                    color=PAL["text_sec"]),
            ft.Container(height=14),
            ft.ElevatedButton("Проверить обновления", bgcolor=PAL["accent"],
                              color=ft.Colors.WHITE, on_click=do_check),
            ft.Container(height=10),
            offer,
            status,
            bar,
        ],
        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
        spacing=8,
        expand=True,
    )
    return column


def cleanup_old_version():
    """После успешного запуска новой версии удаляем резервные .old-копии
    безвозвратно. Работает только в exe-сборке: если обновление скачалось
    битым и новое приложение не стартует, .old останется для ручного отката.
    Питон-версии (python main.py) откат не нужен — её не трогаем."""
    if not getattr(sys, "frozen", False):
        return
    folder = os.path.dirname(sys.executable)
    for name in ("ContRolleR.exe.old", "ContRolleR_onefile.exe.old"):
        path = os.path.join(folder, name)
        if os.path.exists(path):
            try:
                os.remove(path)
                print("Удалена старая версия:", name)
            except OSError:
                pass  # файл ещё занят — попробуем при следующем запуске


def show_changelog(page, notes):
    """Плашка «Что нового?» поверх интерфейса — как в CS2.

    Закрывается тремя способами: кнопка «Понятно», клик по затемнению
    вокруг карточки (в том числе по самой карточке) и клавиша Esc.
    Кнопка входит в колонку сразу при её создании — раньше она
    добавлялась в уже созданную колонку и не рисовалась, из-за чего
    закрыть плашку было невозможно."""
    holder = {"overlay": None}

    def close(e=None):
        ov = holder.get("overlay")
        if ov is not None and ov in page.overlay:
            page.overlay.remove(ov)
            try:
                page.update()
            except Exception:
                pass

    rows = [
        ft.Text("Что нового?", size=20, weight=ft.FontWeight.BOLD,
                color=PAL["text"]),
        ft.Text(f"Версия {notes.get('version', APP_VERSION)}", size=12,
                color=PAL["text_sec"]),
        ft.Container(height=8),
    ]
    if notes.get("added"):
        rows.append(ft.Text("Добавлено", size=14,
                            weight=ft.FontWeight.W_600, color=PAL["text"]))
        rows += [ft.Text("• " + s, size=13, color=PAL["text"])
                 for s in notes["added"]]
        rows.append(ft.Container(height=6))
    if notes.get("changed"):
        rows.append(ft.Text("Изменено", size=14,
                            weight=ft.FontWeight.W_600, color=PAL["text"]))
        rows += [ft.Text("• " + s, size=13, color=PAL["text"])
                 for s in notes["changed"]]
    rows.append(ft.Container(height=8))
    rows.append(ft.ElevatedButton("Понятно", bgcolor=PAL["accent"],
                                  color=ft.Colors.WHITE, on_click=close))

    overlay = ft.Container(
        content=ft.Container(
            content=ft.Column(rows, spacing=4, tight=True),
            bgcolor=PAL["card"], border_radius=16, padding=20, width=420,
        ),
        alignment=ft.alignment.center,
        bgcolor=ft.Colors.with_opacity(0.6, "#000000"),
        expand=True,
        on_click=close,          # клик мимо карточки тоже закрывает
        ink=False,
    )
    holder["overlay"] = overlay

    # Esc закрывает плашку, не мешая остальным горячим клавишам
    prev_key = page.on_keyboard_event

    def on_key(e: ft.KeyboardEvent):
        if e.key == "Escape":
            close()
        elif prev_key is not None:
            prev_key(e)

    page.on_keyboard_event = on_key

    page.overlay.append(overlay)
    page.update()


# ================= 8. ЗАКРЫТИЕ ОКНА (Alt+F4 и крестик) =================
#
# Alt+F4 больше не оставляет «мёртвый» процесс в Диспетчере задач:
#   * перехватываем команду закрытия (prevent_close = True);
#   * даём пользователю 3 секунды: если он вернулся к окну (событие
#     focus) — закрытие отменяется;
#   * если актива нет — закрываем окно через destroy(), а через 2
#     секунды добиваем процесс os._exit(0): даже если Flet 0.28.3
#     тормозит с завершением, из Диспетчера задач процесс исчезнет.

CLOSE_GRACE_SEC = 0.0     # актив больше не ждём: закрытие мгновенное
CLOSE_KILL_SEC = 0.2      # короткое добивание процесса после destroy()


def setup_close_guard(page: ft.Page):
    state = {"closing": False, "seen": False}

    def is_close_event(e):
        # в разных версиях Flet признак закрытия приходит в разных полях:
        #  - page.window.on_event: e.type — enum WindowEventType.CLOSE;
        #  - page.on_window_event: e.data — строка "close".
        for value in (getattr(e, "type", None),
                      getattr(e, "data", None),
                      getattr(e, "name", None)):
            text = ""
            try:
                text = str(value or "").lower()
            except Exception:
                text = ""
            if "close" in text:
                return True
        return False

    def is_focus_event(e):
        for value in (getattr(e, "type", None),
                      getattr(e, "data", None),
                      getattr(e, "name", None)):
            try:
                text = str(value or "").lower()
            except Exception:
                text = ""
            if "focus" in text and "unfocus" not in text and "blur" not in text:
                return True
        return False

    def hard_kill():
        # страховка: Flet 0.28.3 иногда не завершает процесс сам
        time.sleep(CLOSE_KILL_SEC)
        os._exit(0)

    def finish():
        try:
            time_add_now()
        except Exception:
            pass
        try:
            page.window.destroy()
        except Exception:
            pass
        # в любом случае добиваем процесс принудительно
        try:
            threading.Thread(target=hard_kill, daemon=True).start()
        except Exception:
            os._exit(0)

    def on_win(e):
        try:
            if is_close_event(e):
                if state["closing"]:
                    return
                state["closing"] = True
                state["seen"] = False
                try:
                    page.run_thread(waiter)
                except Exception:
                    threading.Thread(target=waiter, daemon=True).start()
            elif state["closing"] and is_focus_event(e):
                # пользователь вернулся к окну — отменяем закрытие
                state["seen"] = True
        except Exception as ex:
            print("Ошибка обработчика закрытия окна:", ex)

    def waiter():
        deadline = time.time() + CLOSE_GRACE_SEC
        while time.time() < deadline:
            if state["seen"]:
                state["closing"] = False
                return
            time.sleep(0.1)
        if state["seen"]:
            state["closing"] = False
            return
        finish()

    try:
        page.window.prevent_close = True
    except Exception as ex:
        print("Не удалось включить контроль закрытия окна:", ex)

    # события окна в разных версиях Flet приходят в разные места —
    # регистрируем обработчик везде, где он есть (без break)
    for obj, attr in ((page.window, "on_event"), (page, "on_window_event")):
        try:
            setattr(obj, attr, on_win)
        except Exception:
            print("Не удалось зарегистрировать", attr)


# ================= 9. ГЛАВНОЕ ОКНО =================

def main(page: ft.Page):
    PAGE_HOLDER["page"] = page   # для установщика: диалоги и панель прогресса
    # иконка окна приложения (настоящий ICO, собранный из icon.png;
    # при сборке добавляется внутрь exe флагом --add-data)
    page.window.icon = resource_path("icon_real.ico")

    page.title = "ContRolleR"
    page.theme_mode = ft.ThemeMode.DARK
    page.padding = 0

    # Alt+F4: 3 секунды на актив, иначе процесс снимается с задачи
    setup_close_guard(page)

    # --- миграция старых данных в единую папку ---
    migrate_legacy_data()

    # --- облако: до всего остального пробуем восстановить профиль ---
    cloud_restore_on_start()
    apply_level_grants()      # вечные коды и уровни по SteamID
    friends_bootstrap()

    # --- аватар Steam: подтягиваем фото профиля в фоне ---
    threading.Thread(target=sync_steam_avatar, daemon=True).start()

    # --- загрузочный экран (splash) ---
    splash_text = ft.Text("", size=16, color=ft.Colors.WHITE70,
                          text_align=ft.TextAlign.CENTER, width=420)
    splash_bar = ft.ProgressBar(width=280, color=ft.Colors.WHITE, value=0,
                                bgcolor=ft.Colors.with_opacity(0.15, ft.Colors.WHITE))

    # --- логотип: из icon_real.ico (разбирается прямо в коде) ---
    icon_b64 = ico_png_b64()
    if icon_b64:
        splash_icon = ft.Image(
            src_base64=icon_b64,
            width=170, height=170, fit=ft.ImageFit.CONTAIN, border_radius=26,
            animate_scale=ft.Animation(450, ft.AnimationCurve.EASE_IN_OUT),
        )
    else:
        splash_icon = ft.Icon(ft.Icons.SPORTS_ESPORTS, size=130,
                              color="#B39DFF")

    icon_glow = ft.Container(
        content=splash_icon,
        border_radius=26,
        shadow=ft.BoxShadow(
            blur_radius=46, spread_radius=2,
            color=ft.Colors.with_opacity(0.45, "#7C4DFF"),
            offset=(0, 0),
        ),
    )

    # мягкие цветовые пятна — красочно, но не ярко
    glow_blobs = [
        ft.Container(
            left=-140, top=-120, width=440, height=440, border_radius=220,
            gradient=ft.RadialGradient(colors=[
                ft.Colors.with_opacity(0.20, "#8B5CF6"),
                ft.Colors.with_opacity(0.0, "#8B5CF6")]),
        ),
        ft.Container(
            right=-160, top=90, width=480, height=480, border_radius=240,
            gradient=ft.RadialGradient(colors=[
                ft.Colors.with_opacity(0.16, "#3B82F6"),
                ft.Colors.with_opacity(0.0, "#3B82F6")]),
        ),
        ft.Container(
            left=180, bottom=-140, width=520, height=520, border_radius=260,
            gradient=ft.RadialGradient(colors=[
                ft.Colors.with_opacity(0.13, "#E040FB"),
                ft.Colors.with_opacity(0.0, "#E040FB")]),
        ),
    ]

    splash = ft.Container(
        content=ft.Stack(
            [ft.Container(
                expand=True,
                gradient=ft.LinearGradient(
                    begin=ft.alignment.top_left,
                    end=ft.alignment.bottom_right,
                    colors=["#150A26", "#2A1450", "#0B0512"],
                ))]
            + glow_blobs
            + [ft.Container(
                content=ft.Column(
                    [
                        icon_glow,
                        ft.Container(height=6),
                        ft.Text("ContRolleR", size=34, weight=ft.FontWeight.BOLD,
                                color=ft.Colors.WHITE),
                        ft.ProgressRing(width=40, height=40, stroke_width=4,
                                        color="#B39DFF"),
                        ft.Container(height=4),
                        splash_text,
                        ft.Container(height=2),
                        splash_bar,
                        ft.Text("F4 — быстрая загрузка", size=11,
                                color=ft.Colors.with_opacity(0.35, ft.Colors.WHITE)),
                    ],
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    spacing=14,
                ),
                alignment=ft.alignment.center,
                expand=True,
             )],
            expand=True,
        ),
        expand=True,
        opacity=1.0,
        animate_opacity=ft.Animation(int(SPLASH_FADE_SEC * 1000),
                                     ft.AnimationCurve.EASE_OUT),
    )
    page.overlay.append(splash)
    page.update()

    def splash_run():
        phrases = random.sample(SPLASH_PHRASES, SPLASH_STEPS)
        for i, phrase in enumerate(phrases):
            if SPLASH_SKIP["fast"]:
                break
            splash_text.value = phrase
            splash_bar.value = i / SPLASH_STEPS
            try:
                splash_text.update()
                splash_bar.update()
            except Exception:
                pass
            time.sleep(SPLASH_STEP_SEC)
        splash_bar.value = 1.0
        try:
            splash_bar.update()
        except Exception:
            pass
        splash.opacity = 0
        try:
            splash.update()
        except Exception:
            pass
        time.sleep(SPLASH_FADE_SEC)
        if splash in page.overlay:
            page.overlay.remove(splash)
            try:
                page.update()
            except Exception:
                pass

    page.run_thread(splash_run)

    def splash_pulse():
        # иконка «дышит» на загрузке: мягкое покачивание масштаба
        while splash in page.overlay:
            for target in (1.07, 1.0):
                if splash not in page.overlay:
                    return
                splash_icon.scale = target
                try:
                    splash_icon.update()
                except Exception:
                    pass
                time.sleep(0.45)

    page.run_thread(splash_pulse)

    settings = load_settings()
    theme = settings.get("theme", "rgb")
    apply_theme(theme)

    # полный экран: открываем на весь экран по умолчанию,
    # выбор (окно или фуллскрин) запоминается и переживает перезапуск
    try:
        page.window.full_screen = bool(settings.get("fullscreen", True))
    except Exception:
        pass

    current_view = {"name": "steam"}
    status_text = ft.Text("Готов к работе", size=12, color=PAL["text_sec"])
    header_title = ft.Text("ContRolleR", size=18, weight=ft.FontWeight.BOLD,
                           color=PAL["text"])

    # эмблема уровня в шапке: клик — карточка профиля.
    # ВАЖНО: уровень считаем из XP, а не хардкодим нулём —
    # иначе грант (уровень 50) показывался бы как "0".
    _xp0 = levels.load_levels()["xp"]
    level_badge = levels.badge(levels.level_of(_xp0), xp=_xp0, radius=26,
                               on_click=lambda e: show_profile_card(page))

    def refresh_level_badge():
        try:
            xp = levels.load_levels()["xp"]
            lvl = levels.level_of(xp)
            nb = levels.badge(lvl, xp=xp, radius=26,
                              on_click=lambda e: show_profile_card(page))
            level_badge.content = nb.content
            level_badge.gradient = nb.gradient
            level_badge.tooltip = nb.tooltip
            try:
                level_badge.update()
            except Exception:
                pass
        except Exception as ex:
            print("Эмблема уровня:", ex)

    def set_status(text):
        status_text.value = text
        try:
            status_text.update()
        except Exception:
            pass

    main_container = ft.Container(
        expand=True,
        gradient=static_gradient(),
        animate=ft.Animation(2900, ft.AnimationCurve.LINEAR),
    )
    sidebar = ft.Container(width=96, bgcolor=PAL["sidebar"], padding=10)
    content_area = ft.Container(
        expand=True, padding=20,
        animate_opacity=ft.Animation(220, ft.AnimationCurve.EASE_OUT),
    )

    steam_root = build_steam_view(page, set_status)

    # --- поток анимации фона: шлём новый градиент раз в ~8 секунд,
    # а движок окна сам плавно перетекает между ними на 60 fps ---
    def gradient_loop():
        while True:
            if not PAL.get("animated"):
                time.sleep(1)
                continue
            try:
                main_container.gradient = ft.LinearGradient(
                    begin=ft.alignment.top_left,
                    end=ft.alignment.bottom_right,
                    colors=cycle_colors(time.time()),
                )
                main_container.update()
            except Exception:
                pass
            time.sleep(8.0)

    threading.Thread(target=gradient_loop, daemon=True).start()

    # --- поток опыта: каждые 5 минут пребывания +10 XP (Яндекс/Google) ---
    def xp_loop():
        while True:
            time.sleep(levels.TICK_SECONDS)
            try:
                acc = load_settings().get("account") or {}
                prov = (load_settings().get("provider")
                        or acc.get("provider") or "")
                if prov not in ("Яндекс", "Google"):
                    continue
                res = levels.add_xp(levels.XP_PER_TICK)
                if res:
                    refresh_level_badge()
                    if res["level"] > res["prev_level"]:
                        dlg = ft.AlertDialog(
                            modal=True,
                            title=ft.Text(f"Новый уровень: {res['level']}!",
                                          size=20, weight=ft.FontWeight.BOLD,
                                          color=PAL["text"]),
                            content=ft.Column(
                                [levels.badge(res["level"], xp=res["xp"],
                                              radius=34),
                                 ft.Text(levels.profile_lines(res["xp"]),
                                         size=13, color=PAL["text_sec"])],
                                spacing=10, horizontal_alignment=
                                ft.CrossAxisAlignment.CENTER,
                                tight=True),
                            actions=[ft.TextButton(
                                "Отлично!",
                                on_click=lambda e: close_dialog(dlg))])
                        open_dialog(page, dlg)
            except Exception as ex:
                print("XP-поток:", ex)

    threading.Thread(target=xp_loop, daemon=True).start()

    def refresh_background():
        main_container.gradient = static_gradient()
        try:
            main_container.update()
        except Exception:
            pass

    # --- боковая панель ---
    def make_btn(label, icon, key):
        active = current_view["name"] == key
        btn = ft.Container(
            content=ft.Column(
                [
                    ft.Icon(icon, size=28, color=PAL["text"]),
                    ft.Text(label, size=11, color=PAL["text"],
                            weight=ft.FontWeight.BOLD, text_align=ft.TextAlign.CENTER),
                ],
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                spacing=4,
            ),
            padding=14,
            width=76,
            border_radius=14,
            bgcolor=PAL["accent_dim"] if active else ft.Colors.TRANSPARENT,
            shadow=ft.BoxShadow(
                blur_radius=18 if active else 0,
                color=ft.Colors.with_opacity(0.5, PAL["accent"]),
                offset=ft.Offset(0, 3),
            ) if active else None,
            on_click=lambda e, k=key: switch(k),
            ink=True,
            animate_scale=ft.Animation(150, ft.AnimationCurve.EASE_OUT),
        )

        def on_hover(e):
            btn.scale = 1.06 if e.data == "true" else 1.0
            try:
                btn.update()
            except Exception:
                pass

        btn.on_hover = on_hover
        return btn

    def update_sidebar():
        upd_btn = make_btn(T("sidebar_updates"), ft.Icons.UPDATE, "updates")
        if UPDATE_STATE["available"]:
            upd_btn.content = ft.Stack(
                [
                    upd_btn.content,
                    ft.Container(width=10, height=10, border_radius=5,
                                 bgcolor="#FF5252", right=8, top=8),
                ]
            )
        sidebar.content = ft.Column(
            [
                make_btn(T("sidebar_steam"), ft.Icons.SPORTS_ESPORTS, "steam"),
                ft.Container(height=14),
                make_btn(T("sidebar_music"), ft.Icons.MUSIC_NOTE, "music"),
                ft.Container(height=14),
                make_btn(T("sidebar_weather"), ft.Icons.CLOUD, "weather"),
                ft.Container(height=14),
                make_btn(T("sidebar_friends"), ft.Icons.GROUP, "friends"),
                ft.Container(height=14),
                make_btn(T("sidebar_time"), ft.Icons.TIMER, "timeapp"),
                ft.Container(height=14),
                make_btn(T("sidebar_extras"), ft.Icons.EXTENSION, "extras"),
                ft.Container(expand=True),
                upd_btn,
                ft.Container(height=14),
                make_btn(T("sidebar_settings"), ft.Icons.SETTINGS, "settings"),
            ],
            spacing=0,
        )
        try:
            sidebar.update()
        except Exception:
            pass

    def refresh_header():
        header_title.color = PAL["text"]
        status_text.color = PAL["text_sec"]

    def on_theme_pick(name):
        apply_theme(name)
        refresh_background()
        refresh_header()
        update_sidebar()
        switch(current_view["name"])
        # тему тоже храним в облаке — на другом компе откроется та же
        threading.Thread(
            target=lambda: cloud_sync(load_settings().get("provider", "Яндекс")),
            daemon=True).start()

    # --- переключение вкладок с плавным затуханием ---
    def switch(name):
        current_view["name"] = name
        update_sidebar()

        if name == "steam":
            target = steam_root
        elif name == "music":
            target = build_music_view(page)
        elif name == "timeapp":
            target = build_timeapp_view(page)
        elif name == "extras":
            try:
                target = extras.build_tab(page, PAL, T)
            except Exception as ex:
                import traceback
                print("Бонус: ошибка открытия вкладки:", ex)
                traceback.print_exc()
                target = ft.Container(
                    content=ft.Column([
                        ft.Icon(ft.Icons.ERROR_OUTLINE, size=40, color="#FF7B7B"),
                        ft.Text("Не удалось открыть вкладку «Бонус»", size=18,
                                weight=ft.FontWeight.BOLD, color=PAL["text"]),
                        ft.Text(f"{type(ex).__name__}: {ex}", size=12,
                                color=PAL["text_sec"],
                                text_align=ft.TextAlign.CENTER, width=380),
                    ], horizontal_alignment=ft.CrossAxisAlignment.CENTER),
                    alignment=ft.alignment.center, expand=True,
                )
        elif name == "friends":
            target = build_friends_view(page)
        elif name == "account":
            target = build_account_view(page)
        elif name == "updates":
            target = build_updates_view(page, update_sidebar)
        elif name == "settings":
            reopen_lang = bool(LANG_REOPEN.get("flag"))
            LANG_REOPEN["flag"] = False
            target = build_settings_view(
                page,
                next(k for k, v in PALETTES.items() if v is PAL or v == PAL),
                on_theme_pick,
                on_lang_applied=lambda: switch("settings"),
                open_tab="lang" if reopen_lang else None,
            )
        else:  # weather
            target = weather.weather_view(page, lambda: switch("steam"))

        def do_swap():
            content_area.opacity = 0
            try:
                content_area.update()
            except Exception:
                pass
            time.sleep(0.2)
            content_area.content = target
            content_area.opacity = 1
            try:
                content_area.update()
            except Exception:
                pass

        page.run_thread(do_swap)

    TAB_HOOK["switch"] = switch

    # --- сборка окна ---
    festive_on = festive_active()
    window_row = ft.Row(
        [
            sidebar,
            ft.Column(
                [
                    build_garland(),
                    ft.Container(
                        content=ft.Row(
                            [(ft.Text("🎅", size=18) if festive_on
                              else ft.Container(width=0, height=0)),
                             header_title,
                             level_badge,
                             ft.Container(expand=True),
                             status_text]),
                        padding=ft.padding.only(left=20, right=20,
                                               top=4, bottom=8),
                    ),
                    content_area,
                ],
                expand=True,
                spacing=0,
            ),
        ],
        spacing=0,
        expand=True,
    )
    snow_layer = build_snow_overlay() if festive_on else None
    if snow_layer is not None:
        main_container.content = ft.Stack([window_row, snow_layer],
                                          expand=True)
    else:
        main_container.content = window_row

    def on_key(e: ft.KeyboardEvent):
        if e.key == "F4":
            SPLASH_SKIP["fast"] = True
            return
        if e.key == "F11":
            try:
                now = bool(page.window.full_screen)
            except Exception:
                now = False
            data = load_settings()
            data["fullscreen"] = not now
            save_settings(data)
            def _flip():
                try:
                    page.window.full_screen = not now
                    page.update()   # свойства окна применяются через page
                except Exception as ex:
                    print("Полный экран:", ex)

            page.run_thread(_flip)  # вне потока интерфейса — окно не виснет
            return

    page.on_keyboard_event = on_key


    # --- обновления: чистим старую версию и тихо проверяем в фоне ---
    updater.cleanup_after_success()
    cleanup_old_version()

    def update_check_bg():
        if not updater.UPDATE_PUBLIC:
            return
        while True:
            try:
                UPDATE_STATE["available"] = updater.check_update(
                    updater.UPDATE_PUBLIC, APP_VERSION)
            except Exception:
                UPDATE_STATE["available"] = None
            if UPDATE_STATE["available"]:
                update_sidebar()
                page.update()
            time.sleep(60)

    def changelog_bg():
        if not load_settings().get("just_updated", ""):
            return
        time.sleep(SPLASH_STEPS * SPLASH_STEP_SEC + SPLASH_FADE_SEC + 0.5)
        notes = updater.load_notes()
        data = load_settings()
        data["just_updated"] = ""
        save_settings(data)
        if notes:
            show_changelog(page, notes)

    page.run_thread(update_check_bg)
    page.run_thread(changelog_bg)

    page.add(main_container)
    update_sidebar()
    content_area.content = steam_root
    content_area.opacity = 1


ft.app(main)
