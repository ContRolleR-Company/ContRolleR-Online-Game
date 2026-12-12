# =====================================================================
#  ContRolleR — вкладка «Бонус» (extras.py)
#
#  Три фичи для нескольких пользователей:
#    1. ДОСТИЖЕНИЯ      — ачивки за время в приложении, библиотеку,
#                         друзей, геймпад и новогоднее настроение
#    2. ТЕСТЕР ГЕЙМПАДА — живые оси, крестовина и кнопки (pygame или
#                         системный DirectInput, без новых пакетов)
#    3. «ЧТО СОВПАДАЕТ?»— пересечение твоей библиотеки с библиотекой
#                         друга через Steam Web API (нужен твой ключ
#                         со вкладки Steam apps и открытый профиль друга)
#
#  Данные живут рядом с остальными: %APPDATA%\ContRolleR\extras_*.json
#  Цвета и язык подхватываются у main.py — тема меняется вместе со всем
#  приложением. Если main.py недоступен, модуль работает на запасных
#  цветах и русском языке, ничего не роняя.
# =====================================================================

import sys
import os
import json
import time
import ctypes
import ctypes.wintypes
import threading
import traceback
import urllib.request

import flet as ft


# ---------- доступ к главному модулю: цвета, язык, файлы данных ----------

def _M():
    """Главный модуль (main.py). Он импортирует нас, поэтому живёт в
    sys.modules под именем "__main__" (python main.py) или "main"."""
    for name in ("__main__", "main"):
        m = sys.modules.get(name)
        if m is not None and hasattr(m, "PALETTES"):
            return m
    return None


def _data_dir():
    m = _M()
    if m is not None and hasattr(m, "_data_dir"):
        try:
            return m._data_dir()
        except Exception:
            pass
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    d = os.path.join(base, "ContRolleR")
    try:
        os.makedirs(d, exist_ok=True)
    except Exception:
        pass
    return d


ACH_FILE = os.path.join(_data_dir(), "extras_achievements.json")
PAD_FILE = os.path.join(_data_dir(), "extras_gamepad.json")


# ---------- язык: свои строки, фолбэк как у main ----------

LANGS = ("ru", "uk", "en", "es", "pt", "de", "pl", "fr", "tr", "it")

