# =====================================================================
#  weather.py — вкладка «Погода» для ContRolleR
#
#  Логика города:
#    1) если город уже сохранён (weather_city.json) — сразу грузим погоду;
#    2) если нет — определяем по IP и ПОКАЗЫВАЕМ ПОДТВЕРЖДЕНИЕ:
#       «Да, это мой город» / «Нет, введу сам»;
#    3) сохраняем город ТОЛЬКО после подтверждения пользователя.
# =====================================================================

import json
import os
import time
import datetime
import urllib.request
import urllib.parse

import flet as ft

CITY_FILE = "weather_city.json"
FORECAST_CACHE_FILE = "weather_cache.json"
FORECAST_TTL_SEC = 1800  # 30 минут — свежий прогноз

CARD = "#1A1A2E"
ACCENT = "#2E1A3F"

WEEKDAYS = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]

WMO_TEXT = {
    0: "Ясно", 1: "Преимущественно ясно", 2: "Переменная облачность", 3: "Облачно",
    45: "Туман", 48: "Изморозь",
    51: "Морось", 53: "Морось", 55: "Сильная морось",
    56: "Ледяная морось", 57: "Ледяная морось",
    61: "Небольшой дождь", 63: "Дождь", 65: "Сильный дождь",
    66: "Ледяной дождь", 67: "Ледяной дождь",
    71: "Небольшой снег", 73: "Снег", 75: "Сильный снег", 77: "Снежные зёрна",
    80: "Ливень", 81: "Ливень", 82: "Сильный ливень",
    85: "Снежный ливень", 86: "Сильный снежный ливень",
    95: "Гроза", 96: "Гроза с градом", 99: "Сильная гроза с градом",
}

WMO_ICON = {
    0: ft.Icons.WB_SUNNY, 1: ft.Icons.WB_SUNNY, 2: ft.Icons.WB_CLOUDY, 3: ft.Icons.CLOUD,
    45: ft.Icons.FOGGY, 48: ft.Icons.FOGGY,
    51: ft.Icons.GRAIN, 53: ft.Icons.GRAIN, 55: ft.Icons.GRAIN,
    61: ft.Icons.WATER_DROP, 63: ft.Icons.WATER_DROP, 65: ft.Icons.WATER_DROP,
    66: ft.Icons.AC_UNIT, 67: ft.Icons.AC_UNIT,
    71: ft.Icons.AC_UNIT, 73: ft.Icons.AC_UNIT, 75: ft.Icons.AC_UNIT, 77: ft.Icons.AC_UNIT,
    80: ft.Icons.WATER_DROP, 81: ft.Icons.WATER_DROP, 82: ft.Icons.WATER_DROP,
    85: ft.Icons.AC_UNIT, 86: ft.Icons.AC_UNIT,
    95: ft.Icons.FLASH_ON, 96: ft.Icons.FLASH_ON, 99: ft.Icons.FLASH_ON,
}


def wmo_text(code):
    return WMO_TEXT.get(code, "Неизвестно")


def wmo_icon(code):
    return WMO_ICON.get(code, ft.Icons.CLOUD)


def _http_json(url, timeout=8):
    """Запрос к API с обработкой сетевых ошибок. Возвращает None при сбое."""
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())
    except Exception as e:
        print(f"Ошибка сети при запросе {url}: {e}")
        return None


def ip_locate():
    """Определяет город по IP провайдера. Возвращает (город, широта, долгота)."""
    d = _http_json("http://ip-api.com/json/?fields=status,city,lat,lon&lang=ru", timeout=6)
    if d and d.get("status") == "success":
        return d.get("city"), d.get("lat"), d.get("lon")
    return None, None, None


def geocode(name):
    """Ищет город по названию. Возвращает список кандидатов."""
    url = ("https://geocoding-api.open-meteo.com/v1/search?name="
           + urllib.parse.quote(name) + "&count=5&language=ru&format=json")
    d = _http_json(url)
    if not d:
        return list()
    out = list()
    for r in d.get("results", list()):
        label = ", ".join([x for x in [r.get("name"), r.get("admin1"), r.get("country")] if x])
        out.append({"label": label, "lat": r["latitude"], "lon": r["longitude"]})
    return out


def save_city(city, lat, lon):
    """Сохраняем город ТОЛЬКО после явного подтверждения пользователем."""
    try:
        with open(CITY_FILE, "w", encoding="utf-8") as f:
            json.dump({"city": city, "lat": lat, "lon": lon}, f)
    except Exception as e:
        print("Не удалось сохранить город:", e)


