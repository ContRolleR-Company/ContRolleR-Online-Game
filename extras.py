# -*- coding: utf-8 -*-
# =====================================================================
#  extras.py — вкладка «Бонус» для ContRolleR
#
#  Что здесь живёт:
#    - Достижения (открываются по реальным данным приложения)
#    - Тестер геймпада (winmm, без сторонних пакетов; pygame — как бонус)
#    - «Что совпадает?» (общие игры с другом через Steam Web API)
#    - Стрик входов, автозапуск с Windows, вишлист, трекер сессий
#
#  Файл должен лежать рядом с main.py и weather.py.
#  Все функции безопасны: при любой ошибке вкладка покажет карточку
#  с текстом ошибки, а не рухнет молча.
# =====================================================================

import os
import sys
import json
import time
import threading
import urllib.request
import urllib.parse

try:
    import ctypes
except Exception:
    ctypes = None

CHAT_MIN_INTERVAL = 2.0          # анти-спам чата: не чаще раза в 2 секунды

# ------------------------- ЛОКАЛИЗАЦИЯ ------------------------------

_STR = {
    "ru": {
        "tab_title": "Бонус",
        "info_tip": "Что это за вкладка?",
        "info_body": (
            "«Бонус» — небольшая наградная станция ContRolleR.\n\n"
            "• Достижения — открываются сами по твоим реальным данным: часы в приложении, "
            "размер библиотеки, друзья, сообщения, стрик входов.\n"
            "• Тестер геймпада — подключи геймпад и шевели стики: оси, крестовина и кнопки "
            "реагируют вживую. Помогает проверить, что контроллер вообще жив и не залипает.\n"
            "• «Что совпадает?» — вставь SteamID64 друга и увиди игры, которые есть у вас обоих, "
            "чтобы решить, во что поиграть вместе.\n"
            "• Вишлист — добавь игру, кнопка проверит скидку в Steam.\n"
            "• Трекер сессий — нажми «Начал играть» перед игрой и «Закончил» после: увидишь, "
            "сколько часов ушло на игру за неделю.\n"
            "• Автозапуск и стрик включаются кнопками прямо здесь.\n\n"
            "Данные хранятся локально в папке ContRolleR."
        ),
        "ach_title": "Достижения",
        "unlocked": "Открыто",
        "gp_title": "Тестер геймпада",
        "gp_none": "Геймпад не найден — подключи контроллер и нажми «Обновить»",
        "gp_refresh": "Обновить",
        "gp_engine": "Движок",
        "gp_axes": "Оси",
        "gp_buttons": "Кнопки",
        "match_title": "Что совпадает?",
        "match_hint": "SteamID64 друга (17 цифр)",
        "match_btn": "Сравнить",
        "match_none": "Общих игр не нашлось (или профиль друга скрыт)",
        "match_private": "Не получилось: у друга закрыты «Детали игры» в приватности Steam",
        "match_nokey": "Нет ключа Steam Web API — укажи его на вкладке Steam apps",
        "match_both": "Общие игры",
        "match_only": "Есть у друга, нет у тебя",
        "match_need": "Заполни оба поля",
        "streak_title": "Стрик входов",
        "streak_cur": "Сейчас подряд",
        "streak_best": "Личный рекорд",
        "auto_title": "Автозапуск с Windows",
        "auto_on": "Приложение будет открываться вместе с Windows",
        "wish_title": "Вишлист",
        "wish_hint": "AppID или ссылка на страницу игры",
        "wish_add": "Добавить",
        "wish_check": "Проверить скидки",
        "wish_disc": "Скидка",
        "wish_nodisc": "Без скидки сейчас",
        "wish_free": "Бесплатно / нет цены",
        "sess_title": "Трекер сессий",
        "sess_hint": "Название игры",
        "sess_start": "Начал играть",
        "sess_stop": "Закончил",
        "sess_running": "Идёт сессия",
        "sess_week": "За 7 дней",
        "ok": "Понятно",
        "close": "Закрыть",
    },
    "en": {
        "tab_title": "Extras",
        "info_tip": "What is this tab?",
        "info_body": (
            "“Extras” is a small reward station of ContRolleR.\n\n"
            "• Achievements unlock from your real data: app hours, library size, friends, "
            "messages, login streak.\n"
            "• Gamepad tester — plug a controller and move the sticks: axes, d-pad and buttons "
            "react live. Handy to check the pad works at all.\n"
            "• “What matches?” — paste a friend's SteamID64 and see games you both own.\n"
            "• Wishlist — add a game, the button checks the Steam discount.\n"
            "• Session tracker — press “Start” before playing and “Stop” after: see weekly hours.\n"
            "• Autostart and streak toggles are right here.\n\n"
            "Data is stored locally in the ContRolleR folder."
        ),
        "ach_title": "Achievements",
        "unlocked": "Unlocked",
        "gp_title": "Gamepad tester",
        "gp_none": "No gamepad found — connect a controller and press Refresh",
        "gp_refresh": "Refresh",
        "gp_engine": "Engine",
        "gp_axes": "Axes",
        "gp_buttons": "Buttons",
        "match_title": "What matches?",
        "match_hint": "Friend's SteamID64 (17 digits)",
        "match_btn": "Compare",
        "match_none": "No shared games (or the profile is private)",
        "match_private": "Failed: the friend has “Game details” set to private in Steam",
        "match_nokey": "No Steam Web API key — set it on the Steam apps tab",
        "match_both": "Shared games",
        "match_only": "Friend has it, you don't",
        "match_need": "Fill in both fields",
        "streak_title": "Login streak",
        "streak_cur": "Current streak",
        "streak_best": "Personal best",
        "auto_title": "Autostart with Windows",
        "auto_on": "The app will start together with Windows",
        "wish_title": "Wishlist",
        "wish_hint": "AppID or a link to the game page",
        "wish_add": "Add",
        "wish_check": "Check discounts",
        "wish_disc": "Discount",
        "wish_nodisc": "No discount right now",
        "wish_free": "Free / no price",
        "sess_title": "Session tracker",
        "sess_hint": "Game name",
        "sess_start": "Start",
        "sess_stop": "Stop",
        "sess_running": "Session running",
        "sess_week": "Last 7 days",
        "ok": "Got it",
        "close": "Close",
    },
}