TR = {
    "sidebar_extras": {
        "ru": "Бонус", "uk": "Бонус", "en": "Extras", "es": "Extras",
        "pt": "Extras", "de": "Extras", "pl": "Bonusy", "fr": "Bonus",
        "tr": "Ekstralar", "it": "Extra",
    },
    "tab_ach": {
        "ru": "Достижения", "uk": "Досягнення", "en": "Achievements",
        "es": "Logros", "pt": "Conquistas", "de": "Erfolge",
        "pl": "Osiągnięcia", "fr": "Succès", "tr": "Başarımlar",
        "it": "Obiettivi",
    },
    "tab_pad": {
        "ru": "Геймпад", "uk": "Геймпад", "en": "Gamepad", "es": "Mando",
        "pt": "Controle", "de": "Gamepad", "pl": "Pad", "fr": "Manette",
        "tr": "Oyun kolu", "it": "Controller",
    },
    "tab_match": {
        "ru": "Что совпадает?", "uk": "Що збігається?",
        "en": "What matches?", "es": "¿Qué coincide?",
        "pt": "O que coincide?", "de": "Was passt zusammen?",
        "pl": "Co się zgrywa?", "fr": "Des jeux en commun ?",
        "tr": "Neler ortak?", "it": "Cosa avete in comune?",
    },
    "ach_opened": {
        "ru": "Открыто", "uk": "Відкрито", "en": "Unlocked",
        "es": "Desbloqueados", "pt": "Desbloqueadas", "de": "Freigeschaltet",
        "pl": "Odblokowane", "fr": "Débloqués", "tr": "Açıldı",
        "it": "Sbloccati",
    },
    "ach_check": {
        "ru": "Проверить заново", "uk": "Перевірити знову", "en": "Check again",
        "es": "Comprobar de nuevo", "pt": "Verificar de novo",
        "de": "Erneut prüfen", "pl": "Sprawdź ponownie", "fr": "Revérifier",
        "tr": "Yeniden kontrol et", "it": "Ricontrolla",
    },
    "ach_done_on": {
        "ru": "получено", "uk": "отримано", "en": "earned",
        "es": "conseguido", "pt": "conquistado", "de": "verdient",
        "pl": "zdobyto", "fr": "obtenu", "tr": "kazanıldı", "it": "ottenuto",
    },
    "ach_locked": {
        "ru": "закрыто", "uk": "закрито", "en": "locked", "es": "bloqueado",
        "pt": "trancado", "de": "gesperrt", "pl": "zablokowane",
        "fr": "verrouillé", "tr": "kilitli", "it": "bloccato",
    },
    "pad_none": {
        "ru": "Геймпад не найден. Подключи контроллер и нажми «Пересканировать». Если играешь с Xbox-джойстиком, а он не виден — он живёт в XInput: установи pygame (pip install pygame), и вкладка увидит и его.",
        "uk": "Геймпад не знайдено. Підключи контролер і натисни «Пересканувати». Якщо граєш з Xbox-джойстиком, а він не видно — він живе в XInput: встанови pygame (pip install pygame), і вкладка побачить і його.",
        "en": "No gamepad found. Connect a controller and press Rescan. If your Xbox controller stays invisible, it lives in XInput: install pygame (pip install pygame) and the tab will see it too.",
        "es": "No se detectó ningún mando. Conecta un controlador y pulsa Rebuscar. Si tu mando de Xbox no aparece, vive en XInput: instala pygame (pip install pygame) y esta pestaña lo verá.",
        "pt": "Nenhum controle encontrado. Conecte um gamepad e toque em Redigitalizar. Se o controle de Xbox não aparecer, ele vive no XInput: instale pygame (pip install pygame) e esta aba o verá.",
        "de": "Kein Gamepad gefunden. Controller anschließen und Neu scannen drücken. Wenn dein Xbox-Controller unsichtbar bleibt, lebt er in XInput: Installiere pygame (pip install pygame), dann sieht der Reiter ihn auch.",
        "pl": "Nie znaleziono pada. Podłącz kontroler i naciśnij Skanuj ponownie. Jeśli pada od Xboxa nie widać, żyje on w XInput: zainstaluj pygame (pip install pygame), a zakładka go zobaczy.",
        "fr": "Aucune manette détectée. Branche une manette et appuie sur Rescanner. Si ta manette Xbox reste invisible, elle vit en XInput : installe pygame (pip install pygame) et cet onglet la verra.",
        "tr": "Oyun kolu bulunamadı. Bir denetleyici bağla ve Yeniden tara'ya bas. Xbox kolu görünmüyorsa XInput'da yaşıyor: pygame kur (pip install pygame), bu sekme onu da görecek.",
        "it": "Nessun controller trovato. Collega un gamepad e premi Ricarica. Se il controller Xbox resta invisibile, vive in XInput: installa pygame (pip install pygame) e questa scheda lo vedrà.",
    },
    "pad_rescan": {
        "ru": "Пересканировать", "uk": "Пересканувати", "en": "Rescan",
        "es": "Rebuscar", "pt": "Redigitalizar", "de": "Neu scannen",
        "pl": "Skanuj ponownie", "fr": "Rescanner", "tr": "Yeniden tara",
        "it": "Ricarica",
    },
    "pad_backend": {
        "ru": "движок", "uk": "рушій", "en": "backend", "es": "motor",
        "pt": "motor", "de": "Engine", "pl": "silnik", "fr": "moteur",
        "tr": "motor", "it": "engine",
    },
    "pad_axes": {
        "ru": "Оси", "uk": "Осі", "en": "Axes", "es": "Ejes", "pt": "Eixos",
        "de": "Achsen", "pl": "Osie", "fr": "Axes", "tr": "Eksenler",
        "it": "Assi",
    },
    "pad_buttons": {
        "ru": "Кнопки", "uk": "Кнопки", "en": "Buttons", "es": "Botones",
        "pt": "Botões", "de": "Knöpfe", "pl": "Przyciski", "fr": "Boutons",
        "tr": "Düğmeler", "it": "Pulsanti",
    },
    "pad_pov": {
        "ru": "Крестовина", "uk": "Крестовина", "en": "D-pad",
        "es": "Cruzeta", "pt": "D-pad", "de": "Steuerkreuz", "pl": "D-pad",
        "fr": "Croix", "tr": "D-pad", "it": "Croce",
    },
    "pad_neutral": {
        "ru": "нейтраль", "uk": "нейтраль", "en": "neutral", "es": "neutro",
        "pt": "neutro", "de": "neutral", "pl": "neutralny", "fr": "neutre",
        "tr": "nötr", "it": "neutro",
    },
    "match_intro": {
        "ru": "Выбери друга и узнай, какие игры у вас общие — и что можно подсмотреть у него в коллекции. Нужен твой ключ Steam на вкладке «Steam apps», а у друга — открытый профиль и публичные «Детали игры» в настройках Steam.",
        "uk": "Вибери друга і дізнайся, які ігри у вас спільні — і що можна піддивитися в його колекції. Потрібен твій ключ Steam на вкладці «Steam apps», а в друга — відкритий профіль і публічні «Деталі гри» в налаштуваннях Steam.",
        "en": "Pick a friend and see which games you share — and what you can peek at in their collection. Needs your Steam key on the Steam apps tab, plus an open profile and public Game details in your friend's Steam settings.",
        "es": "Elige un amigo y descubre qué juegos tenéis en común — y qué puedes espiar en su colección. Necesita tu clave Steam en la pestaña Steam apps, un perfil abierto de tu amigo y los Detalles del juego públicos en su configuración de Steam.",
        "pt": "Escolha um amigo e descubra quais jogos vocês têm em comum — e o que pode espiar na coleção dele. Precisa da sua chave Steam na aba Steam apps, um perfil aberto do amigo e os Detalhes do jogo públicos nas configurações do Steam.",
        "de": "Wähle einen Freund und sehe, welche Spiele ihr gemeinsam habt — und was du dir in seiner Sammlung abschauen kannst. Braucht deinen Steam-Schlüssel im Reiter Steam apps, ein offenes Profil des Freundes und öffentliche Spieldetails in seinen Steam-Einstellungen.",
        "pl": "Wybierz znajomego i sprawdź, które gry macie wspólne — i co możesz podejrzeć w jego kolekcji. Potrzebny twój klucz Steam w zakładce Steam apps, otwarty profil znajomego i publiczne Szczegóły gry w jego ustawieniach Steam.",
        "fr": "Choisis un ami et découvre quels jeux vous avez en commun — et ce que tu peux glaner dans sa collection. Il faut ta clé Steam dans l'onglet Steam apps, un profil ouvert chez l'ami et des Détails de jeu publics dans ses réglages Steam.",
        "tr": "Bir arkadaş seç ve hangi oyunların ortak olduğunu gör — koleksiyonunda neler var diye de göz at. Steam apps sekmesindeki Steam anahtarın, arkadaşının açık profili ve Steam ayarlarında herkese açık Oyun ayrıntıları gerekir.",
        "it": "Scegli un amico e scopri quali giochi avete in comune — e cosa puoi sbirciare nella sua collezione. Serve la tua chiave Steam nella scheda Steam apps, un profilo aperto dell'amico e i Dettagli di gioco pubblici nelle sue impostazioni Steam.",
    },
    "match_select": {
        "ru": "Друг", "uk": "Друг", "en": "Friend", "es": "Amigo",
        "pt": "Amigo", "de": "Freund", "pl": "Znajomy", "fr": "Ami",
        "tr": "Arkadaş", "it": "Amico",
    },
    "match_check": {
        "ru": "Сравнить библиотеки", "uk": "Порівняти бібліотеки",
        "en": "Compare libraries", "es": "Comparar bibliotecas",
        "pt": "Comparar bibliotecas", "de": "Bibliotheken vergleichen",
        "pl": "Porównaj biblioteki", "fr": "Comparer les bibliothèques",
        "tr": "Kütüphaneleri karşılaştır", "it": "Confronta le librerie",
    },
    "match_need_key": {
        "ru": "Сначала добавь ключ Steam и свой SteamID на вкладке «Steam apps» — без них Steam не покажет чужую библиотеку.",
        "uk": "Спочатку додай ключ Steam і свій SteamID на вкладці «Steam apps» — без них Steam не покаже чужу бібліотеку.",
        "en": "First add your Steam key and SteamID on the Steam apps tab — without them Steam won't reveal anyone's library.",
        "es": "Primero añade tu clave Steam y tu SteamID en la pestaña Steam apps — sin ellos Steam no mostrará ninguna biblioteca ajena.",
        "pt": "Primeiro adicione sua chave Steam e seu SteamID na aba Steam apps — sem eles o Steam não mostrará a biblioteca de ninguém.",
        "de": "Füge zuerst deinen Steam-Schlüssel und deine SteamID im Reiter Steam apps hinzu — ohne sie zeigt Steam keine fremde Bibliothek.",
        "pl": "Najpierw dodaj klucz Steam i swój SteamID w zakładce Steam apps — bez nich Steam nie pokaże cudzej biblioteki.",
        "fr": "Ajoute d'abord ta clé Steam et ton SteamID dans l'onglet Steam apps — sans eux Steam ne montrera aucune bibliothèque étrangère.",
        "tr": "Önce Steam apps sekmesinde Steam anahtarını ve SteamID'ni ekle — olmadan Steam kimsenin kütüphanesini göstermez.",
        "it": "Prima aggiungi la chiave Steam e il tuo SteamID nella scheda Steam apps — senza di essi Steam non mostrerà nessuna libreria altrui.",
    },
    "match_loading": {
        "ru": "Качаю библиотеку друга…", "uk": "Качаю бібліотеку друга…",
        "en": "Loading your friend's library…",
        "es": "Cargando la biblioteca del amigo…",
        "pt": "Carregando a biblioteca do amigo…",
        "de": "Lade die Bibliothek des Freundes…",
        "pl": "Pobieram bibliotekę znajomego…",
        "fr": "Chargement de la bibliothèque de l'ami…",
        "tr": "Arkadaşın kütüphanesi yükleniyor…",
        "it": "Carico la libreria dell'amico…",
    },
    "match_private": {
        "ru": "У друга закрыты «Детали игры» (Steam → Настройки → Конфиденциальность). Пусть откроет — и совпадения появятся.",
        "uk": "У друга закриті «Деталі гри» (Steam → Налаштування → Конфіденційність). Нехай відкриє — і збіги з'являться.",
        "en": "Your friend's Game details are private (Steam → Settings → Privacy). Once they open it, the matches will appear.",
        "es": "Los Detalles del juego de tu amigo son privados (Steam → Ajustes → Privacidad). Que los abra y aparecerán las coincidencias.",
        "pt": "Os Detalhes do jogo do seu amigo estão privados (Steam → Configurações → Privacidade). Quando abrir, as coincidências aparecerão.",
        "de": "Die Spieldetails deines Freundes sind privat (Steam → Einstellungen → Privatsphäre). Öffnet er sie, erscheinen die Treffer.",
        "pl": "Szczegóły gry znajomego są prywatne (Steam → Ustawienia → Prywatność). Niech je otworzy — wtedy pojawią się zbieżności.",
        "fr": "Les Détails de jeu de ton ami sont privés (Steam → Paramètres → Confidentialité). Qu'il les ouvre et les correspondances apparaîtront.",
        "tr": "Arkadaşının Oyun ayrıntıları gizli (Steam → Ayarlar → Gizlilik). Açtığında ortak oyunlar belirecek.",
        "it": "I Dettagli di gioco del tuo amico sono privati (Steam → Impostazioni → Privacy). Li aprirà e le corrispondenze appariranno.",
    },
    "match_error": {
        "ru": "Не получилось связаться со Steam. Проверь интернет и попробуй ещё раз.",
        "uk": "Не вдалося зв'язатися зі Steam. Перевір інтернет і спробуй ще раз.",
        "en": "Couldn't reach Steam. Check the connection and try again.",
        "es": "No se pudo contactar con Steam. Revisa la conexión y reintenta.",
        "pt": "Não foi possível contatar o Steam. Verifique a conexão e tente de novo.",
        "de": "Steam nicht erreichbar. Prüfe die Verbindung und versuch es erneut.",
        "pl": "Nie udało się połączyć ze Steam. Sprawdź internet i spróbuj ponownie.",
        "fr": "Impossible de joindre Steam. Vérifie la connexion et réessaie.",
        "tr": "Steam'a erişilemedi. Bağlantıyı kontrol et ve tekrar dene.",
        "it": "Impossibile contattare Steam. Controlla la connessione e riprova.",
    },
    "match_common": {
        "ru": "Общие игры", "uk": "Спільні ігри", "en": "Shared games",
        "es": "Juegos comunes", "pt": "Jogos em comum",
        "de": "Gemeinsame Spiele", "pl": "Wspólne gry", "fr": "Jeux communs",
        "tr": "Ortak oyunlar", "it": "Giochi in comune",
    },
    "match_peek": {
        "ru": "Подсмотреть у друга", "uk": "Підсмотреть у друга",
        "en": "Peek at your friend's shelf",
        "es": "Espiar la estantería del amigo",
        "pt": "Espiar a estante do amigo",
        "de": "Im Regal des Freundes stöbern",
        "pl": "Zajrzeć do półki znajomego",
        "fr": "Jeter un œil à l'étagère de l'ami",
        "tr": "Arkadaşın rafına göz at",
        "it": "Sbircia lo scaffale dell'amico",
    },
    "match_hours": {
        "ru": "ч", "uk": "г", "en": "h", "es": "h", "pt": "h", "de": "Std",
        "pl": "godz.", "fr": "h", "tr": "sa", "it": "h",
    },
    "ach_names": {
        "first_start": {
            "ru": "Первый контакт", "uk": "Перший контакт",
            "en": "First Contact", "es": "Primer contacto",
            "pt": "Primeiro contato", "de": "Erster Kontakt",
            "pl": "Pierwszy kontakt", "fr": "Premier contact",
            "tr": "İlk temas", "it": "Primo contatto",
        },
        "first_start_d": {
            "ru": "Запусти ContRolleR в первый раз", "uk": "Запусти ContRolleR уперше",
            "en": "Launch ContRolleR for the first time",
            "es": "Abre ContRolleR por primera vez",
            "pt": "Abra o ContRolleR pela primeira vez",
            "de": "Starte ContRolleR zum ersten Mal",
            "pl": "Uruchom ContRolleR po raz pierwszy",
            "fr": "Lance ContRolleR pour la première fois",
            "tr": "ContRolleR'ı ilk kez başlat",
            "it": "Avvia ContRolleR per la prima volta",
        },
        "time10": {
            "ru": "Разогрев", "uk": "Розігрів", "en": "Warm-up",
            "es": "Calentamiento", "pt": "Aquecimento", "de": "Aufwärmen",
            "pl": "Rozgrzewka", "fr": "Échauffement", "tr": "Isınma",
            "it": "Riscaldamento",
        },
        "time10_d": {
            "ru": "Проведи в приложении 10 часов", "uk": "Проведи в застосунку 10 годин",
            "en": "Spend 10 hours in the app",
            "es": "Pasa 10 horas en la app",
            "pt": "Passe 10 horas no app",
            "de": "Verbringe 10 Stunden in der App",
            "pl": "Spędź w aplikacji 10 godzin",
            "fr": "Passe 10 heures dans l'app",
            "tr": "Uygulamada 10 saat geçir",
            "it": "Trascorri 10 ore nell'app",
        },
        "time50": {
            "ru": "Ветеран ContRolleR", "uk": "Ветеран ContRolleR",
            "en": "ContRolleR Veteran", "es": "Veterano de ContRolleR",
            "pt": "Veterano do ContRolleR", "de": "ContRolleR-Veteran",
            "pl": "Weteran ContRolleR", "fr": "Vétéran de ContRolleR",
            "tr": "ContRolleR gazisi", "it": "Veterano di ContRolleR",
        },
        "time50_d": {
            "ru": "Проведи в приложении 50 часов", "uk": "Проведи в застосунку 50 годин",
            "en": "Spend 50 hours in the app",
            "es": "Pasa 50 horas en la app",
            "pt": "Passe 50 horas no app",
            "de": "Verbringe 50 Stunden in der App",
            "pl": "Spędź w aplikacji 50 godzin",
            "fr": "Passe 50 heures dans l'app",
            "tr": "Uygulamada 50 saat geçir",
            "it": "Trascorri 50 ore nell'app",
        },
        "lib10": {
            "ru": "Коллекционер", "uk": "Колекціонер", "en": "Collector",
            "es": "Coleccionista", "pt": "Colecionador", "de": "Sammler",
            "pl": "Kolekcjoner", "fr": "Collectionneur", "tr": "Koleksiyoncu",
            "it": "Collezionista",
        },
        "lib10_d": {
            "ru": "Собери библиотеку из 10 игр", "uk": "Збери бібліотеку з 10 ігор",
            "en": "Build a library of 10 games",
            "es": "Forma una biblioteca de 10 juegos",
            "pt": "Monte uma biblioteca de 10 jogos",
            "de": "Baue eine Bibliothek mit 10 Spielen",
            "pl": "Zbuduj bibliotekę z 10 gier",
            "fr": "Construis une bibliothèque de 10 jeux",
            "tr": "10 oyunluk kütüphane kur",
            "it": "Costruisci una libreria di 10 giochi",
        },
        "lib100": {
            "ru": "Библиотекарь", "uk": "Бібліотекар", "en": "Librarian",
            "es": "Bibliotecario", "pt": "Bibliotecário", "de": "Bibliothekar",
            "pl": "Bibliotekarz", "fr": "Bibliothécaire", "tr": "Kütüphaneci",
            "it": "Bibliotecario",
        },
        "lib100_d": {
            "ru": "Собери библиотеку из 100 игр", "uk": "Збери бібліотеку зі 100 ігор",
            "en": "Build a library of 100 games",
            "es": "Forma una biblioteca de 100 juegos",
            "pt": "Monte uma biblioteca de 100 jogos",
            "de": "Baue eine Bibliothek mit 100 Spielen",
            "pl": "Zbuduj bibliotekę ze 100 gier",
            "fr": "Construis une bibliothèque de 100 jeux",
            "tr": "100 oyunluk kütüphane kur",
            "it": "Costruisci una libreria di 100 giochi",
        },
        "friends1": {
            "ru": "Душа компании", "uk": "Душа компанії",
            "en": "Soul of the Party", "es": "Alma de la fiesta",
            "pt": "Alma da festa", "de": "Seele der Feier",
            "pl": "Dusza towarzystwa", "fr": "Âme de la fête",
            "tr": "Kalabalığın ruhu", "it": "L'anima della festa",
        },
        "friends1_d": {
            "ru": "Добавь первого друга", "uk": "Додай першого друга",
            "en": "Add your first friend",
            "es": "Añade tu primer amigo",
            "pt": "Adicione o primeiro amigo",
            "de": "Füge deinen ersten Freund hinzu",
            "pl": "Dodaj pierwszego znajomego",
            "fr": "Ajoute ton premier ami",
            "tr": "İlk arkadaşını ekle",
            "it": "Aggiungi il primo amico",
        },
        "friends5": {
            "ru": "Мостостроитель", "uk": "Мостобудівник",
            "en": "Bridge Builder", "es": "Constructor de puentes",
            "pt": "Construtor de pontes", "de": "Brückenbauer",
            "pl": "Budowniczy mostów", "fr": "Bâtisseur de ponts",
            "tr": "Köprü inşaatçısı", "it": "Costruttore di ponti",
        },
        "friends5_d": {
            "ru": "Собери пятёрку друзей", "uk": "Збери п'ятірку друзів",
            "en": "Gather five friends",
            "es": "Reúne a cinco amigos",
            "pt": "Reúna cinco amigos",
            "de": "Versammle fünf Freunde",
            "pl": "Zgromadź piątkę znajomych",
            "fr": "Réunis cinq amis",
            "tr": "Beş arkadaş topla",
            "it": "Riunisci cinque amici",
        },
        "pad": {
            "ru": "Мастер контроля", "uk": "Майстер контролю",
            "en": "Master of Control", "es": "Maestro del control",
            "pt": "Mestre do controle", "de": "Meister der Kontrolle",
            "pl": "Mistrz kontroli", "fr": "Maître du contrôle",
            "tr": "Kontrol ustası", "it": "Maestro del controllo",
        },
        "pad_d": {
            "ru": "Подключи геймпад и загляни в тестер", "uk": "Підключи геймпад і заглянь у тестер",
            "en": "Connect a gamepad and open the tester",
            "es": "Conecta un mando y abre el probador",
            "pt": "Conecte um controle e abra o testador",
            "de": "Schließe ein Gamepad an und öffne den Tester",
            "pl": "Podłącz pada i zajrzyj do testera",
            "fr": "Branche une manette et ouvre le testeur",
            "tr": "Bir oyun kolu bağla ve testere bak",
            "it": "Collega un gamepad e apri il tester",
        },
        "streak7": {
            "ru": "Постоялец", "uk": "Постоялець", "en": "Regular",
            "es": "Habitual", "pt": "Frequentador", "de": "Stammgast",
            "pl": "Bywalec", "fr": "Habitué", "tr": "Demirbaş",
            "it": "Cliente fisso",
        },
        "streak7_d": {
            "ru": "Заходи 7 дней подряд", "uk": "Заходи 7 днів поспіль",
            "en": "Visit 7 days in a row",
            "es": "Entra 7 días seguidos",
            "pt": "Entre 7 dias seguidos",
            "de": "Komm 7 Tage in Folge",
            "pl": "Wchodź 7 dni z rzędu",
            "fr": "Viens 7 jours de suite",
            "tr": "7 gün üst üste gir",
            "it": "Entra 7 giorni di fila",
        },
        "festive": {
            "ru": "Снежный король", "uk": "Сніжний король",
            "en": "Snow Monarch", "es": "Monarca de la nieve",
            "pt": "Monarca da neve", "de": "Schneekönig",
            "pl": "Śnieżny król", "fr": "Monarque des neiges",
            "tr": "Kar hükümdarı", "it": "Monarca della neve",
        },
        "festive_d": {
            "ru": "Застать ContRolleR в новогоднем оформлении",
            "uk": "Застати ContRolleR у новорічному оформленні",
            "en": "Catch ContRolleR in its New Year's outfit",
            "es": "Pilla ContRolleR con su atuendo navideño",
            "pt": "Pegue o ContRolleR com seu traje de Ano Novo",
            "de": "Erwische ContRolleR im Neujahrsoutfit",
            "pl": "Zastań ContRolleR w noworocznym wystroju",
            "fr": "Surprends ContRolleR en costume du Nouvel An",
            "tr": "ContRolleR'ı yeni yıl kıyafetiyle yakala",
            "it": "Becca ContRolleR in abito di Capodanno",
        },
        "match": {
            "ru": "Знаток друзей", "uk": "Знавець друзів",
            "en": "Friend Connoisseur", "es": "Experto en amigos",
            "pt": "Entendedor de amigos", "de": "Freundeskenner",
            "pl": "Znawca znajomych", "fr": "Connaisseur d'amis",
            "tr": "Arkadaş ustası", "it": "Intendente di amici",
        },
        "match_d": {
            "ru": "Сравни библиотеки хотя бы с одним другом",
            "uk": "Порівняй бібліотеки хоча б з одним другом",
            "en": "Compare libraries with at least one friend",
            "es": "Compara bibliotecas con al menos un amigo",
            "pt": "Compare bibliotecas com ao menos um amigo",
            "de": "Vergleiche Bibliotheken mit mindestens einem Freund",
            "pl": "Porównaj biblioteki z choćby jednym znajomym",
            "fr": "Compare tes bibliothèques avec au moins un ami",
            "tr": "En az bir arkadaşımla kütüphaneyi karşılaştır",
            "it": "Confronta le librerie con almeno un amico",
        },
        "multilingual": {
            "ru": "Полиглот", "uk": "Поліглот", "en": "Polyglot",
            "es": "Políglota", "pt": "Poliglota", "de": "Polyglott",
            "pl": "Poliglota", "fr": "Polyglotte", "tr": "Çok dilli",
            "it": "Poliglotta",
        },
        "multilingual_d": {
            "ru": "Переключи язык интерфейса", "uk": "Переключи мову інтерфейсу",
            "en": "Switch the interface language",
            "es": "Cambia el idioma de la interfaz",
            "pt": "Mude o idioma da interface",
            "de": "Wechsle die Sprache der Oberfläche",
            "pl": "Zmień język interfejsu",
            "fr": "Change la langue de l'interface",
            "tr": "Arayüz dilini değiştir",
            "it": "Cambia la lingua dell'interfaccia",
        },
        "cloud": {
            "ru": "Облачный странник", "uk": "Хмарний мандрівник",
            "en": "Cloud Wanderer", "es": "Viajero de la nube",
            "pt": "Viajante da nuvem", "de": "Wolkenwanderer",
            "pl": "Obłoczny wędrowiec", "fr": "Vagabond des nuages",
            "tr": "Bulut gezgini", "it": "Viandante delle nuvole",
        },
        "cloud_d": {
            "ru": "Сохрани прогресс в облако", "uk": "Збережи прогрес у хмару",
            "en": "Save your progress to the cloud",
            "es": "Guarda tu progreso en la nube",
            "pt": "Salve o progresso na nuvem",
            "de": "Sichere deinen Fortschritt in der Cloud",
            "pl": "Zapisz progres w chmurze",
            "fr": "Sauvegarde ta progression dans le cloud",
            "tr": "İlerlemeni buluta kaydet",
            "it": "Salva i progressi sul cloud",
        },
    },
}