def load_city():
    if not os.path.exists(CITY_FILE):
        return None
    try:
        with open(CITY_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def forget_city():
    """Стирает сохранённый город (нужно, чтобы снова показалось подтверждение)."""
    try:
        if os.path.exists(CITY_FILE):
            os.remove(CITY_FILE)
    except Exception as e:
        print("Не удалось удалить сохранённый город:", e)


def save_forecast_cache(city, data):
    try:
        with open(FORECAST_CACHE_FILE, "w", encoding="utf-8") as f:
            json.dump({"ts": time.time(), "city": city, "data": data}, f)
    except Exception as e:
        print("Не удалось сохранить кэш прогноза:", e)


def load_forecast_cache(city, fresh_only=False):
    if not os.path.exists(FORECAST_CACHE_FILE):
        return None
    try:
        with open(FORECAST_CACHE_FILE, "r", encoding="utf-8") as f:
            blob = json.load(f)
        if blob.get("city") != city:
            return None
        if fresh_only and time.time() - blob.get("ts", 0) > FORECAST_TTL_SEC:
            return None
        return blob.get("data")
    except Exception:
        return None


def fetch_forecast(lat, lon):
    url = (
        "https://api.open-meteo.com/v1/forecast"
        f"?latitude={lat}&longitude={lon}"
        "&hourly=temperature_2m,weathercode,precipitation_probability"
        "&daily=weathercode,temperature_2m_max,temperature_2m_min,"
        "precipitation_sum,wind_speed_10m_max"
        "&timezone=auto&forecast_days=16"
    )
    return _http_json(url, timeout=12)


def weather_view(page, on_back):
    view = {
        "mode": "today", "city": None, "lat": None, "lon": None,
        "forecast": None, "error": "", "candidates": None,
        "detected": None,   # {"city": ..., "lat": ..., "lon": ...} или None
        "draft": "", "stale": False,
    }

    root = ft.Column(spacing=12, expand=True, scroll=ft.ScrollMode.AUTO)

    def header():
        return ft.Row(
            [
                ft.TextButton("← Назад", icon=ft.Icons.ARROW_BACK, on_click=lambda e: on_back()),
                ft.Container(expand=True),
                ft.Text(view["city"] or "Определяю город…", size=26,
                        weight=ft.FontWeight.BOLD, color=ft.Colors.WHITE),
                ft.Container(expand=True),
                ft.Container(width=100),
            ],
        )

    def set_mode(k):
        view["mode"] = k
        rebuild()

    def mode_buttons():
        opts = [("today", "Сегодня"), ("tomorrow", "Завтра"),
                ("week", "Неделя"), ("month", "Месяц")]
        row = ft.Row(spacing=8)
        for key, label in opts:
            row.controls.append(ft.ElevatedButton(
                label,
                bgcolor=ACCENT if view["mode"] == key else CARD,
                color=ft.Colors.WHITE,
                on_click=lambda e, k=key: set_mode(k),
            ))
        return row

    def day_card(d):
        try:
            wd = WEEKDAYS[datetime.date.fromisoformat(d["date"]).weekday()]
        except Exception:
            wd = d["date"]
        return ft.Container(
            content=ft.Row(
                [
                    ft.Column([
                        ft.Text(wd, size=14, weight=ft.FontWeight.BOLD, color=ft.Colors.WHITE),
                        ft.Text(d["date"][8:10] + "." + d["date"][5:7],
                                size=12, color=ft.Colors.WHITE54),
                    ]),
                    ft.Icon(wmo_icon(d["code"]), size=30, color=ft.Colors.WHITE),
                    ft.Column([
                        ft.Text(wmo_text(d["code"]), size=13, color=ft.Colors.WHITE54),
                        ft.Text(f"{d['tmin']}° / {d['tmax']}°", size=16,
                                weight=ft.FontWeight.BOLD, color=ft.Colors.WHITE),
                    ]),
                    ft.Column([
                        ft.Text(f"Осадки: {d['precip']} мм", size=12, color=ft.Colors.WHITE54),
                        ft.Text(f"Ветер: {d['wind']} м/с", size=12, color=ft.Colors.WHITE54),
                    ]),
                ],
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            ),
            bgcolor=CARD, padding=12, border_radius=10,
        )

    def hourly_strip(day_index):
        h = view["forecast"].get("hourly") if view["forecast"] else None
        if not h:
            return ft.Container()
        target = view["forecast"]["days"][day_index]["date"]
        times = h.get("time", list())
        temps = h.get("temperature_2m", list())
        codes = h.get("weathercode", list())
        probs = h.get("precipitation_probability", list())
        cards = list()
        for i, t in enumerate(times):
            if not t.startswith(target):
                continue
            prob = probs[i] if i < len(probs) and probs[i] is not None else 0
            temp = round(temps[i]) if i < len(temps) else 0
            code = codes[i] if i < len(codes) else 0
            cards.append(ft.Container(
                content=ft.Column([
                    ft.Text(t[11:13] + ":00", size=12, color=ft.Colors.WHITE54),
                    ft.Icon(wmo_icon(code), size=24, color=ft.Colors.WHITE),
                    ft.Text(f"{temp}°", size=14, weight=ft.FontWeight.BOLD,
                            color=ft.Colors.WHITE),
                    ft.Text(f"{prob}%", size=10, color=ft.Colors.WHITE38),
                ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=2),
                bgcolor=CARD, padding=10, border_radius=10, width=78,
            ))
        return ft.Row(cards, scroll=ft.ScrollMode.AUTO, spacing=8)

    def build_mode_content():
        days = view["forecast"]["days"]
        if view["mode"] == "today":
            return ft.Column([
                day_card(days[0]),
                ft.Text("Почасово:", size=14, color=ft.Colors.WHITE54),
                hourly_strip(0),
            ], spacing=10)
        if view["mode"] == "tomorrow":
            if len(days) < 2:
                return ft.Text("Данных о завтрашнем дне нет", color=ft.Colors.WHITE54)
            return ft.Column([
                day_card(days[1]),
                ft.Text("Почасово:", size=14, color=ft.Colors.WHITE54),
                hourly_strip(1),
            ], spacing=10)
        if view["mode"] == "week":
            return ft.Column([day_card(d) for d in days[:7]], spacing=8)
        return ft.Column([
            ft.Text("Честно: ни одна метеослужба не даёт прогноз дальше 16 дней. "
                    "Ниже — максимум, который физически достоверен.",
                    size=13, color=ft.Colors.WHITE38),
            ft.Column([day_card(d) for d in days], spacing=8),
        ], spacing=10)

    def do_search(e=None):
        name = (view["draft"] or "").strip()
        if not name:
            return
        res = geocode(name)
        view["candidates"] = res if res else "empty"
        rebuild()

    def pick(cand):
        # выбор из списка = явное подтверждение, сохраняем
        save_city(cand["label"], cand["lat"], cand["lon"])
        view["candidates"] = None
        view["error"] = ""
        start_loading()

    # --- подтверждение города, найденного по IP ---
    def confirm_city(e=None):
        d = view["detected"]
        if not d:
            return
        save_city(d["city"], d["lat"], d["lon"])
        view["error"] = ""
        start_loading()

    def decline_city(e=None):
        # пользователь не подтвердил — город НЕ сохраняем, даём ввести свой
        view["error"] = "ipfail"
        rebuild()

    def change_city_anyway(e=None):
        # «это не мой город» прямо из работающей погоды:
        # стираем сохранение и показываем подтверждение заново
        forget_city()
        view["city"] = None
        view["forecast"] = None
        view["stale"] = False
        view["candidates"] = None
        view["draft"] = ""
        precise_check()

    def confirm_screen():
        d = view["detected"] or dict()
        return ft.Column(
            [
                ft.Icon(ft.Icons.PLACE, size=48, color=ft.Colors.WHITE54),
                ft.Text("Похоже, вы здесь:", size=16, color=ft.Colors.WHITE54),
                ft.Text(d.get("city", "—"), size=34, weight=ft.FontWeight.BOLD,
                        color=ft.Colors.WHITE, text_align=ft.TextAlign.CENTER),
                ft.Text("Сохранить этот город для прогноза погоды?",
                        size=14, color=ft.Colors.WHITE54),
                ft.Row(
                    [
                        ft.ElevatedButton("Да, это мой город",
                                          bgcolor=ACCENT, color=ft.Colors.WHITE,
                                          on_click=confirm_city),
                        ft.OutlinedButton("Нет, введу сам",
                                          on_click=decline_city),
                    ],
                    alignment=ft.MainAxisAlignment.CENTER, spacing=12,
                ),
            ],
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            spacing=12,
        )

    def city_picker():
        parts = list()
        d = view["detected"]
        if d:
            parts.append(ft.Text(
                f"IP-проверка подсказала: {d.get('city')}. "
                "Если это неверно (провайдер может числиться в другом узле) — введи город сам:",
                size=14, color=ft.Colors.WHITE54,
            ))
        else:
            parts.append(ft.Text("Введи свой город:", size=14, color=ft.Colors.WHITE54))
        parts.append(ft.Row([
            ft.TextField(value=view["draft"], width=280, hint_text="Например: Мариуполь",
                         on_change=lambda e: view.__setitem__("draft", e.control.value),
                         on_submit=do_search),
            ft.ElevatedButton("Найти", bgcolor=ACCENT, color=ft.Colors.WHITE,
                              on_click=do_search),
        ]))
        if view["candidates"] == "empty":
            parts.append(ft.Text("Ничего не нашлось. Попробуй написать иначе.",
                                 color=ft.Colors.WHITE38, size=13))
        elif view["candidates"]:
            for cand in view["candidates"]:
                parts.append(ft.ElevatedButton(
                    cand["label"],
                    bgcolor=CARD, color=ft.Colors.WHITE,
                    on_click=lambda e, c=cand: pick(c),
                ))
        return ft.Column(parts, spacing=10)

    def precise_check():
        c, lat, lon = ip_locate()
        if c:
            view["detected"] = {"city": c, "lat": lat, "lon": lon}
            view["candidates"] = None
            view["draft"] = c
            view["error"] = "confirm"
        else:
            view["error"] = "ipfail"
        rebuild()

    def rebuild():
        parts = [header()]
        if view["error"] == "confirm":
            parts.append(confirm_screen())
            root.controls = parts
            root.update()
            return
        if view["error"] == "ipfail":
            parts.append(city_picker())
            root.controls = parts
            root.update()
            return
        if view["error"]:
            parts.append(ft.Icon(ft.Icons.CLOUD_OFF, size=48, color=ft.Colors.WHITE38))
            parts.append(ft.Text(view["error"], size=14, color=ft.Colors.WHITE54))
            parts.append(ft.ElevatedButton("Повторить", bgcolor=ACCENT,
                                           color=ft.Colors.WHITE,
                                           on_click=lambda e: start_loading()))
            parts.append(ft.TextButton("Сменить город", icon=ft.Icons.EDIT_LOCATION_ALT,
                                       on_click=lambda e: change_city_anyway()))
            root.controls = parts
            root.update()
            return
        if not view["forecast"]:
            parts.append(ft.ProgressRing())
            parts.append(ft.Text("Загружаю погоду…", color=ft.Colors.WHITE54))
            root.controls = parts
            root.update()
            return
        if view["stale"]:
            parts.append(ft.Text(
                "Сеть зажата — показан сохранённый прогноз (может быть устаревшим).",
                size=13, color=ft.Colors.WHITE38,
            ))
        parts.append(mode_buttons())
        parts.append(build_mode_content())
        parts.append(ft.TextButton(
            "Это не мой город? Сменить",
            icon=ft.Icons.MY_LOCATION,
            on_click=lambda e: change_city_anyway(),
        ))
        root.controls = parts
        root.update()

    def start_loading():
        view["forecast"] = None
        view["error"] = ""
        view["stale"] = False
        rebuild()

        def work():
            city = load_city()
            if city:
                # город уже подтверждён и сохранён ранее — работаем с ним
                view["detected"] = None
            else:
                # города нет: определяем по IP и показываем ПОДТВЕРЖДЕНИЕ,
                # ничего не сохраняя без ведома пользователя
                c, lat, lon = ip_locate()
                if c:
                    view["detected"] = {"city": c, "lat": lat, "lon": lon}
                    view["error"] = "confirm"
                    rebuild()
                    return
                view["error"] = "ipfail"
                rebuild()
                return
            view["city"] = city["city"]
            view["lat"] = city["lat"]
            view["lon"] = city["lon"]
            rebuild()

            data = fetch_forecast(city["lat"], city["lon"])
            if data is not None:
                save_forecast_cache(city["city"], data)
            else:
                stale = load_forecast_cache(city["city"], fresh_only=False)
                if stale is not None:
                    view["stale"] = True
                    data = stale

            if data is None:
                view["error"] = "Сеть не дотянулась до метеосервера. Попробуйте позже."
                rebuild()
                return

            daily = data.get("daily", dict())
            d_time = daily.get("time", list())
            d_code = daily.get("weathercode", list())
            d_tmax = daily.get("temperature_2m_max", list())
            d_tmin = daily.get("temperature_2m_min", list())
            d_prec = daily.get("precipitation_sum", list())
            d_wind = daily.get("wind_speed_10m_max", list())
            days = list()
            for i, ds in enumerate(d_time):
                def pick_at(arr, fallback):
                    return arr[i] if i < len(arr) else fallback
                days.append({
                    "date": ds,
                    "code": pick_at(d_code, 0),
                    "tmax": round(pick_at(d_tmax, 0)),
                    "tmin": round(pick_at(d_tmin, 0)),
                    "precip": pick_at(d_prec, 0),
                    "wind": round(pick_at(d_wind, 0) / 3.6, 1),
                })
            view["forecast"] = {"days": days, "hourly": data.get("hourly", dict())}
            rebuild()

        page.run_thread(work)

    def delayed_start():
        time.sleep(0.3)
        start_loading()

    page.run_thread(delayed_start)
    return root