_DEF_LANG = "ru"

def _lang():
    try:
        code = str(_settings().get("lang", "") or "").lower()
        code = code.split("_")[0].split("-")[0]
        return code if code in _STR else _DEF_LANG
    except Exception:
        return _DEF_LANG

def _t(key):
    d = _STR.get(_lang()) or _STR[_DEF_LANG]
    return d.get(key) or _STR[_DEF_LANG].get(key) or key

# Названия и описания достижений: ru + en, остальные языки берут en
_ACH_TEXT = {
    "first_run": ("Первый запуск", "Добро пожаловать в ContRolleR"),
    "app_10h": ("Десять часов в ContRolleR", "Проведи 10 часов в приложении"),
    "app_50h": ("Пятидесятник", "Проведи 50 часов в приложении"),
    "lib_10": ("Собиратель", "10 игр в библиотеке"),
    "lib_100": ("Библиотекарь", "100 игр в библиотеке"),
    "friend_1": ("Первый друг", "Добавь первого друга"),
    "friend_5": ("Компания", "Пять друзей в списке"),
    "msg_1": ("Первое слово", "Отправь первое сообщение в чате"),
    "msg_50": ("Болтун", "50 сообщений в чатах"),
    "streak_7": ("Постоялец", "Заходи 7 дней подряд"),
    "pad": ("Мастер контроля", "Подключи геймпад"),
    "compare": ("Совместитель", "Сравни библиотеку с другом"),
    "lang": ("Полиглот", "Попробуй два разных языка интерфейса"),
    "cloud": ("Небожитель", "Зайди в облако"),
    "festive": ("Снежный король", "Застань новогоднее оформление"),
}
_ACH_TEXT_EN = {
    "first_run": ("First launch", "Welcome to ContRolleR"),
    "app_10h": ("Ten hours in", "Spend 10 hours in the app"),
    "app_50h": ("Half-hundred", "Spend 50 hours in the app"),
    "lib_10": ("Collector", "10 games in the library"),
    "lib_100": ("Librarian", "100 games in the library"),
    "friend_1": ("First friend", "Add your first friend"),
    "friend_5": ("The gang", "Five friends in the list"),
    "msg_1": ("First words", "Send your first chat message"),
    "msg_50": ("Chatterbox", "50 chat messages"),
    "streak_7": ("Regular", "Visit 7 days in a row"),
    "pad": ("Master of control", "Connect a gamepad"),
    "compare": ("Matcher", "Compare libraries with a friend"),
    "lang": ("Polyglot", "Try two interface languages"),
    "cloud": ("Sky dweller", "Use the cloud"),
    "festive": ("Snow king", "Catch the New Year theme"),
}

_ACH_DEFS = [
    ("first_run", "🚀", 1, lambda s: (1, 1)),
    ("app_10h", "⏱", 36000, lambda s: (int(s.get("app_sec", 0)), 36000)),
    ("app_50h", "🌙", 180000, lambda s: (int(s.get("app_sec", 0)), 180000)),
    ("lib_10", "📚", 10, lambda s: (s.get("games", 0), 10)),
    ("lib_100", "🏛", 100, lambda s: (s.get("games", 0), 100)),
    ("friend_1", "🤝", 1, lambda s: (s.get("friends", 0), 1)),
    ("friend_5", "👯", 5, lambda s: (s.get("friends", 0), 5)),
    ("msg_1", "💬", 1, lambda s: (s.get("msgs", 0), 1)),
    ("msg_50", "📮", 50, lambda s: (s.get("msgs", 0), 50)),
    ("streak_7", "🔥", 7, lambda s: (s.get("streak_best", 0), 7)),
    ("pad", "🎮", 1, lambda s: (s.get("pad", 0), 1)),
    ("compare", "🔍", 1, lambda s: (s.get("compared", 0), 1)),
    ("lang", "🌐", 2, lambda s: (s.get("langs", 0), 2)),
    ("cloud", "☁", 1, lambda s: (s.get("cloud", 0), 1)),
    ("festive", "❄", 1, lambda s: (s.get("festive", 0), 1)),
]

# ------------ 35 СЛУЧАЙНЫХ ДОСТИЖЕНИЙ (сид стабильный) --------------

import random