def load_lang():
    m = _M()
    try:
        if m is not None:
            return m.load_settings().get("lang") or "ru"
    except Exception:
        pass
    return "ru"


def T(key):
    row = TR.get(key) or {}
    lang = load_lang()
    return row.get(lang) or row.get("ru") or key


def ach_T(key):
    row = TR.get("ach_names") or {}
    r = row.get(key) or {}
    lang = load_lang()
    return r.get(lang) or r.get("ru") or key


# ---------- цвета ----------

_FALLBACK = {"card": "#1A1A2E", "sidebar": "#14141F", "accent": "#7C4DFF",
             "accent_dim": "#2E1A3F", "text": "#FFFFFF", "text_sec": "#A0A0A0",
             "ok": "#2E5A3F"}


def C(key):
    try:
        return _M().PAL[key]
    except Exception:
        return _FALLBACK.get(key, "#7C4DFF")


# ---------- ачивки ----------

ACH_DEFS = [
    ("first_start", 1, "🚀"),
    ("time10", 36000, "⏱"),
    ("time50", 180000, "🌙"),
    ("lib10", 10, "📦"),
    ("lib100", 100, "🏛"),
    ("friends1", 1, "🤝"),
    ("friends5", 5, "🌉"),
    ("pad", 1, "🎮"),
    ("streak7", 7, "🔥"),
    ("festive", 1, "❄️"),
    ("match", 1, "🔍"),
    ("multilingual", 1, "🌍"),
    ("cloud", 1, "☁️"),
]


