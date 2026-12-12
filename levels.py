# -*- coding: utf-8 -*-
# =====================================================================
#  levels.py — система уровней ContRolleR
#
#  XP за пребывание в приложении: +10 каждые 5 минут (для Яндекс/Google,
#  проверку провайдера делает main.py). Пороги уровней 1-5 — заданы
#  вручную (200, 400, 700, 1050, 1500), дальше рост плавный, 50-й
#  уровень — ровно 100 000 XP. Каждый уровень — эмблема одного из
#  шести тиров: Бронза, Серебро, Золото, Платина, Алмаз, Легенда.
#  Данные — levels.json в %APPDATA%\ContRolleR.
# =====================================================================

import json
import os

import flet as ft

TICK_SECONDS = 300      # интервал начисления: 5 минут
XP_PER_TICK = 10        # сколько XP за один тик
MAX_LEVEL = 50
MAX_XP = 100000       # потолок XP: уровень 50


def _build_thresholds():
    """Пороги уровней (накопительно). 1-5 — как задумано, дальше
    плавный геометрический рост до ровно 100 000 на 50-м."""
    base = [200, 400, 700, 1050, 1500]
    r = (100000.0 / base[-1]) ** (1.0 / (MAX_LEVEL - len(base)))  # шаг 6..50
    th = [0] + base[:]                       # индекс = уровень
    for k in range(len(base) + 1, MAX_LEVEL + 1):
        v = int(round(base[-1] * (r ** (k - len(base)))))
        if v <= th[-1]:
            v = th[-1] + 1
        th.append(v)
    th[-1] = 100000                          # 50-й уровень ровно 100 000
    return th


THRESHOLDS = _build_thresholds()

# ------------------- самопроверка порогов ---------------------------
def _selfcheck():
    assert THRESHOLDS[1] == 200 and THRESHOLDS[2] == 400, "пороги 1-2 сломаны"
    assert THRESHOLDS[3] == 700 and THRESHOLDS[4] == 1050, "пороги 3-4 сломаны"
    assert THRESHOLDS[5] == 1500, "порог 5 сломан"
    assert THRESHOLDS[MAX_LEVEL] == 100000, "порог 50 сломан"
    assert all(THRESHOLDS[i] < THRESHOLDS[i + 1]
               for i in range(len(THRESHOLDS) - 1)), "пороги не монотонны"


_selfcheck()

# ------------------------- тиры эмблем ------------------------------
# (с какого, по какой, название, иконка, (цвет1, цвет2) градиента)
TIERS = [
    (1,  9,  "Бронза",   "\U0001F949", ("#B0793F", "#E8C08A")),
    (10, 19, "Серебро",  "\U0001F948", ("#8E9BAB", "#E6ECF2")),
    (20, 29, "Золото",   "\U0001F947", ("#C89B1E", "#FFE79A")),
    (30, 39, "Платина",  "\U0001F4A0", ("#3FBFB0", "#A6F0E6")),
    (40, 49, "Алмаз",    "\U0001F48E", ("#3E8FE0", "#A8D8FF")),
    (50, 50, "Легенда",  "\U0001F451", ("#8E5AE8", "#F5D06F")),
]


def tier_of(lvl):
    lvl = max(1, int(lvl or 0))
    for t in TIERS:
        if t[0] <= lvl <= t[1]:
            return t
    return TIERS[-1]


# --------------------------- хранение -------------------------------
def _data_dir():
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, "ContRolleR")


DATA_FILE = os.path.join(_data_dir(), "levels.json")


def load_levels():
    """Читает levels.json; всегда возвращает словарь с xp и total."""
    try:
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            d = json.load(f)
        return {"xp": int(d.get("xp", 0)),
                "total": int(d.get("total", d.get("xp", 0)))}
    except Exception:
        return {"xp": 0, "total": 0}