_RND_TPL = [
    # (метрика из _stats, пороги, подпись ru, подпись en, иконка)
    ("app_sec", (7200, 14400, 28800, 54000, 90000, 126000, 162000, 216000),
     "ч в приложении", "h in app", "⏱"),
    ("games", (5, 15, 30, 50, 80, 120, 200, 300, 450),
     "игр в библиотеке", "games in library", "📚"),
    ("friends", (2, 3, 4, 6, 8, 10, 15, 20),
     "друзей в списке", "friends in list", "👥"),
    ("msgs", (5, 10, 20, 40, 75, 100, 150, 250, 400),
     "сообщений в чатах", "chat messages", "💬"),
    ("streak_best", (2, 3, 4, 5, 6, 8, 10, 12, 14, 20),
     "дней входа подряд", "login days in a row", "🔥"),
    ("compared", (2, 3, 5, 8, 10, 15, 20),
     "сравнений библиотек", "library comparisons", "🔍"),
    ("langs", (2, 3),
     "языка интерфейса", "interface languages", "🌐"),
    ("wishes", (1, 3, 5, 8, 12),
     "игр в вишлисте", "games in wishlist", "⭐"),
    ("sessions", (1, 3, 5, 10, 15),
     "сессий записано", "sessions tracked", "🎮"),
]
_RND_MAP = {m: (th, ru, en, ic) for m, th, ru, en, ic in _RND_TPL}

_RND_TITLES = {
    "app_sec": (["Часовщик", "Марафонец", "Ночная смена", "Затворник"],
                ["Timekeeper", "Marathoner", "Night shift", "Homebody"]),
    "games": (["Коллекционер", "Библиотекарь", "Магнат", "Архивариус"],
              ["Collector", "Librarian", "Mogul", "Archivist"]),
    "friends": (["Душа компании", "Талисман", "Заводила", "Ветеран сети"],
                ["Life of the party", "Charm", "Icebreaker", "Net veteran"]),
    "msgs": (["Глашатай", "Оратор", "Рассказчик", "Голос эпохи"],
             ["Herald", "Orator", "Storyteller", "Voice of ages"]),
    "streak_best": (["Постоялец", "Пунктуальный", "Ежедневник", "Рассветный"],
                    ["Regular", "Punctual", "Daymaker", "Dawn rider"]),
    "compared": (["Аналитик", "Эрудит", "Связной", "Сличитель"],
                 ["Analyst", "Erudite", "Linker", "Comparer"]),
    "langs": (["Лингвист"], ["Linguist"]),
    "wishes": (["Мечтатель", "Корзинщик", "Охотник за скидками"],
               ["Dreamer", "Basket keeper", "Deal hunter"]),
    "sessions": (["Летописец партий", "Хронометрист"],
                 ["Game diarist", "Chronometrist"]),
}

_ROMAN = ("I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X")

_ACH_SEED = {"v": None}