def _read_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _write_json(path, data):
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
    except Exception as e:
        print("extras: не удалось сохранить", path, e)


def _time_total():
    """Сумма секунд из time_stats.json — то же, что считает Time App."""
    d = _read_json(os.path.join(_data_dir(), "time_stats.json"), {})
    days = d.get("days") or {}
    return sum(days.values())


def _streak():
    """Сколько дней подряд заходил (по датам в time_stats.json)."""
    d = _read_json(os.path.join(_data_dir(), "time_stats.json"), {})
    days = set((d.get("days") or {}).keys())
    if not days:
        return 0
    import datetime
    streak, day = 0, datetime.date.today()
    if time.strftime("%Y-%m-%d", time.localtime()) not in days:
        day -= datetime.timedelta(days=1)
    while time.strftime("%Y-%m-%d", day.timetuple()) in days:
        streak += 1
        day -= datetime.timedelta(days=1)
    return streak


def _lib_count():
    games = None
    m = _M()
    if m is not None and hasattr(m, "load_from_cache"):
        games = m.load_from_cache()
    if games is None:
        d = _read_json(os.path.join(_data_dir(), "steam_cache.json"), {})
        games = d.get("games") or []
    return len(games or [])


def _friends_count():
    d = _read_json(os.path.join(_data_dir(), "friends.json"), {})
    return len(d.get("friends") or [])