def add_xp(amount):
    """Начисляет XP и возвращает {'xp','level','prev_level'}.
    None — только если файл недоступен (записать не смогли)."""
    try:
        amount = int(amount or 0)
        if amount <= 0:
            return None
        d = load_levels()
        prev = level_of(d["xp"])
        d["xp"] = min(int(d["xp"]) + amount, MAX_XP)
        d["total"] = int(d.get("total", d["xp"] - amount)) + amount
        os.makedirs(_data_dir(), exist_ok=True)
        with open(DATA_FILE, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)
        return {"xp": d["xp"], "level": level_of(d["xp"]),
                "prev_level": prev}
    except Exception:
        return None


def ensure_xp(min_xp):
    """Гарантирует XP не ниже min_xp (и не выше потолка MAX_XP).
    Возвращает {'xp','level','prev_level'} или None при ошибке записи."""
    try:
        d = load_levels()
        prev = level_of(d["xp"])
        d["xp"] = max(int(d.get("xp", 0)), int(min_xp))
        d["xp"] = min(d["xp"], MAX_XP)
        if d.get("total", 0) < d["xp"]:
            d["total"] = d["xp"]
        os.makedirs(_data_dir(), exist_ok=True)
        with open(DATA_FILE, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)
        return {"xp": d["xp"], "level": level_of(d["xp"]),
                "prev_level": prev}
    except Exception:
        return None


def level_of(xp):
    """Уровень по накопленному XP: 0 (нет уровня) … 50."""
    xp = max(0, int(xp or 0))
    lvl = 0
    for i in range(1, MAX_LEVEL + 1):
        if xp >= THRESHOLDS[i]:
            lvl = i
        else:
            break
    return lvl


def profile_lines(xp):
    """Строка уровня для карточки профиля."""
    xp = max(0, int(xp or 0))
    lvl = level_of(xp)
    if lvl >= MAX_LEVEL:
        return f"Уровень 50 · Легенда · {xp} XP"
    if lvl <= 0:
        need = THRESHOLDS[1] - xp
        return f"Уровень 0 · {xp} XP (до 1 уровня: {need})"
    t = tier_of(lvl)
    need = THRESHOLDS[lvl + 1] - xp
    return (f"Уровень {lvl} · {t[2]} {t[3]} · {xp} XP "
            f"(до следующего: {need})")


# ------------------------- эмблема (Flet) ---------------------------
def badge(lvl, xp=None, radius=26, on_click=None):
    """Круглая эмблема уровня: градиентное кольцо тира, иконка тира
    и крупная жирная цифра уровня. Чистый Flet, без картинок."""
    lvl = int(lvl or 0)
    tier = tier_of(lvl)
    r = int(radius)
    inner_r = max(4, r - 3)
    c1, c2 = tier[4]

    tip = f"{tier[2]} · Уровень {lvl}"
    if xp is not None:
        tip += f" · {int(xp)} XP"

    ring = ft.Container(
        width=r * 2,
        height=r * 2,
        border_radius=r,
        gradient=ft.LinearGradient(
            begin=ft.alignment.top_left,
            end=ft.alignment.bottom_right,
            colors=[c1, c2],
        ),
        padding=3,
        tooltip=tip,
        on_click=on_click,
        content=ft.Container(
            width=(r - 3) * 2,
            height=(r - 3) * 2,
            border_radius=inner_r,
            bgcolor="#17171F",
            alignment=ft.alignment.center,
            content=ft.Column(
                [
                    ft.Text(tier[3], size=max(9, int(r * 0.40)),
                            text_align=ft.TextAlign.CENTER),
                    ft.Text(str(lvl), size=max(12, int(r * 0.62)),
                            weight=ft.FontWeight.BOLD,
                            color="#FFFFFF",
                            text_align=ft.TextAlign.CENTER),
                ],
                spacing=0,
                alignment=ft.MainAxisAlignment.CENTER,
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                tight=True,
            ),
        ),
    )
    return ring


# Защита: модуль импортируется только при корректной геометрии уровней
assert THRESHOLDS[5] == 1500 and THRESHOLDS[50] == 100000