def _random_ach_defs():
    """35 рандомных достижений по сиду из extras_achievements.json.
    Набор у каждого пользователя свой, но не меняется между запусками."""
    seed = _ACH_SEED["v"]
    if seed is None:
        d = _jload("extras_achievements.json", {})
        if not isinstance(d, dict):
            d = {}
        seed = d.get("seed")
        if not isinstance(seed, int) or seed <= 0:
            seed = random.randrange(1, 2 ** 31)
            d["seed"] = seed
            _jsave("extras_achievements.json", d)
        _ACH_SEED["v"] = seed
    rng = random.Random(seed)
    pool = []
    for metric, thrs, _ru, _en, _ic in _RND_TPL:
        for t in thrs:
            pool.append((metric, t))
    rng.shuffle(pool)
    picked = pool[:35]
    per_metric = {}
    defs = []
    for metric, thr in picked:
        th, ru_u, en_u, icon = _RND_MAP[metric]
        n = per_metric.get(metric, 0)
        per_metric[metric] = n + 1
        titles = _RND_TITLES[metric]
        rname = titles[0][n % len(titles[0])] + " " + _ROMAN[min(n // len(titles[0]), 9)]
        ename = titles[1][n % len(titles[1])] + " " + _ROMAN[min(n // len(titles[1]), 9)]
        aid = f"rnd_{metric}_{thr}"
        if metric == "app_sec":
            rgoal = f"Достигни {thr // 3600} ч в приложении"
            egoal = f"Reach {thr // 3600} h in the app"
        else:
            rgoal = f"Достигни: {thr} {ru_u}"
            egoal = f"Reach: {thr} {en_u}"
        _ACH_TEXT[aid] = (rname, rgoal)
        _ACH_TEXT_EN[aid] = (ename, egoal)
        defs.append((aid, icon, thr,
                     lambda s, m=metric, t=thr: (int(s.get(m, 0) or 0), t)))
    return defs

def _ACH_ALL():
    return list(_ACH_DEFS) + _random_ach_defs()

# ------------------------- ДАННЫЕ ----------------------------------

def _data_dir():
    appdata = os.environ.get("APPDATA")
    if appdata:
        p = os.path.join(appdata, "ContRolleR")
        try:
            os.makedirs(p, exist_ok=True)
            return p
        except Exception:
            pass
    try:
        return os.path.dirname(os.path.abspath(sys.modules["__main__"].__file__))
    except Exception:
        return os.getcwd()

_DATA = _data_dir()

def _jload(name, default):
    try:
        with open(os.path.join(_DATA, name), "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default

def _jsave(name, d):
    try:
        with open(os.path.join(_DATA, name), "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)
    except Exception:
        pass

_SETTINGS_NAMES = ("settings.json", "config.json")

def _settings():
    for n in _SETTINGS_NAMES:
        d = _jload(n, None)
        if isinstance(d, dict):
            return d
    return {}

# ------------------------- АНТИ-СПАМ ЧАТА ---------------------------

_last_send = {"ts": 0.0}

def chat_can_send():
    """True, если отправка разрешена (не чаще CHAT_MIN_INTERVAL)."""
    now = time.time()
    if now - _last_send["ts"] >= CHAT_MIN_INTERVAL:
        _last_send["ts"] = now
        return True
    return False

# ------------------------- СТАТИСТИКА -------------------------------

def _lib_count():
    d = _jload("steam_cache.json", [])
    if isinstance(d, dict):
        for k in ("games", "items", "data"):
            v = d.get(k)
            if isinstance(v, list):
                return len(v)
        return len(d)
    if isinstance(d, list):
        return len(d)
    return 0

_PAD_SEEN = {"v": False}

def pad_seen():
    return bool(_PAD_SEEN["v"])

def _stats():
    st = {}
    ts = _jload("time_stats.json", {})
    days = ts.get("days", ts) if isinstance(ts, dict) else {}
    total = 0.0
    if isinstance(days, dict):
        for v in days.values():
            try:
                total += float(v)
            except Exception:
                pass
    st["app_sec"] = total
    st["games"] = _lib_count()
    fr = _jload("friends.json", {})
    st["friends"] = len(fr.get("friends", []) or [])
    chats = fr.get("chats") or {}
    msgs = 0
    for c in chats.values():
        if isinstance(c, dict):
            msgs += len(c.get("messages", []) or [])
    st["msgs"] = msgs
    sr = _jload("extras_streak.json", {})
    st["streak_best"] = int(sr.get("best", 0) or 0)
    st["pad"] = 1 if _PAD_SEEN["v"] else 0
    ex = _jload("extras_state.json", {})
    st["compared"] = int(ex.get("compared", 0) or 0)
    st["langs"] = len(ex.get("langs", []) or [])
    wl = _jload("extras_wishlist.json", [])
    st["wishes"] = len(wl) if isinstance(wl, list) else 0
    ss = _jload("extras_sessions.json", {})
    st["sessions"] = len(ss.get("log", []) or []) if isinstance(ss, dict) else 0
    s = _settings()
    st["cloud"] = 1 if (s.get("cloud") or s.get("oauth") or s.get("provider")) else 0
    st["festive"] = 1 if s.get("festive") else 0
    return st

def update_achievements():
    """Пересчитывает все достижения. Возвращает статистику для отрисовки."""
    st = _stats()
    d = _jload("extras_achievements.json", {})
    if not isinstance(d, dict):
        d = {}
    changed = False
    today = time.strftime("%Y-%m-%d")
    for aid, _icon, target, fn in _ACH_ALL():
        try:
            cur = int(fn(st)[0])
        except Exception:
            cur = 0
        if cur >= target and aid not in d:
            d[aid] = {"date": today}
            changed = True
    if changed:
        _jsave("extras_achievements.json", d)
    return st

def update_streak():
    import datetime as _dt
    today = _dt.date.today().isoformat()
    d = _jload("extras_streak.json", {})
    if not isinstance(d, dict):
        d = {}
    if d.get("last") != today:
        yest = (_dt.date.today() - _dt.timedelta(days=1)).isoformat()
        d["cur"] = int(d.get("cur", 0)) + 1 if d.get("last") == yest else 1
        d["last"] = today
        d["best"] = max(int(d.get("best", 0)), int(d.get("cur", 0)))
        _jsave("extras_streak.json", d)
    return d

def _track_lang():
    ex = _jload("extras_state.json", {})
    if not isinstance(ex, dict):
        ex = {}
    langs = ex.get("langs")
    if not isinstance(langs, list):
        langs = []
    if _lang() not in langs:
        langs.append(_lang())
        ex["langs"] = langs
        _jsave("extras_state.json", ex)

# ------------------------- ГЕЙМПАД ----------------------------------

class _JOYINFOEX(ctypes.Structure):
    _fields_ = [("dwSize", ctypes.c_ulong), ("dwFlags", ctypes.c_ulong),
                ("dwXpos", ctypes.c_ulong), ("dwYpos", ctypes.c_ulong),
                ("dwZpos", ctypes.c_ulong), ("dwRpos", ctypes.c_ulong),
                ("dwUpos", ctypes.c_ulong), ("dwVpos", ctypes.c_ulong),
                ("dwButtons", ctypes.c_ulong)]

_winmm = {"dll": None, "tried": False}

def _get_winmm():
    if not _winmm["tried"]:
        _winmm["tried"] = True
        try:
            _winmm["dll"] = ctypes.WinDLL("winmm")
        except Exception:
            try:
                _winmm["dll"] = ctypes.CDLL("winmm.dll")
            except Exception:
                _winmm["dll"] = None
    return _winmm["dll"]

def _pad_poll_winmm():
    dll = _get_winmm()
    if dll is None:
        return None
    info = _JOYINFOEX()
    info.dwSize = ctypes.sizeof(_JOYINFOEX)
    info.dwFlags = 0xFF
    try:
        if dll.joystickGetPosEx(0, ctypes.byref(info)) != 0:
            return None
    except Exception:
        return None
    def norm(v):
        return (float(v) - 32767.5) / 32767.5
    return {
        "axes": [norm(info.dwXpos), norm(info.dwYpos),
                 norm(info.dwZpos), norm(info.dwRpos)],
        "buttons": info.dwButtons,
        "engine": "winmm",
    }

_pad_pygame = {"ready": None}

def _pad_poll_pygame():
    if _pad_pygame["ready"] is None:
        try:
            import pygame
            pygame.init()
            pygame.joystick.init()
            _pad_pygame["ready"] = pygame
        except Exception:
            _pad_pygame["ready"] = False
    pg = _pad_pygame["ready"]
    if not pg:
        return None
    try:
        if pg.joystick.get_count() == 0:
            return None
        js = pg.joystick.Joystick(0)
        js.init()
        axes = [js.get_axis(i) for i in range(min(4, js.get_numaxes()))]
        btns = 0
        for i in range(min(16, js.get_numbuttons())):
            if js.get_button(i):
                btns |= (1 << i)
        return {"axes": axes, "buttons": btns, "engine": "pygame"}
    except Exception:
        return None

def _pad_poll():
    r = _pad_poll_pygame()
    if r:
        _PAD_SEEN["v"] = True
        return r
    r = _pad_poll_winmm()
    if r:
        _PAD_SEEN["v"] = True
    return r

class PadTester:
    def __init__(self, pal):
        import flet as ft
        self.pal = pal
        self.ft = ft
        self._alive = True
        self.state = {"axes": [0.0, 0.0, 0.0, 0.0], "buttons": 0, "engine": "—"}
        self.status = ft.Text(_t("gp_none"), size=13, color=pal.get("text_sec", "#A0A0A0"))
        self.bars = [ft.ProgressBar(value=0.5, width=200, color=pal.get("accent", "#8A63FF"))
                     for _ in range(4)]
        self.axis_lbls = [ft.Text("0.00", size=11, color=pal.get("text_sec", "#A0A0A0"))
                          for _ in range(4)]
        self.btn_dots = [ft.Container(width=18, height=18, border_radius=9,
                                      bgcolor=pal.get("card", "#1D1830"),
                                      border=ft.border.all(1, pal.get("text_sec", "#555")))
                         for _ in range(16)]
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def build(self):
        ft = self.ft
        pal = self.pal
        rows = []
        names = ["X", "Y", "Z", "R"]
        for i in range(4):
            rows.append(ft.Row([
                ft.Text(names[i], size=12, color=pal.get("text", "#FFF"), width=22),
                self.bars[i], self.axis_lbls[i]],
                spacing=8))
        btn_grid = ft.Row(self.btn_dots, spacing=5, wrap=True)
        return ft.Container(
            content=ft.Column([
                ft.Row([
                    ft.Text(_t("gp_title"), size=16, weight=ft.FontWeight.BOLD,
                            color=pal.get("text", "#FFF")),
                    ft.Container(expand=True),
                    self.status],
                    spacing=8),
                ft.Text(f"{_t('gp_engine')}: {self.state['engine']}",
                        size=11, color=pal.get("text_sec", "#A0A0A0")),
                ft.Container(height=4),
                ft.Text(_t("gp_axes"), size=12, color=pal.get("text_sec", "#A0A0A0")),
                ft.Column(rows, spacing=6),
                ft.Text(_t("gp_buttons"), size=12, color=pal.get("text_sec", "#A0A0A0")),
                btn_grid,
            ], spacing=6),
            bgcolor=pal.get("card", "#1D1830"), padding=14, border_radius=14,
        )

    def _apply(self, r):
        ft = self.ft
        pal = self.pal
        try:
            self.state.update(r)
            for i in range(4):
                a = float(r["axes"][i]) if i < len(r["axes"]) else 0.0
                a = max(-1.0, min(1.0, a))
                self.bars[i].value = (a + 1.0) / 2.0
                self.axis_lbls[i].value = f"{a:+.2f}"
            btns = int(r.get("buttons", 0) or 0)
            for i in range(16):
                on = bool(btns >> i & 1)
                self.btn_dots[i].bgcolor = pal.get("accent", "#8A63FF") if on \
                    else pal.get("card", "#1D1830")
            self.status.value = "OK"
            self.status.color = "#4FDF8F"
            for c in ([self.status] + self.axis_lbls):
                try:
                    c.update()
                except Exception:
                    pass
            for c in (self.bars + self.btn_dots):
                try:
                    c.update()
                except Exception:
                    pass
        except Exception:
            pass

    def _loop(self):
        miss = 0
        while self._alive:
            r = _pad_poll()
            if r:
                self._apply(r)
                miss = 0
            else:
                miss += 1
                if miss == 1:
                    try:
                        self.status.value = _t("gp_none")
                        self.status.color = self.pal.get("text_sec", "#A0A0A0")
                        self.status.update()
                    except Exception:
                        pass
            time.sleep(0.05)

    def stop(self):
        self._alive = False

# ------------------------- СОВПАДЕНИЯ -------------------------------

def _steam_get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "ContRolleR/1.10"})
    with urllib.request.urlopen(req, timeout=12) as r:
        return json.loads(r.read().decode("utf-8"))

def _owned_games(key, steamid):
    url = ("https://api.steampowered.com/IPlayerService/GetOwnedGames/v1/"
           f"?key={key}&steamid={steamid}&include_appinfo=1"
           "&include_played_free_games=1&format=json")
    d = _steam_get(url)
    resp = (d.get("response") or {})
    if "games" not in resp:
        return None          # приватные «Детали игры»
    return resp.get("games") or []

def compare_libs(my_key, my_id, friend_id):
    """Возвращает (общие, только у друга) или None, если друг скрыт.
    Любая сетевая ошибка превращается в ('error', ...) — не бросается."""
    try:
        return _compare_libs_raw(my_key, my_id, friend_id)
    except Exception as ex:
        return ("error", str(ex))

def _compare_libs_raw(my_key, my_id, friend_id):
    mine = _owned_games(my_key, my_id)
    if mine is None:
        return ("error", "my")
    theirs = _owned_games(my_key, friend_id)
    if theirs is None:
        return ("private", None)
    mmap = {g.get("appid"): g for g in mine}
    both, only = [], []
    for g in theirs:
        aid = g.get("appid")
        if aid in mmap:
            both.append({"appid": aid, "name": g.get("name") or f"App {aid}",
                         "h1": mmap[aid].get("playtime_forever", 0),
                         "h2": g.get("playtime_forever", 0)})
        else:
            only.append({"appid": aid, "name": g.get("name") or f"App {aid}",
                         "h2": g.get("playtime_forever", 0)})
    both.sort(key=lambda x: -max(x["h1"], x["h2"]))
    only.sort(key=lambda x: -x["h2"])
    ex = _jload("extras_state.json", {})
    if not isinstance(ex, dict):
        ex = {}
    ex["compared"] = int(ex.get("compared", 0) or 0) + 1
    _jsave("extras_state.json", ex)
    return ("ok", (both[:25], only[:15]))

# ------------------------- ВИШЛИСТ ----------------------------------

def wish_add(entry):
    entry = str(entry or "").strip()
    m = None
    import re as _re
    mm = _re.search(r"(?:store\.steampowered\.com/app/|/app/)(\d+)", entry)
    if mm:
        m = mm.group(1)
    elif entry.isdigit():
        m = entry
    if not m:
        return None
    wl = _jload("extras_wishlist.json", [])
    if not isinstance(wl, list):
        wl = []
    if not any(str(w.get("appid")) == m for w in wl):
        wl.append({"appid": int(m), "added": time.strftime("%Y-%m-%d")})
        _jsave("extras_wishlist.json", wl)
    return m

def wish_check():
    wl = _jload("extras_wishlist.json", [])
    out = []
    for w in wl:
        aid = w.get("appid")
        info = {"appid": aid, "name": f"App {aid}", "disc": None, "price": None}
        try:
            url = (f"https://store.steampowered.com/api/appdetails"
                   f"?appids={aid}&cc=ru&filters=price_overview")
            d = _steam_get(url)
            po = ((d.get(str(aid)) or {}).get("data") or {}).get("price_overview")
            if po:
                info["name"] = None
                info["disc"] = po.get("discount_percent", 0)
                info["price"] = po.get("final_formatted", "")
            else:
                info["free"] = True
        except Exception:
            pass
        out.append(info)
    return out

# ------------------------- ТРЕКЕР СЕССИЙ ----------------------------

def sess_state():
    return _jload("extras_sessions.json", {"running": None, "log": []})

def sess_start(game):
    d = sess_state()
    d["running"] = {"game": game.strip() or "Игра",
                    "start": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "_t": time.time()}
    _jsave("extras_sessions.json", d)
    return d

def sess_stop():
    d = sess_state()
    r = d.get("running")
    if not r:
        return d
    sec = max(0, int(time.time() - float(r.get("_t", time.time()))))
    d.setdefault("log", []).append({"game": r.get("game", "Игра"),
                                    "start": r.get("start"), "sec": sec})
    d["running"] = None
    _jsave("extras_sessions.json", d)
    return d

def sess_week():
    import datetime as _dt
    week = _dt.date.today() - _dt.timedelta(days=7)
    d = sess_state()
    totals = {}
    for s in d.get("log", []):
        try:
            if (s.get("start") or "")[:10] >= week.isoformat():
                g = s.get("game", "Игра")
                totals[g] = totals.get(g, 0) + int(s.get("sec", 0))
        except Exception:
            pass
    return sorted(totals.items(), key=lambda kv: -kv[1])[:10]

# ------------------------- АВТОЗАПУСК -------------------------------

_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
_RUN_NAME = "ContRolleR"

def _autostart_cmd():
    exe = sys.executable or "python"
    script = ""
    try:
        script = os.path.abspath(sys.modules["__main__"].__file__)
    except Exception:
        script = os.path.join(os.getcwd(), "main.py")
    if exe.lower().endswith(("python.exe", "pythonw.exe")):
        return f'"{exe}" "{script}"'
    return f'"{script}"'

def autostart_state():
    try:
        import winreg
        k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY)
        try:
            winreg.QueryValueEx(k, _RUN_NAME)
            return True
        except FileNotFoundError:
            return False
        finally:
            k.Close()
    except Exception:
        return False

def autostart_set(on):
    import winreg
    k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY, 0, winreg.KEY_SET_VALUE)
    try:
        if on:
            winreg.SetValueEx(k, _RUN_NAME, 0, winreg.REG_SZ, _autostart_cmd())
        else:
            try:
                winreg.DeleteValue(k, _RUN_NAME)
            except FileNotFoundError:
                pass
    finally:
        k.Close()

# ------------------------- ВКЛАДКА ----------------------------------

def build_tab(page, PAL, T=None):
    """Вкладка «Бонус». При любой ошибке возвращает карточку с текстом."""
    try:
        return _build_inner(page, PAL)
    except Exception as ex:
        import traceback
        print("Бонус: ошибка отрисовки вкладки:", ex)
        traceback.print_exc()
        try:
            import flet as ft
            return ft.Container(
                content=ft.Column([
                    ft.Icon(ft.Icons.ERROR_OUTLINE, size=40, color="#FF7B7B"),
                    ft.Text("Не удалось открыть вкладку «Бонус»", size=18,
                            weight=ft.FontWeight.BOLD, color=PAL.get("text", "#FFF")),
                    ft.Text(f"{type(ex).__name__}: {ex}", size=12,
                            color=PAL.get("text_sec", "#A0A0A0"),
                            text_align=ft.TextAlign.CENTER, width=380),
                ], horizontal_alignment=ft.CrossAxisAlignment.CENTER),
                alignment=ft.alignment.center, expand=True,
            )
        except Exception:
            raise

def _build_inner(page, PAL):
    import flet as ft
    _track_lang()
    stats = update_achievements()
    streak = update_streak()
    ach = _jload("extras_achievements.json", {})
    if not isinstance(ach, dict):
        ach = {}

    # --- значок «i» с объяснением вкладки ---
    def show_info(e=None):
        dlg = ft.AlertDialog(
            modal=True,
            title=ft.Text(_t("info_tip"), size=17, weight=ft.FontWeight.BOLD,
                          color=PAL.get("text", "#FFF")),
            content=ft.Container(
                ft.Text(_t("info_body"), size=13, color=PAL.get("text", "#FFF")),
                width=440),
            actions=[ft.TextButton(_t("ok"), on_click=lambda ev: _close_dlg(page, dlg))],
        )
        _open_dlg(page, dlg)

    info_btn = ft.IconButton(
        ft.Icons.INFO_OUTLINED, icon_color=PAL.get("text_sec", "#A0A0A0"),
        tooltip=_t("info_tip"), on_click=show_info)

    header = ft.Row([
        ft.Text(_t("tab_title"), size=26, weight=ft.FontWeight.BOLD,
                color=PAL.get("text", "#FFF")),
        ft.Container(expand=True),
        info_btn,
    ])

    cards = []

    # --- достижения ---
    ach_items = []
    all_defs = _ACH_ALL()
    ach_got = sum(1 for ad, _ic, _tg, _fn in all_defs if ad in ach)
    for aid, icon, target, fn in all_defs:
        try:
            cur = min(int(fn(stats)[0]), target)
        except Exception:
            cur = 0
        got = aid in ach
        names = _ACH_TEXT if _lang() == "ru" else _ACH_TEXT_EN
        nm, ds = names.get(aid, (aid, ""))
        ach_items.append(ft.Row([
            ft.Text(icon, size=20),
            ft.Column([
                ft.Text(nm, size=13, weight=ft.FontWeight.BOLD,
                        color=PAL.get("text", "#FFF") if got else PAL.get("text_sec", "#A0A0A0")),
                ft.Text(f"{ds}" + (f" · {_t('unlocked')}: {ach[aid].get('date', '')}" if got else ""),
                        size=11, color=PAL.get("text_sec", "#A0A0A0")),
                ft.ProgressBar(value=(1.0 if got else (cur / target if target else 0)),
                               width=220, height=6,
                               color=PAL.get("accent", "#8A63FF") if got else "#55505F",
                               bgcolor="#33303D"),
            ], spacing=3),
        ], spacing=10))
    cards.append(ft.Container(
        content=ft.Column([
            ft.Text(f"{_t('ach_title')} — {_t('unlocked')}: {ach_got}/{len(all_defs)}",
                    size=16, weight=ft.FontWeight.BOLD,
                    color=PAL.get("text", "#FFF"))] + ach_items, spacing=10),
        bgcolor=PAL.get("card", "#1D1830"), padding=14, border_radius=14))

    # --- стрик ---
    cards.append(ft.Container(
        content=ft.Row([
            ft.Column([
                ft.Text(f"{_t('streak_title')} 🔥", size=16, weight=ft.FontWeight.BOLD,
                        color=PAL.get("text", "#FFF")),
                ft.Text(f"{_t('streak_cur')}: {streak.get('cur', 0)} · "
                        f"{_t('streak_best')}: {streak.get('best', 0)}",
                        size=12, color=PAL.get("text_sec", "#A0A0A0")),
            ]),
        ]),
        bgcolor=PAL.get("card", "#1D1830"), padding=14, border_radius=14))

    # --- тестер геймпада ---
    pad = PadTester(PAL)
    cards.append(pad.build())

    # --- совпадения ---
    match_out = ft.Text("", size=12, color=PAL.get("text_sec", "#A0A0A0"))
    friend_field = ft.TextField(label=_t("match_hint"), width=260,
                                color=PAL.get("text", "#FFF"))

    def do_match(e=None):
        s = _settings().get("steam") or {}
        key = s.get("key") or s.get("steam_key")
        my_id = s.get("steamid") or s.get("steam_id")
        fid = (friend_field.value or "").strip()
        if not key or not my_id:
            match_out.value = _t("match_nokey")
        elif len(fid) != 17 or not fid.isdigit():
            match_out.value = _t("match_need")
        else:
            match_out.value = "…"
            try:
                match_out.update()
            except Exception:
                pass
            def worker():
                try:
                    res = compare_libs(key, my_id, fid)
                except Exception as ex2:
                    res = ("err", str(ex2))
                def done():
                    if res[0] == "ok":
                        both, only = res[1]
                        if not both and not only:
                            match_out.value = _t("match_none")
                        else:
                            lines = []
                            if both:
                                lines.append(_t("match_both") + ":")
                                lines += [f"• {g['name']}" for g in both[:10]]
                            if only:
                                lines.append(_t("match_only") + ":")
                                lines += [f"• {g['name']}" for g in only[:5]]
                            match_out.value = "\n".join(lines)
                    elif res[0] == "private":
                        match_out.value = _t("match_private")
                    else:
                        match_out.value = _t("match_none")
                    try:
                        match_out.update()
                    except Exception:
                        pass
                try:
                    page.run_thread(done)
                except Exception:
                    threading.Thread(target=done, daemon=True).start()
            threading.Thread(target=worker, daemon=True).start()

    cards.append(ft.Container(
        content=ft.Column([
            ft.Text("🔍 " + _t("match_title"), size=16, weight=ft.FontWeight.BOLD,
                    color=PAL.get("text", "#FFF")),
            ft.Row([friend_field,
                    ft.ElevatedButton(_t("match_btn"), on_click=do_match,
                                      color="#FFFFFF",
                                      bgcolor=PAL.get("accent", "#8A63FF"))], spacing=8),
            match_out,
        ], spacing=8),
        bgcolor=PAL.get("card", "#1D1830"), padding=14, border_radius=14))

    # --- вишлист ---
    wish_field = ft.TextField(label=_t("wish_hint"), width=260,
                              color=PAL.get("text", "#FFF"))
    wish_out = ft.Text("", size=12, color=PAL.get("text_sec", "#A0A0A0"))

    def do_wish_add(e=None):
        m = wish_add(wish_field.value)
        if m:
            wish_out.value = f"AppID {m} — OK"
            wish_field.value = ""
        else:
            wish_out.value = _t("match_need")
        try:
            wish_out.update()
        except Exception:
            pass

    def do_wish_check(e=None):
        wish_out.value = "…"
        try:
            wish_out.update()
        except Exception:
            pass
        def worker():
            rows = []
            try:
                for w in wish_check():
                    if w.get("disc"):
                        rows.append(f"• App {w['appid']}: {_t('wish_disc')} -{w['disc']}% "
                                    f"({w.get('price') or ''})")
                    elif w.get("free"):
                        rows.append(f"• App {w['appid']}: {_t('wish_free')}")
                    else:
                        rows.append(f"• App {w['appid']}: {_t('wish_nodisc')}")
            except Exception as ex2:
                rows = [f"• {ex2}"]
            def done():
                wish_out.value = "\n".join(rows) or _t("wish_nodisc")
                try:
                    wish_out.update()
                except Exception:
                    pass
            try:
                page.run_thread(done)
            except Exception:
                threading.Thread(target=done, daemon=True).start()
        threading.Thread(target=worker, daemon=True).start()

    cards.append(ft.Container(
        content=ft.Column([
            ft.Text("🎁 " + _t("wish_title"), size=16, weight=ft.FontWeight.BOLD,
                    color=PAL.get("text", "#FFF")),
            ft.Row([wish_field,
                    ft.ElevatedButton(_t("wish_add"), on_click=do_wish_add,
                                      color="#FFFFFF",
                                      bgcolor=PAL.get("accent", "#8A63FF")),
                    ft.ElevatedButton(_t("wish_check"), on_click=do_wish_check,
                                      color="#FFFFFF",
                                      bgcolor=PAL.get("accent", "#8A63FF"))], spacing=8),
            wish_out,
        ], spacing=8),
        bgcolor=PAL.get("card", "#1D1830"), padding=14, border_radius=14))

    # --- трекер сессий ---
    sess_field = ft.TextField(label=_t("sess_hint"), width=220,
                              color=PAL.get("text", "#FFF"))
    sess_out = ft.Text("", size=12, color=PAL.get("text_sec", "#A0A0A0"))

    def do_sess(e=None):
        d = sess_state()
        if d.get("running"):
            d = sess_stop()
            rows = [f"• {g}: {sec // 3600} ч {sec % 3600 // 60} мин"
                    for g, sec in sess_week()]
            sess_out.value = (_t("sess_week") + ":\n" + "\n".join(rows)) if rows else _t("sess_week")
        else:
            d = sess_start(sess_field.value)
            sess_out.value = f"{_t('sess_running')}: {d['running']['game']}"
        try:
            sess_out.update()
        except Exception:
            pass

    cards.append(ft.Container(
        content=ft.Column([
            ft.Text("⏱ " + _t("sess_title"), size=16, weight=ft.FontWeight.BOLD,
                    color=PAL.get("text", "#FFF")),
            ft.Row([sess_field,
                    ft.ElevatedButton(_t("sess_start"), on_click=do_sess,
                                      color="#FFFFFF",
                                      bgcolor=PAL.get("accent", "#8A63FF"))], spacing=8),
            sess_out,
        ], spacing=8),
        bgcolor=PAL.get("card", "#1D1830"), padding=14, border_radius=14))

    # --- автозапуск ---
    auto_sw = ft.Switch(value=autostart_state(), active_color=PAL.get("accent", "#8A63FF"))

    def do_auto(e):
        try:
            autostart_set(bool(e.control.value))
        except Exception:
            e.control.value = not bool(e.control.value)
        try:
            auto_sw.update()
        except Exception:
            pass

    auto_sw.on_change = do_auto
    cards.append(ft.Container(
        content=ft.Row([
            ft.Column([
                ft.Text("⚙ " + _t("auto_title"), size=16, weight=ft.FontWeight.BOLD,
                        color=PAL.get("text", "#FFF")),
                ft.Text(_t("auto_on"), size=12, color=PAL.get("text_sec", "#A0A0A0")),
            ]),
            ft.Container(expand=True),
            auto_sw,
        ]),
        bgcolor=PAL.get("card", "#1D1830"), padding=14, border_radius=14))

    return ft.Column([header] + cards, spacing=12, scroll=ft.ScrollMode.AUTO, expand=True)


# ------------------------- ДИАЛОГИ (совместимость) ------------------

def _open_dlg(page, dlg):
    try:
        page.open(dlg)
    except Exception:
        try:
            page.dialog = dlg
            dlg.open = True
            page.update()
        except Exception:
            pass

def _close_dlg(page, dlg):
    try:
        page.close(dlg)
    except Exception:
        try:
            dlg.open = False
            page.update()
        except Exception:
            pass