def _lang_set():
    m = _M()
    try:
        lang = (m.load_settings().get("lang") if m else None) or ""
    except Exception:
        lang = ""
    return 1 if lang and lang != "ru" else 0


def _cloud_set():
    m = _M()
    try:
        st = (m.load_settings() if m else None) or {}
    except Exception:
        st = {}
    return 1 if st.get("account") else 0


def _festive_now():
    m = _M()
    try:
        return 1 if (m and m.festive_active()) else 0
    except Exception:
        return 0


def measure_state():
    """Текущие значения всех счётчиков: {ключ: (value, goal)}."""
    return {
        "first_start": (1, 1),
        "time10": (_time_total(), 36000),
        "time50": (_time_total(), 180000),
        "lib10": (_lib_count(), 10),
        "lib100": (_lib_count(), 100),
        "friends1": (_friends_count(), 1),
        "friends5": (_friends_count(), 5),
        "pad": (_read_json(PAD_FILE, {}).get("pad_connected", 0), 1),
        "streak7": (_streak(), 7),
        "festive": (_festive_now(), 1),
        "match": (_read_json(PAD_FILE, {}).get("match_done", 0), 1),
        "multilingual": (_lang_set(), 1),
        "cloud": (_cloud_set(), 1),
    }


def recheck_achievements():
    """Открывает всё, что уже заслужено, и возвращает список новых ключей."""
    state = measure_state()
    saved = _read_json(ACH_FILE, {})
    unlocked = saved.get("unlocked") or {}
    fresh = []
    for key, _goal, _ico in ACH_DEFS:
        value, goal = state.get(key, (0, 1))
        if goal and value >= goal and key not in unlocked:
            unlocked[key] = time.strftime("%Y-%m-%d")
            fresh.append(key)
    saved["unlocked"] = unlocked
    _write_json(ACH_FILE, saved)
    return fresh


def achievement_rows():
    state = measure_state()
    saved = _read_json(ACH_FILE, {}).get("unlocked") or {}
    rows = []
    for key, goal, ico in ACH_DEFS:
        value = state.get(key, (0, 1))[0]
        done = key in saved
        rows.append({"key": key, "ico": ico, "done": done,
                     "value": value, "goal": goal,
                     "date": saved.get(key, "")})
    return rows


# ---------- геймпад ----------

PAD_POLL_MS = 90

# имена осей winmm: X Y Z R U V
_WINMM_AXES = ["X", "Y", "Z", "Rx", "Ry", "Rz"]
_BUTTON_TOTAL = 32
_POV_DIRS = {
    -1: "•", 0: "↑", 4500: "↗", 9000: "→", 13500: "↘", 18000: "↓",
    22500: "↙", 27000: "←", 31500: "↖",
}


def _winmm_devices():
    """Список подключённых джойстиков через winmm (DirectInput-совместимые)."""
    out = []
    try:
        winmm = ctypes.windll.winmm
        n = winmm.joyGetNumDevs()
        caps = ctypes.create_string_buffer(656)   # JOYCAPSW ~ 656 байт
        for i in range(min(n, 16)):
            if winmm.joyGetPosEx(i, None) == 167:  # JOYERR_UNPLUGGED без буфера
                continue
            if getattr(winmm, "joyGetDevCapsW", None):
                ok = winmm.joyGetDevCapsW(i, caps, len(caps))
                name = caps.raw[16:16 + 64].decode("utf-16-le", "ignore")
                name = name.split("\x00")[0] or f"Gamepad {i + 1}"
            else:
                name = f"Gamepad {i + 1}"
            out.append({"id": i, "name": name})
    except Exception as e:
        print("extras: winmm недоступен:", e)
    return out


def _winmm_state(idx):
    """Состояние одного устройства: оси 0..1, крестовина, кнопки."""
    class JOYINFOEX(ctypes.Structure):
        _fields_ = [(n, ctypes.wintypes.DWORD) for n in
                    ("dwSize", "dwXpos", "dwYpos", "dwZpos", "dwRpos",
                     "dwUpos", "dwVpos", "dwButtons", "dwButtonNumber",
                     "dwPOV", "dwReserved1", "dwReserved2")]

    ji = JOYINFOEX()
    ji.dwSize = ctypes.sizeof(JOYINFOEX)
    ji.dwFlags = 0x00FF  # JOY_RETURNALL
    res = ctypes.windll.winmm.joyGetPosEx(idx, ctypes.byref(ji))
    if res != 0:
        return None
    axes = [getattr(ji, n) / 65535.0 for n in
            ("dwXpos", "dwYpos", "dwZpos", "dwRpos", "dwUpos", "dwVpos")]
    pov = ji.dwPOV if ji.dwPOV != 65535 else -1
    return {"axes": axes, "pov": pov, "buttons": ji.dwButtons}


def _pygame_devices():
    out = []
    try:
        import pygame
        if not pygame.get_init():
            pygame.init()
        if not pygame.joystick.get_init():
            pygame.joystick.init()
        for i in range(pygame.joystick.get_count()):
            try:
                js = pygame.joystick.Joystick(i)
                out.append({"id": i, "name": js.get_name() or f"Gamepad {i + 1}",
                            "js": js})
            except Exception:
                pass
    except Exception as e:
        print("extras: pygame недоступен:", e)
    return out


def _pygame_state(js):
    try:
        import pygame
        pygame.event.pump()
        axes = []
        for a in range(min(js.get_numaxes(), 8)):
            v = js.get_axis(a)
            axes.append((v + 1.0) / 2.0 if abs(v) <= 1.0 else 0.5)
        buttons = 0
        for b in range(min(js.get_numbuttons(), _BUTTON_TOTAL)):
            if js.get_button(b):
                buttons |= (1 << b)
        hat = (0, 0)
        if js.get_numhats() > 0:
            hat = js.get_hat(0)
        return {"axes": axes, "pov": _hat_to_pov(hat), "buttons": buttons}
    except Exception:
        return None


def _hat_to_pov(hat):
    x, y = hat
    if x == 0 and y == 0:
        return -1
    angle = {(-1, 1): 31500, (0, 1): 0, (1, 1): 4500,
             (-1, 0): 27000, (1, 0): 9000,
             (-1, -1): 22500, (0, -1): 18000, (1, -1): 13500}
    return angle.get((x, y), -1)


def _pov_label(pov):
    if pov is None or pov < 0 or pov >= 65535:
        return T("pad_neutral")
    if pov in _POV_DIRS:
        return _POV_DIRS[pov]
    step = round(pov / 4500) * 4500 % 36000
    return _POV_DIRS.get(step, "•")


def build_pad_view(page):
    backend = "winmm"
    try:
        import pygame  # noqa: F401
        backend = "pygame"
    except ImportError:
        pass

    pad_list = {"items": [], "chosen": None}

    state_label = ft.Text("", size=13, color=C("text_sec"))
    name_label = ft.Text("", size=18, weight=ft.FontWeight.BOLD,
                         color=C("text"))

    axis_bars = {n: ft.ProgressBar(value=0.5, bar_height=8,
                                   color=C("accent"), bgcolor=C("accent_dim"),
                                   expand=True) for n in _WINMM_AXES}
    axis_rows = ft.Column(
        [ft.Row([ft.Container(ft.Text(n, size=12, color=C("text_sec")),
                              width=36), bar])
         for n, bar in axis_bars.items()], spacing=8)

    pov_label = ft.Text("•", size=34, color=C("text"))

    def btn_cell(i):
        return ft.Container(width=30, height=30, border_radius=15,
                            bgcolor=C("accent_dim"),
                            alignment=ft.alignment.center,
                            tooltip=f"{i + 1}")

    btn_cells = [btn_cell(i) for i in range(_BUTTON_TOTAL)]
    btn_grid = ft.Row(btn_cells, wrap=True, spacing=6, run_spacing=6)

    body = ft.Column(
        [
            ft.Row([name_label, ft.Container(expand=True), state_label]),
            ft.Container(height=8),
            ft.Text(T("pad_axes"), size=14, weight=ft.FontWeight.BOLD,
                    color=C("text")),
            axis_rows,
            ft.Container(height=10),
            ft.Row([ft.Text(T("pad_pov"), size=14,
                            weight=ft.FontWeight.BOLD, color=C("text")),
                    pov_label], spacing=16),
            ft.Container(height=10),
            ft.Text(T("pad_buttons"), size=14, weight=ft.FontWeight.BOLD,
                    color=C("text")),
            btn_grid,
        ],
        spacing=6,
    )

    live = {"stop": False, "started": False}

    def refresh_devices():
        if backend == "pygame":
            pad_list["items"] = _pygame_devices()
        else:
            pad_list["items"] = _winmm_devices()
        if pad_list["items"]:
            pad_list["chosen"] = pad_list["items"][0]
            name_label.value = pad_list["items"][0]["name"]
            state_label.value = ""
            if PAD_FILE and not _read_json(PAD_FILE, {}).get("pad_connected"):
                saved = _read_json(PAD_FILE, {})
                saved["pad_connected"] = 1
                _write_json(PAD_FILE, saved)
        else:
            pad_list["chosen"] = None
            name_label.value = ""
            state_label.value = T("pad_none")

    def poll_loop():
        while not live["stop"]:
            try:
                dev = pad_list["chosen"]
                if dev is None:
                    time.sleep(PAD_POLL_MS / 1000.0)
                    continue
                if backend == "pygame":
                    st = _pygame_state(dev.get("js")) if dev.get("js") \
                        else None
                else:
                    st = _winmm_state(dev.get("id"))
                if st is None:
                    time.sleep(PAD_POLL_MS / 1000.0)
                    continue
                for i, n in enumerate(_WINMM_AXES):
                    if i < len(st["axes"]):
                        axis_bars[n].value = st["axes"][i]
                pov_label.value = _pov_label(st["pov"])
                for i, cell in enumerate(btn_cells):
                    on = bool(st["buttons"] & (1 << i))
                    cell.bgcolor = C("accent") if on else C("accent_dim")
                try:
                    page.update()
                except Exception:
                    pass
            except Exception:
                traceback.print_exc()
                break
            time.sleep(PAD_POLL_MS / 1000.0)

    def on_rescan(ev=None):
        refresh_devices()
        try:
            page.update()
        except Exception:
            pass

    rescan_btn = ft.ElevatedButton(T("pad_rescan"), icon=ft.Icons.REFRESH,
                                   on_click=on_rescan,
                                   style=ft.ButtonStyle(
                                       bgcolor=C("accent_dim"),
                                       color=C("text")))

    refresh_devices()
    if not live["started"]:
        live["started"] = True
        try:
            page.run_thread(poll_loop)
        except Exception:
            threading.Thread(target=poll_loop, daemon=True).start()

    return ft.Container(
        content=ft.Column(
            [
                ft.Row([ft.Text(T("tab_pad"), size=24,
                                weight=ft.FontWeight.BOLD, color=C("text")),
                        ft.Container(expand=True),
                        ft.Text(f'{T("pad_backend")}: {backend}', size=12,
                                color=C("text_sec")),
                        rescan_btn]),
                ft.Container(height=10),
                body,
            ],
            spacing=10,
        ),
        padding=20, expand=True,
    )


# ---------- что совпадает ----------

def _my_steam():
    m = _M()
    try:
        st = (m.load_settings() if m else None) or {}
    except Exception:
        st = {}
    st = st.get("steam") or {}
    return st.get("key") or "", st.get("steamid") or ""


def _friend_entries():
    """[(id, подпись)] из friends.json — с именами из main, если живы."""
    d = _read_json(os.path.join(_data_dir(), "friends.json"), {})
    ids = d.get("friends") or []
    out = []
    m = _M()
    for fid in ids:
        label = fid
        if m is not None and hasattr(m, "friend_title"):
            try:
                label = m.friend_title(fid)
            except Exception:
                pass
        out.append((fid, label))
    return out


def _fetch_owned(api_key, steamid):
    url = ("https://api.steampowered.com/IPlayerService/GetOwnedGames/v1/"
           f"?key={api_key}&steamid={steamid}"
           "&include_appinfo=true&include_played_free_games=true&format=json")
    req = urllib.request.Request(
        url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=12) as resp:
        data = json.loads(resp.read())
    resp_obj = data.get("response") or {}
    if "games" not in resp_obj:
        return None  # профиль закрыт
    return {g.get("appid"): (g.get("name") or f'appid {g.get("appid")}',
                             (g.get("playtime_forever") or 0) / 60.0)
            for g in resp_obj["games"]}




def build_match_view(page):
    friends = _friend_entries()
    status = ft.Text("", size=13, color=C("text_sec"))
    result = ft.Column([], spacing=6)

    options = [ft.dropdown.Option(fid, text=f"{label} · {fid[:8]}…")
               for fid, label in friends] or \
              [ft.dropdown.Option("—", text=T("match_select"))]
    dd = ft.Dropdown(options=options, value=options[0].key if options else None,
                     text_size=14, color=C("text"), border_color=C("accent_dim"),
                     fill_color=C("card"), expand=True)

    btn = ft.ElevatedButton(T("match_check"), icon=ft.Icons.COMPARE_ARROWS,
                            on_click=lambda e: on_check(),
                            style=ft.ButtonStyle(bgcolor=C("accent_dim"),
                                                 color=C("text")))

    body = ft.Container(
        content=ft.Column(
            [
                ft.Text(T("tab_match"), size=24, weight=ft.FontWeight.BOLD,
                        color=C("text")),
                ft.Container(height=6),
                ft.Text(T("match_intro"), size=13, color=C("text_sec")),
                ft.Container(height=10),
                ft.Row([ft.Text(T("match_select"), size=14, color=C("text")),
                        dd]),
                ft.Container(height=8),
                btn,
                ft.Container(height=4),
                status,
                result,
            ],
            spacing=8,
        ),
        padding=20, expand=True,
    )

    def on_check(ev=None):
        api_key, my_sid = _my_steam()
        fid = dd.value
        if not api_key or not (my_sid or "").strip().isdigit() \
                or not fid or fid == "—":
            status.value = T("match_need_key")
            status.color = C("accent")
            try:
                page.update()
            except Exception:
                pass
            return
        status.value = T("match_loading")
        result.controls = []
        try:
            page.update()
        except Exception:
            pass

        def worker():
            try:
                theirs = _fetch_owned(api_key, fid)
                mine = None
                m = _M()
                if m is not None and hasattr(m, "load_from_cache"):
                    mine = m.load_from_cache()
                if mine is None:
                    d = _read_json(os.path.join(_data_dir(),
                                                "steam_cache.json"), {})
                    mine = d.get("games") or []
                mine_map = {g.get("appid"): (g.get("name") or f'appid {g.get("appid")}',
                                             (g.get("playtime_forever") or 0) / 60.0)
                            for g in mine or []}
                if theirs is None:
                    status.value = T("match_private")
                elif not mine_map:
                    status.value = T("match_need_key")
                else:
                    common = sorted(
                        ((app, mine_map[app][0], mine_map[app][1],
                          theirs[app][1]) for app in mine_map if app in theirs),
                        key=lambda r: -(r[2] + r[3]))
                    only_friend = sorted(
                        ((app, n, t) for app, (n, t) in theirs.items()
                         if app not in mine_map),
                        key=lambda r: -r[2])[:15]
                    hour_word = T("match_hours")
                    result.controls = [
                        ft.Text(f'{T("match_common")}: {len(common)}',
                                size=16, weight=ft.FontWeight.BOLD,
                                color=C("text")),
                    ]
                    for app, name, t_mine, t_theirs in common[:25]:
                        result.controls.append(ft.Text(
                            f"• {name}  —  {t_mine:.0f} {hour_word} / "
                            f"{t_theirs:.0f} {hour_word}",
                            size=13, color=C("text"), selectable=True))
                    if only_friend:
                        result.controls.append(ft.Container(height=8))
                        result.controls.append(ft.Text(
                            f'{T("match_peek")}:', size=16,
                            weight=ft.FontWeight.BOLD, color=C("text")))
                        for app, name, t in only_friend:
                            result.controls.append(ft.Text(
                                f"• {name}  —  {t:.0f} {hour_word}",
                                size=13, color=C("text_sec"), selectable=True))
                    status.value = ""
                    saved = _read_json(PAD_FILE, {})
                    if not saved.get("match_done"):
                        saved["match_done"] = 1
                        _write_json(PAD_FILE, saved)
            except Exception:
                traceback.print_exc()
                status.value = T("match_error")
            try:
                page.update()
            except Exception:
                pass

        try:
            page.run_thread(worker)
        except Exception:
            threading.Thread(target=worker, daemon=True).start()

    return body


# ---------- вкладка целиком ----------

def extras_view(page, back_to_steam=None):
    """Вкладка «Бонус». Возвращает control для content_area в main.py."""
    recheck_achievements()
    rows = achievement_rows()
    done = sum(1 for r in rows if r["done"])

    ach_column = ft.Column([], spacing=10, scroll=ft.ScrollMode.AUTO,
                           expand=True)

    def build_ach():
        ach_column.controls = []
        for r in rows:
            if r["done"]:
                tail = ft.Row([ft.Icon(ft.Icons.VERIFIED, color=C("accent"),
                                       size=20),
                               ft.Text(f'{r["date"]} · {T("ach_done_on")}',
                                       size=12, color=C("text_sec"))],
                              spacing=8)
            else:
                tail = ft.Row(
                    [ft.ProgressBar(
                        value=min(1.0, r["value"] / r["goal"]) if r["goal"]
                        else 1.0,
                        bar_height=6, color=C("accent"),
                        bgcolor=C("accent_dim"), expand=True),
                     ft.Text(T("ach_locked"), size=12, color=C("text_sec"))],
                    spacing=10)
            ach_column.controls.append(
                ft.Container(
                    content=ft.Row(
                        [
                            ft.Container(
                                content=ft.Text(r["ico"], size=22),
                                width=46, height=46, border_radius=23,
                                bgcolor=C("accent_dim") if not r["done"]
                                else C("accent"),
                                alignment=ft.alignment.center,
                            ),
                            ft.Column(
                                [
                                    ft.Text(ach_T(r["key"]), size=15,
                                            weight=ft.FontWeight.BOLD,
                                            color=C("text")),
                                    ft.Text(ach_T(r["key"] + "_d"), size=12,
                                            color=C("text_sec")),
                                    ft.Container(height=2),
                                    tail,
                                ],
                                spacing=2, expand=True,
                            ),
                        ],
                        spacing=12,
                    ),
                    bgcolor=C("card"), border_radius=14, padding=14,
                ))
        ach_column.controls.insert(0, ft.Text(
            f'{T("ach_opened")}: {done} / {len(rows)}', size=15,
            weight=ft.FontWeight.BOLD, color=C("text")))

    build_ach()

    pad_box = build_pad_view(page)
    match_box = build_match_view(page)

    tabs = {"ach": None, "pad": None, "match": None}
    holder = ft.Container(content=ach_column, expand=True)

    def pick(key):
        holder.content = (ach_column if key == "ach"
                          else pad_box if key == "pad" else match_box)
        for k in tabs:
            tabs[k].bgcolor = C("accent") if k == key else C("accent_dim")
            tabs[k].opacity = 1.0 if k == key else 0.85
        try:
            page.update()
        except Exception:
            pass

    tabs["ach"] = ft.ElevatedButton(T("tab_ach"), on_click=lambda e: pick("ach"),
                                    style=ft.ButtonStyle(bgcolor=C("accent"),
                                                         color=C("text")))
    tabs["pad"] = ft.ElevatedButton(T("tab_pad"), on_click=lambda e: pick("pad"),
                                    style=ft.ButtonStyle(bgcolor=C("accent_dim"),
                                                         color=C("text")))
    tabs["match"] = ft.ElevatedButton(T("tab_match"),
                                      on_click=lambda e: pick("match"),
                                      style=ft.ButtonStyle(bgcolor=C("accent_dim"),
                                                           color=C("text")))

    return ft.Container(
        content=ft.Column(
            [
                ft.Row(tabs.values(), spacing=8),
                ft.Container(height=8),
                holder,
            ],
            spacing=10,
        ),
        padding=20, expand=True,
    )
