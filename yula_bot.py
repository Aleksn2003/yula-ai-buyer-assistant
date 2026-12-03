import os
import json
import time
import io
import re
import threading
import requests
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit
import telebot
from telebot import types
from PIL import Image
from google import genai
from dotenv import load_dotenv

load_dotenv()
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from webdriver_manager.chrome import ChromeDriverManager

SLASH = chr(47)
PROTO = "https:" + SLASH + SLASH

# --- Local configuration (set in environment variables) ---
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN", "").strip()
CHAT_ID_VALUE = os.getenv("TELEGRAM_CHAT_ID", "").strip()
GEMINI_API_KEYS = [key.strip() for key in os.getenv("GEMINI_API_KEYS", "").split(",") if key.strip()]
MODEL_NAME = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()

if not TELEGRAM_TOKEN:
    raise RuntimeError("Set TELEGRAM_TOKEN in your environment or .env file")
if not CHAT_ID_VALUE.isdigit():
    raise RuntimeError("Set TELEGRAM_CHAT_ID to your numeric Telegram user/chat ID")
if not GEMINI_API_KEYS:
    raise RuntimeError("Set at least one Gemini API key in GEMINI_API_KEYS")
CHAT_ID = int(CHAT_ID_VALUE)
CACHE_FILE = "yula_ai_cache.json"
SEARCH_STATE_FILE = "yula_search_state.json"
SEARCH_LINK_LIMIT = 200

bot = telebot.TeleBot(TELEGRAM_TOKEN, threaded=True)

state = {
    "is_scanning": False,
    "stop_flag": False,
    "current_key_idx": 0,
    "pending_search": None,
    "awaiting_budget": None,
    "awaiting_budget_increase": {},
    "selected_category": None,
    "chat_history": {},
    "last_tier_list": {},
    "last_search": {},
    "last_scan_report": {},
}


def load_saved_search_context():
    if not os.path.exists(SEARCH_STATE_FILE):
        return
    try:
        with open(SEARCH_STATE_FILE, "r", encoding="utf-8") as f:
            saved = json.load(f)
        state["last_search"] = {int(key): value for key, value in saved.get("last_search", {}).items()}
        state["last_tier_list"] = {int(key): value for key, value in saved.get("last_tier_list", {}).items()}
        state["last_scan_report"] = {int(key): value for key, value in saved.get("last_scan_report", {}).items()}
    except Exception as e:
        print("Не удалось восстановить прошлый поиск:", e)


def save_search_context():
    temp_path = SEARCH_STATE_FILE + ".tmp"
    try:
        with open(temp_path, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "last_search": {str(key): value for key, value in state["last_search"].items()},
                    "last_tier_list": {str(key): value for key, value in state["last_tier_list"].items()},
                    "last_scan_report": {str(key): value for key, value in state["last_scan_report"].items()},
                },
                f,
                ensure_ascii=False,
            )
        os.replace(temp_path, SEARCH_STATE_FILE)
    except Exception as e:
        print("Ошибка сохранения последнего тир-листа:", e)


load_saved_search_context()

# Полная структура "Компьютерная техника" с Юлы и фильтры "Тип"
COMP_CATEGORIES = {
    "Ноутбуки": {
        "slug": "kompyutery/noutbuki",
        "types": ["Ноутбуки", "Нетбуки", "Трансформеры"]
    },
    "Компьютеры": {
        "slug": "kompyutery/nastolnye-monobloki",
        "types": ["Настольные, системные блоки", "Моноблоки", "Мини ПК, неттопы"]
    },
    "Мониторы": {
        "slug": "kompyutery/monitory",
        "types": ["Для дома и офиса", "Игровой", "Профессиональный"]
    },
    "Клавиатуры и мыши": {
        "slug": "kompyutery/klaviatury-i-myshi",
        "types": ["Клавиатуры", "Мыши"]
    },
    "Оргтехника и расходники": {
        "slug": "kompyutery/printery-i-skanery",
        "types": [
            "Принтеры", "3D принтеры", "Сканеры", "Плоттеры", "Копиры",
            "МФУ", "Шредеры, уничтожители бумаг", "Факсы", "Ламинаторы"
        ]
    },
    "Сетевое оборудование": {
        "slug": "kompyutery/setevoe-oborudovanie",
        "types": [
            "ADSL модемы", "USB, 3G модемы", "Роутеры, маршрутизаторы",
            "Точки доступа", "Усилители сигнала, антенны", "Коммутаторы",
            "Серверы", "Принт-серверы", "Сетевые карты"
        ]
    },
    "Мультимедиа": {
        "slug": "kompyutery/multimedia",
        "types": [
            "Веб-камеры", "Графические планшеты", "Очки виртуальной реальности",
            "Компьютерные колонки", "Компьютерные гарнитуры", "Компьютерные микрофоны"
        ]
    },
    "Накопители данных и картридеры": {
        "slug": "kompyutery/nakopiteli-dannyh-i-kartridery",
        "types": [
            "Карты памяти", "USB флэш-карты", "Внешние жесткие диски",
            "Картридеры", "Диски, дискеты"
        ]
    },
    "Программное обеспечение": {
        "slug": "kompyutery/programmnoe-obespechenie",
        "types": [
            "Антивирусы", "Восстановление данных", "Графика, дизайн",
            "Обработка аудио, видео", "Обучение, образование",
            "Операционные системы", "Офисные программы",
            "Управление предприятием", "Утилиты, драйверы"
        ]
    },
    "Рули, джойстики, геймпады": {
        "slug": "kompyutery/ruli-dzhoystiki-geympady",
        "types": ["Геймпады", "Рули", "Джойстики, штурвалы"]
    },
    "Комплектующие и запчасти": {
        "slug": "kompyutery/komplektuyushchie",
        "types": [
            "CD, DVD, Blu-ray приводы", "Аккумуляторы", "Блоки питания",
            "Видеокарты", "Жесткие диски", "Звуковые карты",
            "Клавиатуры для ноутбуков", "Контроллеры", "Корпуса",
            "Материнские платы", "Оперативная память", "Процессоры",
            "Системы охлаждения", "Экраны, матрицы"
        ]
    },
    "Аксессуары": {
        "slug": "kompyutery/aksessuary",
        "types": [
            "USB-концентраторы, хабы", "USB-гаджеты",
            "Кабели, разъемы, переходники", "Коврики для мышей",
            "Подставки, кронштейны", "Сумки, чехлы для ноутбуков"
        ]
    }
}

STOP_WORDS = [
    "рекомендуем", "похожие объявления", "возможно, вам понравится",
    "другие объявления в якутске", "уточните параметры поиска",
    "мы не нашли ничего", "посмотрите похожие"
]


def load_cache():
    if os.path.exists(CACHE_FILE):
        try:
            with open(CACHE_FILE, "r", encoding="utf-8") as f:
                cache_data = json.load(f)
            # Переносим старые успешные результаты в ключ без бюджета.
            # Пропуски не переносим: они могли быть отброшены только из-за
            # старого лимита цены и должны перепроверяться при его повышении.
            for old_key, value in list(cache_data.items()):
                parts = old_key.rsplit("|", 3)
                if len(parts) == 4 and parts[2].isdigit() and not str(value).startswith("SKIP:"):
                    link, query, _old_budget, type_key = parts
                    cache_data.setdefault(f"{link}|{query}|{type_key}|OK", value)
            return cache_data
        except Exception:
            return {}
    return {}


def get_ad_cache_keys(link, query_text, max_price, type_filter):
    type_key = (type_filter or "all").lower()
    # Bump when analysis prompts/rubric change so old AI cards are rechecked.
    base_key = f"photo-rubric-v2|{link}|{query_text.lower()}|{type_key}"
    return (
        f"{base_key}|OK",
        f"{base_key}|SKIP|{max_price}",
        f"photo-rubric-v2|legacy|{link}|{query_text.lower()}|{max_price}|{type_key}",
    )


def is_ad_cached(cache, link, query_text, max_price, type_filter):
    ok_key, skip_key, legacy_key = get_ad_cache_keys(link, query_text, max_price, type_filter)
    return ok_key in cache or skip_key in cache or legacy_key in cache


def restore_scan_report_from_cache():
    """Rebuild the latest full result list when upgrading from a version that did not persist it."""
    cache = load_cache()
    changed = False
    for chat_id, search in state["last_search"].items():
        if chat_id in state["last_scan_report"]:
            continue
        query = str(search.get("query", ""))
        max_price = int(search.get("max_price", 0) or 0)
        type_filter = search.get("type_filter")
        good_ads = []
        for link in search.get("successful_links", []):
            ok_key, _, _ = get_ad_cache_keys(link, query, max_price, type_filter)
            value = cache.get(ok_key)
            if isinstance(value, str) and not value.startswith("SKIP:"):
                good_ads.append(value)

        skipped_ads = []
        wanted_type = (type_filter or "all").lower()
        for key, value in cache.items():
            if not isinstance(key, str) or not isinstance(value, str) or not value.startswith("SKIP:"):
                continue
            parts = key.split("|")
            if (
                len(parts) == 6 and parts[0] == "photo-rubric-v2"
                and parts[2].lower() == query.lower()
                and parts[3].lower() == wanted_type
                and parts[4] == "SKIP" and parts[5] == str(max_price)
            ):
                link = parts[1]
                skipped_ads.append({
                    "title": title_from_listing_link(link),
                    "reason": value.split(":", 1)[1].strip(),
                    "link": link,
                })

        if not good_ads and not skipped_ads:
            continue
        saved_tier = state["last_tier_list"].get(chat_id, "")
        tier_list = saved_tier.split("\n\nОбъявления:", 1)[0]
        state["last_scan_report"][chat_id] = {
            "query": query,
            "max_price": max_price,
            "type_filter": type_filter,
            "scanned_count": len(good_ads) + len(skipped_ads),
            "good_ads": good_ads,
            "skipped_ads": skipped_ads,
            "failed_ads": [],
            "tier_list": tier_list,
        }
        changed = True
    if changed:
        save_search_context()


def save_cache(cache_data):
    try:
        with open(CACHE_FILE, "w", encoding="utf-8") as f:
            json.dump(cache_data, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print("Ошибка сохранения кэша:", e)


def safe_send(chat_id, text, reply_markup=None, parse_mode=None):
    for _ in range(3):
        try:
            return bot.send_message(
                chat_id,
                text,
                reply_markup=reply_markup,
                parse_mode=parse_mode,
                disable_web_page_preview=True,
                timeout=30
            )
        except Exception as e:
            print("Повтор отправки в Telegram:", e)
            if "error code: 400" in str(e).lower() or "message is too long" in str(e).lower():
                print("Telegram отклонил сообщение как некорректное; повтор такой же отправки пропущен.")
                return None
            time.sleep(2)
    return None


def call_gemini(contents):
    for _ in range(len(GEMINI_API_KEYS)):
        key = GEMINI_API_KEYS[state["current_key_idx"]]
        client = genai.Client(api_key=key)
        for attempt in range(3):
            try:
                response = client.models.generate_content(
                    model=MODEL_NAME,
                    contents=contents,
                )
                return response.text.strip()
            except Exception as e:
                err_str = str(e)
                if "503" in err_str or "UNAVAILABLE" in err_str:
                    print(f"Сервер Google перегружен (503), попытка {attempt + 1}/3...")
                    time.sleep(5)
                    continue
                if "429" in err_str or "RESOURCE_EXHAUSTED" in err_str:
                    print("Лимит текущего ключа исчерпан, переключаю ключ...")
                    break
                print("Ошибка Gemini:", e)
                return None
        state["current_key_idx"] = (state["current_key_idx"] + 1) % len(GEMINI_API_KEYS)
    return None


def get_main_keyboard():
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True)
    markup.row("💻 Компьютерная техника", "📱 Смартфоны до 1500 ₽")
    markup.row("🛑 Остановить поиск", "🧹 Очистить кэш ИИ")
    markup.row("ℹ️ Инструкция")
    return markup


def get_comp_categories_keyboard():
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True)
    names = list(COMP_CATEGORIES.keys())
    for i in range(0, len(names), 2):
        row = names[i:i + 2]
        markup.row(*row)
    markup.row("⬅️ В главное меню")
    return markup


def get_types_keyboard(cat_name):
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True)
    markup.row("🌐 Все типы сразу")
    types_list = COMP_CATEGORIES[cat_name]["types"]
    for i in range(0, len(types_list), 2):
        row = types_list[i:i + 2]
        markup.row(*row)
    markup.row("⬅️ Назад к категориям")
    return markup


def parse_price_value(raw_str):
    s = raw_str.lower().strip()
    num_match = re.search(r'(\d+(?:[.,]\d+)?)', s)
    if not num_match:
        return None
    val = float(num_match.group(1).replace(",", "."))
    if re.search(r"(?:тыс\.?|т\.?р\.?|(?<=\d)\s*[кk])", s):
        val *= 1000
    return int(val)


def parse_budget_message(raw_str):
    text = raw_str.strip().lower()
    if not re.fullmatch(
        r"(?:до\s*)?\d+(?:[.,]\d+)?\s*(?:тыс\.?|тысяч(?:а|и)?|т\.?р\.?|руб(?:лей|ля)?|р\.?|[кk])?",
        text,
        re.IGNORECASE,
    ):
        return None
    return parse_price_value(text)


def normalize_search_query(raw_query):
    q = raw_query.strip().lower()
    shortcuts = {
        "пк": "компьютер",
        "компы": "компьютер",
        "ноут": "ноутбук",
        "ноуты": "ноутбук",
        "видяха": "видеокарта",
        "видюха": "видеокарта",
        "оперативка": "оперативная память",
        "материнка": "материнская плата",
        "моник": "монитор",
        "клава": "клавиатура",
        "мышка": "мышь",
        "жесткий": "жесткий диск",
        "проц": "процессор",
        "бп": "блок питания",
    }
    if q in shortcuts:
        return shortcuts[q]
    res = call_gemini(
        f"Исправь опечатки и приведи поисковый запрос для доски объявлений Юла к нормальной начальной форме (1-2 слова на русском, без лишних слов и кавычек). "
        f"Если это сокращение (например 'пк' -> 'компьютер', 'ноут' -> 'ноутбук'), расшифруй. Запрос: {raw_query}"
    )
    if res and len(res) < 40:
        return res.replace('"', '').replace("'", "").strip()
    return raw_query.strip()


def build_search_url(query_text, max_price, category_slug=None):
    price_kop = int(max_price) * 100
    if category_slug:
        return (
            PROTO + "youla.ru" + SLASH + "yakutsk" + SLASH +
            category_slug +
            f"?attributes[price][to]={price_kop}&attributes[sort_field]=date_published"
        )
    if query_text.lower().strip() in ["смартфон", "смартфоны", "телефон", "телефоны"]:
        return (
            PROTO + "youla.ru" + SLASH + "yakutsk" + SLASH +
            "smartfony-planshety" + SLASH + "smartfony" +
            f"?attributes[price][to]={price_kop}&attributes[sort_field]=date_published"
        )
    return (
        PROTO + "youla.ru" + SLASH + "yakutsk" +
        f"?q={requests.utils.quote(query_text)}&attributes[price][to]={price_kop}&attributes[sort_field]=date_published"
    )


def add_text_query_to_url(url, query_text):
    """Добавляет поисковую фразу, сохраняя категорию, цену и сортировку."""
    parts = urlsplit(url)
    query = [(key, value) for key, value in parse_qsl(parts.query, keep_blank_values=True) if key != "q"]
    query.append(("q", query_text.strip()))
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))


def get_driver():
    options = webdriver.ChromeOptions()
    options.add_argument("--disable-blink-features=AutomationControlled")
    options.add_experimental_option("excludeSwitches", ["enable-automation"])
    options.add_argument("--start-maximized")
    return webdriver.Chrome(service=Service(ChromeDriverManager().install()), options=options)


def apply_type_filter_on_page(driver, type_name):
    """Выбирает тип только среди настоящих контролов фильтра Юлы."""
    if not type_name or type_name == "🌐 Все типы сразу":
        return True

    print(f"Применяю фильтр Тип: {type_name}...")
    def find_type_controls():
        # Никогда не ищем совпадения в div/span/li всей страницы: это часто
        # текст карточки товара или хлебные крошки, а не параметр фильтра.
        return driver.execute_script("""
            const wanted = (arguments[0] || '').trim().toLocaleLowerCase('ru');
            const norm = s => (s || '').replace(/\\s+/g, ' ').trim().toLocaleLowerCase('ru');
            const visible = el => !!(el && (el.offsetWidth || el.offsetHeight || el.getClientRects().length));
            const escaped = wanted.replace(/[.*+?^${}()|[\\]\\\\]/g, '\\\\$&');
            const labelPattern = new RegExp('^' + escaped + '(?:\\\\s+\\\\d+|\\\\s*\\\\(\\\\d+\\\\))?$', 'i');
            const controls = [...document.querySelectorAll(
                'input[type=checkbox],input[type=radio],[role=checkbox],[role=radio],[role=option],button,[role=button]'
            )];
            const found = [];
            for (const control of controls) {
                const labels = control.labels && control.labels.length ? [...control.labels] : [];
                const enclosingLabel = control.closest('label');
                if (enclosingLabel && !labels.includes(enclosingLabel)) labels.push(enclosingLabel);
                const names = [
                    ...labels.map(label => label.innerText || label.textContent || ''),
                    control.getAttribute('aria-label') || '',
                    control.innerText || control.textContent || ''
                ].map(norm).filter(Boolean);
                if (!names.some(name => labelPattern.test(name))) continue;

                const target = labels.find(visible) || (visible(control) ? control : null);
                if (target && !found.includes(target)) found.push(target);
            }
            return found;
        """, type_name)

    def control_is_selected(control):
        return bool(driver.execute_script("""
            const target = arguments[0];
            const selected = el => !!el && (
                el.checked === true ||
                el.getAttribute('aria-checked') === 'true' ||
                el.getAttribute('aria-selected') === 'true' ||
                el.getAttribute('aria-pressed') === 'true' ||
                el.getAttribute('data-state') === 'checked' ||
                el.getAttribute('data-state') === 'selected' ||
                /(^|\\\\s)(checked|selected|active|is-checked|is-selected)(\\\\s|$)/i.test(String(el.className || ''))
            );
            if (selected(target)) return true;
            if (target.matches('label')) {
                const input = target.querySelector('input[type=checkbox],input[type=radio]');
                if (selected(input)) return true;
            }
            const contained = [...target.querySelectorAll('input[type=checkbox],input[type=radio],[role=checkbox],[role=radio],[role=option]')];
            return contained.some(selected);
        """, control))

    try:
        # На части страниц список скрыт до раскрытия заголовка фильтра.
        headers = driver.find_elements(By.XPATH,
            "//*[self::button or @role='button' or @aria-expanded or self::summary]"
            "[normalize-space(.)='Тип' or normalize-space(.)='Тип товара']")
        for header in headers:
            if header.is_displayed() and header.get_attribute('aria-expanded') != 'true':
                driver.execute_script("arguments[0].click();", header)
                time.sleep(0.6)

        options = find_type_controls()
        print(f"Переключателей фильтра с точной подписью '{type_name}' найдено: {len(options)}")
        if not options:
            # Прокручиваем внутренние списки фильтров один раз и проверяем снова.
            driver.execute_script("""
                const boxes = [...document.querySelectorAll('div,ul')]
                    .filter(e => e.scrollHeight > e.clientHeight + 20 && e.clientHeight > 40);
                boxes.forEach(e => e.scrollTop += Math.max(120, Math.floor(e.clientHeight * 0.6)));
            """)
            time.sleep(0.4)
            options = find_type_controls()
            print(f"После прокрутки найдено переключателей: {len(options)}")

        for option in options:
            if control_is_selected(option):
                print(f"Фильтр '{type_name}' уже выбран и подтверждён.")
                return True

            driver.execute_script("arguments[0].scrollIntoView({block:'center'});", option)
            time.sleep(0.2)
            # Один клик максимум: если контрол не изменил состояние, повторный
            # клик мог бы снять выбор или открыть объявление.
            driver.execute_script("arguments[0].click();", option)
            for _ in range(8):
                time.sleep(0.4)
                refreshed = find_type_controls()
                if any(control_is_selected(candidate) for candidate in refreshed):
                    print(f"Фильтр '{type_name}' выбран и подтверждён.")
                    return True
            print(f"Контрол '{type_name}' найден, но после одного клика не стал выбранным.")
            return False

        print(f"Фильтр типа '{type_name}' на странице отсутствует среди переключателей Юлы.")
        return False
    except Exception as e:
        print(f"Ошибка применения типа '{type_name}': {e}")
        return False


class YoulaApiError(RuntimeError):
    """Ошибка безопасного поиска категорий через JSON API Юлы."""


def parse_youla_page_state(page_html):
    marker = "window.__YOULA_STATE__ = "
    start = page_html.find(marker)
    if start < 0:
        raise YoulaApiError("Юла не передала каталог и настройки API на странице категории.")
    start += len(marker)
    try:
        state_data, _ = json.JSONDecoder().raw_decode(page_html[start:])
    except json.JSONDecodeError as exc:
        raise YoulaApiError(f"Не удалось прочитать JSON-каталог Юлы: {exc}") from exc
    return state_data


def walk_nested(items):
    for item in items or []:
        if not isinstance(item, dict):
            continue
        yield item
        yield from walk_nested(item.get("subcategories"))
        yield from walk_nested(item.get("subfields"))


def find_youla_type_value(legacy_fields, type_name):
    wanted = " ".join((type_name or "").casefold().split())
    for field in walk_nested(legacy_fields):
        if " ".join(str(field.get("title", "")).casefold().split()) != "тип":
            continue
        for value in field.get("values") or []:
            if " ".join(str(value.get("value", "")).casefold().split()) == wanted:
                field_slug = field.get("slug")
                value_id = value.get("id")
                if field_slug and value_id is not None:
                    return field_slug, str(value_id)
    return None


def find_youla_subcategory(legacy_categories, slug):
    for category in walk_nested(legacy_categories):
        if category.get("slug") == slug:
            return category
    return None


def is_explicit_rental_title(title):
    """Exclude only clear rental wording in the listing title; ambiguous/sale titles stay in."""
    normalized = " ".join(str(title or "").casefold().split())
    if not normalized:
        return False
    # A negation or explicit sale wording makes a bare mention of rent ambiguous.
    if re.search(r"\bне\s+(?:(?:для\s+)?аренд\w*|сдам|сдаю|сда[её]тся)\b|\bбез\s+аренд\w*\b|\bаренд\w*\s+не\b", normalized):
        return False
    if re.search(r"\b(?:продам|продаю|продажа|прода[её]тся)\b", normalized):
        return False
    return bool(re.search(r"\b(?:аренд\w*|сдам|сдаю|сда[её]тся)\b", normalized))


def collect_youla_api_links(search_url, category_slug, max_price, type_filter=None, max_links=SEARCH_LINK_LIMIT, prefilter_counts=None):
    """Собирает объявления компьютерной категории через JSON/GraphQL Юлы."""
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131 Safari/537.36",
        "Accept-Language": "ru,en;q=0.9",
    }
    try:
        page_response = requests.get(search_url, headers=headers, timeout=25)
        page_response.raise_for_status()
    except requests.RequestException as exc:
        raise YoulaApiError(f"Не удалось получить параметры категории Юлы: {exc}") from exc

    page_state = parse_youla_page_state(page_response.text)
    auth = page_state.get("auth") or {}
    data = page_state.get("data") or {}
    subcategory_slug = category_slug.strip("/").split("/")[-1]
    subcategory = find_youla_subcategory(data.get("legacyCategories"), subcategory_slug)
    if not subcategory:
        raise YoulaApiError(f"Категория «{subcategory_slug}» отсутствует в каталоге Юлы.")

    attributes = [
        {"slug": "categories", "value": [subcategory_slug], "from": None, "to": None},
        {"slug": "price", "value": [], "from": None, "to": int(max_price) * 100},
    ]
    if type_filter and type_filter != "🌐 Все типы сразу":
        type_value = find_youla_type_value(data.get("legacyFields"), type_filter)
        if not type_value:
            raise YoulaApiError(
                f"Юла не подтвердила тип «{type_filter}» для категории «{subcategory.get('name', subcategory_slug)}». Поиск остановлен, чтобы не показать все объявления категории."
            )
        type_field_slug, type_id = type_value
        attributes.append({"slug": type_field_slug, "value": [type_id], "from": None, "to": None})

    api_url = auth.get("apiFederationUri")
    uid = auth.get("uid")
    city_id = (auth.get("geoLocation") or {}).get("params", {}).get("id")
    if not api_url or not uid:
        raise YoulaApiError("Юла не передала параметры подключения к JSON API.")
    if not city_id:
        raise YoulaApiError("Юла не подтвердила город поиска. Остановил запрос, чтобы не показать объявления из других регионов.")

    api_headers = {
        "User-Agent": headers["User-Agent"],
        "x-app-id": auth.get("apiClientId") or "web/3",
        "x-uid": uid,
        "uid": uid,
        "authorization": "",
        "content-type": "application/json",
        "origin": "https://youla.ru",
        "referer": search_url,
        "x-youla-splits": auth.get("abSplits", ""),
        "accept": "*/*",
    }
    # Persisted query каталога, которую использует текущая web-версия Юлы.
    request_body = {
        "operationName": "catalogProductsBoard",
        "variables": {
            "sort": "DEFAULT",
            "attributes": attributes,
            "datePublished": None,
            "location": {
                "latitude": None,
                "longitude": None,
                "city": city_id,
                "distanceMax": None,
            },
            "search": "",
            "cursor": "",
        },
        "extensions": {
            "persistedQuery": {
                "version": 1,
                "sha256Hash": "6e7275a709ca5eb1df17abfb9d5d68212ad910dd711d55446ed6fa59557e2602",
            }
        },
    }

    links = []
    seen = set()
    cursor = ""
    pages = 0
    rental_excluded = 0
    expected_subcategory_id = subcategory.get("id")
    while len(links) < max_links:
        request_body["variables"]["cursor"] = cursor
        try:
            response = requests.post(api_url, json=request_body, headers=api_headers, timeout=30)
            response.raise_for_status()
            payload = response.json()
        except (requests.RequestException, ValueError) as exc:
            raise YoulaApiError(f"Ошибка запроса объявлений к JSON API Юлы: {exc}") from exc

        if payload.get("errors"):
            messages = "; ".join(str(error.get("message", "ошибка API")) for error in payload["errors"])
            raise YoulaApiError(f"JSON API Юлы отклонил запрос каталога: {messages}")
        feed = (payload.get("data") or {}).get("feed") or {}
        page_info = feed.get("pageInfo") or {}
        if not page_info:
            raise YoulaApiError("JSON API Юлы вернул ответ без данных пагинации.")

        for item in feed.get("items") or []:
            product = item.get("product")
            if not isinstance(product, dict):
                continue
            if expected_subcategory_id is not None and product.get("subcategoryId") != expected_subcategory_id:
                continue
            product_city = (product.get("location") or {}).get("city")
            if product_city != city_id:
                continue
            price = (product.get("price") or {}).get("realPrice") or {}
            price_value = price.get("price")
            if price_value is None or price_value > int(max_price) * 100:
                continue
            product_url = product.get("url")
            if not product_url:
                continue
            link = urljoin("https://youla.ru", product_url).split("?")[0].rstrip("/")
            if link in seen:
                continue
            seen.add(link)
            # The catalog response includes the title. Remove only unambiguous rental ads
            # before presenting the list; keep anything that looks like a sale or is unclear.
            if is_explicit_rental_title(product.get("name")):
                rental_excluded += 1
                continue
            links.append(link)
            if len(links) >= max_links:
                break

        pages += 1
        if not page_info.get("hasNextPage") or len(links) >= max_links:
            break
        next_cursor = page_info.get("cursor")
        if not next_cursor or next_cursor == cursor:
            raise YoulaApiError("Юла не продвинула страницу выдачи; остановил сбор, чтобы не зациклиться.")
        cursor = next_cursor
        if pages >= 10:
            break

    type_label = f"; тип «{type_filter}»" if type_filter and type_filter != "🌐 Все типы сразу" else ""
    if prefilter_counts is not None:
        prefilter_counts["rental"] = rental_excluded
    print(f"JSON API Юлы: категория «{subcategory.get('name', subcategory_slug)}»{type_label}; бюджет до {max_price} ₽; собрано {len(links)} ссылок, исключено явных аренд: {rental_excluded}, страниц: {pages}.")
    return links


def has_recommendations_banner(driver):
    try:
        body_text = driver.find_element(By.TAG_NAME, "body").text.lower()
        for phrase in STOP_WORDS:
            if phrase in body_text:
                return True
    except Exception:
        pass
    return False


def collect_links_while_scrolling(driver, max_links=SEARCH_LINK_LIMIT, prefilter_counts=None):
    all_links = []
    unique_check = set()
    rental_excluded = 0

    for _ in range(35):
        if state["stop_flag"]:
            break

        items = driver.find_elements(By.CSS_SELECTOR, "a[href*='/yakutsk/']")
        for item in items:
            try:
                link = item.get_attribute("href")
                if not link:
                    continue
                clean_link = link.split("?")[0].rstrip(SLASH)
                parts = clean_link.split(SLASH)
                last_part = parts[-1]

                if len(parts) >= 5 and "-" in last_part and len(last_part.split("-")[-1]) >= 20:
                    if clean_link in unique_check:
                        continue
                    unique_check.add(clean_link)
                    card_text = item.text or item.get_attribute("aria-label") or ""
                    if is_explicit_rental_title(card_text):
                        rental_excluded += 1
                        continue
                    all_links.append(clean_link)
                    if len(all_links) >= max_links:
                        if prefilter_counts is not None:
                            prefilter_counts["rental"] = rental_excluded
                        print(f"Достигнут предел предварительного сбора: {max_links} ссылок.")
                        return all_links
            except Exception:
                continue

        if has_recommendations_banner(driver):
            print("Достигнута граница блока рекомендаций Юлы — останавливаю сбор.")
            break

        try:
            buttons = driver.find_elements(By.XPATH, "//button[contains(., 'Показать ещё') or contains(., 'Показать еще')]")
            for btn in buttons:
                if btn.is_displayed():
                    driver.execute_script("arguments[0].click();", btn)
                    time.sleep(2)
        except Exception:
            pass

        driver.execute_script("window.scrollBy(0, 800);")
        time.sleep(1.5)

        at_bottom = driver.execute_script(
            "return (window.innerHeight + window.scrollY) >= document.body.scrollHeight - 50;"
        )
        if at_bottom:
            time.sleep(1.5)
            break

    if prefilter_counts is not None:
        prefilter_counts["rental"] = rental_excluded
    return all_links


def get_ad_images(driver):
    images = []
    img_elements = driver.find_elements(By.TAG_NAME, "img")
    seen_urls = set()

    for img in img_elements:
        src = img.get_attribute("src")
        if not src or src in seen_urls or not src.startswith("http"):
            continue
        try:
            width = int(img.get_attribute("naturalWidth") or 0)
            if width >= 300:
                seen_urls.add(src)
                resp = requests.get(src, timeout=5)
                if resp.ok:
                    pil_img = Image.open(io.BytesIO(resp.content)).convert("RGB")
                    images.append(pil_img)
                    if len(images) >= 3:
                        break
        except Exception:
            continue
    return images


def extract_product_from_youla_state(state_data):
    """Return the listing product embedded in Youla's structured page state."""
    entities = state_data.get("entities", {}) if isinstance(state_data, dict) else {}
    products = entities.get("products", []) if isinstance(entities, dict) else []
    if isinstance(products, dict):
        products = list(products.values())
    if isinstance(products, list):
        return next((item for item in products if isinstance(item, dict)), None)
    return None


def fetch_ad_details(link):
    """Fetch listing text and photos from Youla's embedded JSON state, without Selenium."""
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131 Safari/537.36",
        "Accept-Language": "ru,en;q=0.9",
    }
    response = requests.get(link, headers=headers, timeout=20)
    response.raise_for_status()
    product = extract_product_from_youla_state(parse_youla_page_state(response.text))
    if not product:
        raise YoulaApiError("В ответе Юлы не найден JSON с данными объявления.")

    title = str(product.get("name") or product.get("title") or "Объявление Юлы").strip()
    parts = [f"Название: {title}"]
    description = product.get("description")
    if description:
        parts.append(f"Описание продавца: {description}")
    price = product.get("priceText")
    if not price and product.get("price") is not None:
        raw_price = product.get("price")
        price = f"{raw_price / 100:g} ₽" if isinstance(raw_price, (int, float)) else raw_price
    if price:
        parts.append(f"Цена: {price}")
    for label, key in (("Категория", "category"), ("Раздел", "subcategory")):
        value = product.get(key)
        if isinstance(value, dict):
            value = value.get("name") or value.get("title")
        if value:
            parts.append(f"{label}: {value}")
    attributes = product.get("attributes") or []
    if isinstance(attributes, dict):
        attributes = attributes.values()
    for attr in attributes:
        if not isinstance(attr, dict):
            continue
        name = attr.get("name") or attr.get("title") or attr.get("label")
        value = attr.get("value") or attr.get("valueText")
        if isinstance(value, dict):
            value = value.get("name") or value.get("value")
        if name and value:
            parts.append(f"{name}: {value}")

    image_urls = []
    for image in product.get("images") or []:
        if isinstance(image, str):
            image_url = image
        elif isinstance(image, dict):
            image_url = image.get("url") or image.get("src") or image.get("original")
        else:
            image_url = None
        if image_url:
            if image_url.startswith("//"):
                image_url = "https:" + image_url
            if image_url.startswith("http") and image_url not in image_urls:
                image_urls.append(image_url)

    images = []
    for image_url in image_urls[:3]:
        try:
            image_response = requests.get(image_url, headers=headers, timeout=10)
            image_response.raise_for_status()
            image = Image.open(io.BytesIO(image_response.content)).convert("RGB")
            image.thumbnail((1600, 1600))
            images.append(image)
        except Exception as exc:
            print(f"Не удалось загрузить фото объявления: {exc}")
    return title, "\n".join(parts), images


def title_from_listing_link(link):
    slug = urlsplit(link).path.rstrip("/").split("/")[-1]
    slug = re.sub(r"-[0-9a-f]{20,}$", "", slug, flags=re.IGNORECASE)
    title = re.sub(r"[-_]+", " ", slug).strip()
    return title[:120].capitalize() if title else "Объявление без заголовка"


def inspect_single_ad(driver, link, query_text, max_price, type_filter=None, single_mode=False, cache=None):
    ok_cache_key, skip_cache_key, legacy_cache_key = get_ad_cache_keys(
        link, query_text, max_price, type_filter
    )

    if not single_mode and cache is not None:
        cached_key = next(
            (key for key in (ok_cache_key, skip_cache_key, legacy_cache_key) if key in cache),
            None
        )
        if cached_key:
            cached_val = cache[cached_key]
        else:
            cached_val = None
    else:
        cached_val = None

    if cached_val is not None:
        if str(cached_val).startswith("SKIP:"):
            reason = cached_val.split(":", 1)[1].strip()
            print(f"[Из кэша] Отсеян ({reason}): {link}")
            return ("SKIP", {"reason": reason, "title": title_from_listing_link(link), "link": link})
        print(f"[Из кэша] Подходит: {link}")
        return ("OK", cached_val)

    try:
        title, page_text, images = fetch_ad_details(link)
    except Exception as exc:
        print(f"[Юла JSON] Не удалось получить карточку, пробую страницу браузера: {exc}")
        if driver is None:
            return None
        driver.get(link)
        time.sleep(2)
        title = driver.title.split("—")[0].strip()
        page_text = driver.find_element(By.TAG_NAME, "body").text
        images = get_ad_images(driver)

    print(f"[Gemini] Смотрю: {title} (фото: {len(images)} шт.)")

    if single_mode:
        prompt = f"""
Ты — осторожный консультант по покупке подержанной техники. Анализируй только предоставленные текст и фотографии объявления.
Не выдумывай характеристики и дефекты. Отделяй факты из объявления от предположений. Внимательно осмотри каждое приложенное фото: корпус, экран, углы, разъёмы и комплектность — только там, где это действительно видно. Описывай конкретные следы (царапины, сколы, трещины, загрязнение, потёртости), указывая фото/участок, если можешь определить. Не принимай блик, отражение, тень, отпечаток пальца или JPEG-артефакт за царапину. Если не можешь надёжно отличить дефект от блика/грязи, прямо скажи об этом и попроси крупный снимок при ровном освещении. Если участок закрыт, размыт или не попал в кадр, укажи это как «не удалось проверить по фото» и предложи, что попросить снять. Отсутствие видимых повреждений не означает, что их нет. Не утверждай, что устройство протестировано.

Заголовок: {title}
Текст страницы: {page_text[:3000]}
Фотографий для анализа: {len(images)}

Ответь по-русски в формате:
🧾 Краткий вывод: что продают и кому может подойти.
📌 Что известно: модель, характеристики и цена, только если они явно указаны; неизвестное пометь «не указано».
🖼️ Осмотр фото: конкретные видимые следы с указанием участка; отдельно сомнительные блики/пятна; что не попало в кадр или неразборчиво. Не делай вывод, что дефект точно есть, если фото этого не подтверждает.
❓ Чего не хватает: важная информация из описания, которую нельзя подтвердить.
⚠️ Риски и уверенность: низкая/средняя/высокая уверенность и почему; не делай вывод о надёжности продавца без оснований.
💬 Что спросить продавца: 3–5 коротких вопросов, связанных именно с этой моделью и найденными пробелами.
✅ Перед покупкой: подходящие проверки при личной встрече. Не предлагай опасные или чрезмерно сложные действия.
"""
    else:
        type_rule = f"; выбранный тип — «{type_filter}»" if (type_filter and type_filter != "🌐 Все типы сразу") else ""
        prompt = f"""
Ты — осторожный эксперт по б/у товарам. Пользователь ищет: «{query_text}»{type_rule}, бюджет до {max_price} рублей.
Объявление:
Заголовок: {title}
Текст страницы: {page_text[:2600]}
Фотографий для анализа: {len(images)}

Сначала определи соответствие запросу и бюджету. Отсекай только если из текста ясно, что это аренда/скупка, аксессуар вместо товара, товар на запчасти, явно другой тип либо цена выше бюджета. При неоднозначности не отсекай: пометь сомнение.
Если явно не подходит, ответь строго: ПРОПУСТИТЬ: <краткая причина>.
Иначе подготовь компактную карточку для сравнения с другими объявлениями. Не называй предложение «проверенным» и не придумывай характеристики/состояние. Отделяй текстовые факты от наблюдений по фото. Внимательно осмотри все приложенные фотографии: корпус, углы, экран/матрицу, разъёмы и комплектность, если они попали в кадр. Отмечай конкретные видимые царапины, сколы, трещины, грязь и потёртости, но не путай их с бликами, отражениями, тенями и отпечатками. При сомнении явно напиши «не могу отличить по этому фото» и попроси крупное фото при ровном свете. Размытые, закрытые и не показанные участки помечай как непроверяемые по фото; отсутствие признака в кадре не доказывает отсутствие дефекта. Учитывай только {len(images)} загруженных фотографий. Укажи:
Название и ссылка будут добавлены программой.
• Цена и характеристики: только явно указанные, отсутствующие данные пометь.
• Производительность/пригодность: только подтверждённые характеристики и для каких задач их хватит; если сценарий использования неизвестен, не объявляй устройство «мощным» без контекста.
• Состояние по фото: конкретный участок и признак; сомнительные блики/пятна отмечай как неопределённость, а не как установленную царапину. Укажи, какие участки не удалось рассмотреть.
• Полнота описания: какие существенные характеристики или сведения о состоянии не указаны.
• Риски и уверенность оценки: низкая/средняя/высокая с причиной. Неизвестное снижает уверенность, но не является доказанным дефектом.
• Что спросить продавца: 2–3 конкретных вопроса, включая просьбу о дополнительных фото/видео, когда это поможет проверить сомнительный участок.
Пиши коротко, чтобы карточки можно было сравнить.
"""


    res = call_gemini([prompt] + images)
    if not res:
        return None

    if not single_mode and "ПРОПУСТИТЬ" in res.upper():
        reason = "не подходит под критерии"
        if ":" in res:
            reason = res.split(":", 1)[1].strip().lower()
        print(f"[Gemini] Отсеян ({reason}): {title}")
        if cache is not None:
            cache[skip_cache_key] = f"SKIP:{reason}"
        return ("SKIP", {"reason": reason, "title": title, "link": link})

    formatted = f"Название: {title}\nСводка ИИ: {res}\nСсылка: {link}"
    if not single_mode and cache is not None:
        cache[ok_cache_key] = formatted
    return ("OK", formatted)


def make_tier_list(good_ads, query_text, max_price, type_filter=None):
    ads_block = "\n\n---\n\n".join(good_ads)
    type_label = f" ({type_filter})" if (type_filter and type_filter != "🌐 Все типы сразу") else ""
    prompt = f"""
Сравни объявления ниже по запросу «{query_text}{type_label}» в Якутске, бюджет до {max_price} рублей.

{ads_block}

Составь честный рейтинг. В начале явно объясни рубрику: пригодность под запрос и подтверждённые характеристики — 30%; состояние и заявленные/видимые дефекты — 30%; соотношение цены и подтверждённых возможностей среди этих объявлений — 20%; полнота описания и возможность проверить состояние — 20%. Это ориентиры для сравнения, а не точные измерения. Не сравнивай с рынком в целом и не выдумывай рыночные цены. Не называй устройства проверенными или гарантированно исправными. Неизвестные характеристики снижают уверенность, но не означают автоматически неисправность; возможный дефект по фото не выдавай за установленный. Если фото бликуют, размыты или не показывают важные участки, скажи это и укажи, какие дополнительные снимки запросить. Не позволяй высокой производительности компенсировать серьёзный подтверждённый дефект. Если цель покупки неизвестна, не делай один вывод о производительности: поясни, для каких задач каждый вариант может подойти по подтверждённым характеристикам.

Формат:
🏆 Лучший баланс / 🥈 Альтернатива / 🥉 Компромисс (используй только подходящие позиции; не вынуждайся заполнять все места).
Для каждого: название и цена; почему занял это место по указанной рубрике; подтверждённая производительность и подходящие задачи; сильные стороны; состояние по фото с различением явного признака и сомнения (блик/грязь/размытость); главный риск/неизвестное; что запросить у продавца; уверенность оценки (низкая/средняя/высокая); ссылка.
Затем раздел «Что уточнить в первую очередь» — до 5 наиболее важных вопросов продавцам, привязанных к объявлениям.
В конце коротко поясни: рейтинг основан только на тексте и фотографиях объявлений; фактическое состояние нужно проверить при встрече.
Пиши понятно, без искусственной точности и рекламного тона.
"""
    res = call_gemini(prompt)
    return res if res else "\n\n".join(good_ads)


def make_full_scan_report(scan_report):
    good_ads = scan_report.get("good_ads", [])
    skipped_ads = scan_report.get("skipped_ads", [])
    failed_ads = scan_report.get("failed_ads", [])
    if not good_ads and not skipped_ads and not failed_ads:
        return "Для этого поиска пока нет сохранённого списка результатов."

    good_block = "\n\n---\n\n".join(
        f"[ID-{index:03d}]\n{ad}" for index, ad in enumerate(good_ads, 1)
    ) or "Подходящих карточек нет."
    skipped_block = "\n".join(
        f"ОТСЕЯН №{index}: {item.get('title', 'Без заголовка')} — {item.get('reason', 'не подошло по критериям')} — {item.get('link', '')}"
        for index, item in enumerate(skipped_ads, 1)
    ) or "Нет объявлений, которые ИИ явно отсеял."
    failed_block = "\n".join(
        f"НЕ УДАЛОСЬ ОЦЕНИТЬ №{index}: {item.get('title', 'Без заголовка')} — {item.get('reason', 'не получены данные или ответ ИИ')} — {item.get('link', '')}"
        for index, item in enumerate(failed_ads, 1)
    ) or "Нет карточек с ошибкой анализа."

    prompt = f"""
Ты составляешь подробное продолжение уже отправленного тир-листа.
Запрос: «{scan_report.get('query', '')}»; бюджет до {scan_report.get('max_price', '')} ₽; тип: {scan_report.get('type_filter') or 'все'}.
В тир-листе уже показаны лидеры:
{scan_report.get('tier_list') or 'Подходящих лидеров нет.'}

Ниже — ВСЕ карточки, которые прошли первичный анализ. В начале строки каждого кандидата стоит обязательный ID вида [ID-001]. Не меняй ID и выведи каждый такой ID ровно один раз.
{good_block}

Ответь по-русски кратко, но не пропускай ни одного кандидата. Для каждого выведи обязательный ID без изменений, название, цену и одну конкретную причину: почему он уже среди лидеров либо почему уступает лидерам по подтверждённым характеристикам, состоянию, цене или полноте описания. Обязательно назови главный риск/неизвестное из его карточки. Не называй просто «хуже» и не придумывай фактов. Отделяй неизвестное от доказанного недостатка. Ссылки сохрани.
В начале укажи, что ранжирование качественное и сравнивает только эти объявления. Не пересказывай полностью весь тир-лист.
"""
    result = call_gemini(prompt) if good_ads else None
    if result:
        expected_ids = [f"ID-{index:03d}" for index in range(1, len(good_ads) + 1)]
        missing_ids = [candidate_id for candidate_id in expected_ids if candidate_id not in result]
        report_parts = [
            f"📋 ПОЛНЫЙ РАЗБОР {scan_report.get('scanned_count', len(good_ads) + len(skipped_ads) + len(failed_ads))} ПРОВЕРЕННЫХ ОБЪЯВЛЕНИЙ",
            result,
        ]
        if missing_ids:
            report_parts.append("Карточки, для которых ИИ не выдал сравнение (исходная оценка сохранена):")
            for candidate_id in missing_ids:
                index = int(candidate_id.split("-")[-1])
                report_parts.append(f"[{candidate_id}] {good_ads[index - 1]}")
        if skipped_ads:
            report_parts.append("🚫 ЯВНО ОТСЕЯНЫ ИИ")
            report_parts.extend(
                f"• {item.get('title', 'Без заголовка')} — {item.get('reason', 'не подошло по критериям')}\n{item.get('link', '')}"
                for item in skipped_ads
            )
        if failed_ads:
            report_parts.append("⚠️ НЕ УДАЛОСЬ ОЦЕНИТЬ")
            report_parts.extend(
                f"• {item.get('title', 'Без заголовка')} — {item.get('reason', 'не получены данные или ответ ИИ')}\n{item.get('link', '')}"
                for item in failed_ads
            )
        return "\n\n".join(report_parts)

    # Keep the complete list available even if the second model request fails.
    fallback = ["📋 Полный список проверенных карточек (сравнительный комментарий ИИ временно недоступен)."]
    fallback.extend(good_ads)
    fallback.append("Явно отсеянные:")
    fallback.append(skipped_block)
    fallback.append("Не удалось оценить:")
    fallback.append(failed_block)
    return "\n\n".join(fallback)


def send_long_message(chat_id, text, reply_markup=None):
    # Keep a generous margin under Telegram's 4096-character message limit and
    # prefer splitting on paragraph boundaries so Cyrillic/emoji are never cut mid-card.
    chunks = []
    remaining = text or " "
    max_utf16_units = 3500
    while remaining:
        used_units = 0
        end = 0
        last_newline = -1
        for index, character in enumerate(remaining):
            units = 2 if ord(character) > 0xFFFF else 1
            if used_units + units > max_utf16_units:
                break
            used_units += units
            end = index + 1
            if character == "\n":
                last_newline = end
        if end >= len(remaining):
            chunks.append(remaining)
            break
        split_at = last_newline if last_newline >= end // 2 else end
        chunks.append(remaining[:split_at].rstrip())
        remaining = remaining[split_at:].lstrip("\n")
    if not chunks:
        chunks = [" "]
    for index, chunk in enumerate(chunks):
        is_last = index == len(chunks) - 1
        markup = reply_markup if is_last and reply_markup is not None else get_main_keyboard()
        safe_send(chat_id, chunk, reply_markup=markup)


def prepare_search_preview(chat_id, query_text, max_price, category_slug=None, type_filter=None, previous_links=None):
    state["is_scanning"] = True
    state["stop_flag"] = False

    if not category_slug:
        clean_query = normalize_search_query(query_text)
    else:
        clean_query = query_text

    url = build_search_url(clean_query, max_price, category_slug=category_slug)
    type_info = f"\n• Тип: **{type_filter}**" if (type_filter and type_filter != "🌐 Все типы сразу") else ""
    preserved_info = (
        f"\n• Сохранённых подходящих вариантов из прошлого тир-листа: **{len(previous_links)}**"
        if previous_links else ""
    )

    safe_send(
        chat_id,
        f"🔎 Открываю Юлу (Якутск)...\n"
        f"• Раздел/запрос: **{clean_query}**{type_info}\n"
        f"• Бюджет: до **{max_price} ₽**{preserved_info}",
        parse_mode="Markdown"
    )

    driver = None
    prefilter_counts = {"rental": 0}
    try:
        if category_slug and category_slug.startswith("kompyutery/"):
            all_links = collect_youla_api_links(
                url, category_slug, max_price, type_filter=type_filter,
                max_links=SEARCH_LINK_LIMIT, prefilter_counts=prefilter_counts,
            )
        else:
            # Свободный текстовый поиск и пока не подключённые категории
            # продолжают собираться через страницу Юлы.
            driver = get_driver()
            driver.get(url)
            time.sleep(6)
            if "404" in driver.title.lower() or "страницы не существует" in driver.find_element(By.TAG_NAME, "body").text.lower():
                safe_send(chat_id, "⚠️ Раздел не найден на Юле (404). Попробуйте поиск по словам.", reply_markup=get_main_keyboard())
                return
            all_links = collect_links_while_scrolling(
                driver, max_links=SEARCH_LINK_LIMIT, prefilter_counts=prefilter_counts
            )

        if state["stop_flag"]:
            safe_send(chat_id, "🛑 Поиск остановлен. Предыдущий тир-лист сохранён.", reply_markup=get_main_keyboard())
            return

        if previous_links:
            all_links = list(dict.fromkeys(list(previous_links) + all_links))

        if not all_links:
            rental_note = (
                f" Из них {prefilter_counts['rental']} заголовков явно указывали на аренду; их не включил в проверку."
                if prefilter_counts["rental"] else ""
            )
            safe_send(
                chat_id,
                f"🤷‍♂️ По выбранным фильтрам ({clean_query}{', ' + type_filter if type_filter and type_filter != '🌐 Все типы сразу' else ''}, до {max_price} ₽) объявлений для проверки в Якутске сейчас нет.{rental_note}",
                reply_markup=get_main_keyboard()
            )
            return

        cache = load_cache()
        cached_count = sum(
            1 for lnk in all_links
            if is_ad_cached(cache, lnk, clean_query, max_price, type_filter)
        )
        new_count = len(all_links) - cached_count
        approx_min = max(1, round((new_count * 8) / 60)) if new_count > 0 else 0

        state["pending_search"] = {
            "query": clean_query,
            "max_price": max_price,
            "links": all_links,
            "type_filter": type_filter,
            "category_slug": category_slug,
        }

        markup = types.InlineKeyboardMarkup()
        markup.add(types.InlineKeyboardButton(
            f"🚀 Все {len(all_links)} ({new_count} новых + {cached_count} сохранённых)",
            callback_data="scan_all",
        ))
        if len(all_links) > 50:
            first_50_cached = sum(
                1 for lnk in all_links[:50]
                if is_ad_cached(cache, lnk, clean_query, max_price, type_filter)
            )
            markup.add(types.InlineKeyboardButton(
                f"⚡ Первые 50 ({50-first_50_cached} новых + {first_50_cached} сохранённых)",
                callback_data="scan_50",
            ))
        markup.add(types.InlineKeyboardButton("❌ Отмена", callback_data="scan_cancel"))

        rental_info = (
            f"🚫 Явная аренда исключена до ИИ: **{prefilter_counts['rental']} шт.** (по заголовку)\n"
            if prefilter_counts["rental"] else ""
        )
        info_text = (
            f"📦 Собрано ссылок на объявления: **{len(all_links)} шт.**\n"
            f"{rental_info}"
            f"💾 Уже есть в памяти (кэше): **{cached_count} шт.**\n"
            f"🆕 Новых для анализа ИИ: **{new_count} шт.**\n"
            f"⏱ Примерное время проверки: **~{approx_min} мин.**\n\n"
            f"Новая выдача ограничена {SEARCH_LINK_LIMIT} ссылками; сохранённые подходящие варианты из прошлого тир-листа добавлены отдельно. Если достигнут лимит, объявлений может быть больше. Это выборка, а не общее число объявлений. После запуска карточки будут повторно сверены с запросом и типом. Запустить анализ?"
        )
        safe_send(chat_id, info_text, parse_mode="Markdown", reply_markup=markup)

    except Exception as e:
        safe_send(chat_id, f"⚠️ Ошибка при сборе списка: {e}", reply_markup=get_main_keyboard())
    finally:
        if driver is not None:
            driver.quit()
        state["is_scanning"] = False


def execute_ai_scan(chat_id, limit_count=None):
    pending = state.get("pending_search")
    if not pending:
        safe_send(chat_id, "⚠️ Нет подготовленного списка. Сначала выберите категорию или напишите запрос.", reply_markup=get_main_keyboard())
        return

    state["is_scanning"] = True
    state["stop_flag"] = False

    query_text = pending["query"]
    max_price = pending["max_price"]
    type_filter = pending.get("type_filter")
    category_slug = pending.get("category_slug")
    links_to_check = pending["links"][:limit_count] if limit_count else pending["links"]
    state["pending_search"] = None

    type_label = f" [{type_filter}]" if (type_filter and type_filter != "🌐 Все типы сразу") else ""
    safe_send(
        chat_id,
        f"🧠 Запускаю нейросеть Gemini для **{len(links_to_check)} шт.** («{query_text}{type_label}» до {max_price} ₽)...\n"
        f"_(Для остановки нажмите «🛑 Остановить поиск»)_",
        parse_mode="Markdown",
        reply_markup=get_main_keyboard()
    )

    cache = load_cache()
    good_ads = []
    skip_reasons = {}
    skipped_ads = []
    failed_ads = []
    processed_count = 0
    driver = None

    try:
        for idx, link in enumerate(links_to_check, 1):
            if state["stop_flag"]:
                safe_send(chat_id, f"🛑 Остановлено на {idx}-м объявлении. Собираю тир-лист из уже проверенных...")
                break

            print(f"[{idx}/{len(links_to_check)}] Обработка...")
            processed_count = idx
            was_in_cache = is_ad_cached(cache, link, query_text, max_price, type_filter)

            outcome = inspect_single_ad(
                driver, link, query_text, max_price,
                type_filter=type_filter, single_mode=False, cache=cache
            )
            if outcome:
                status, data = outcome
                if status == "OK":
                    good_ads.append(data)
                elif status == "SKIP":
                    reason = data.get("reason", "не подошло по критериям") if isinstance(data, dict) else str(data)
                    skip_reasons[reason] = skip_reasons.get(reason, 0) + 1
                    skipped_ads.append(data if isinstance(data, dict) else {
                        "title": title_from_listing_link(link), "reason": reason, "link": link
                    })
            else:
                failed_ads.append({
                    "title": title_from_listing_link(link),
                    "reason": "Юла не отдала карточку или ИИ не вернул оценку",
                    "link": link,
                })

            if idx % 5 == 0:
                save_cache(cache)

            if not was_in_cache:
                time.sleep(4)

        save_cache(cache)

        if good_ads:
            tier_list = make_tier_list(good_ads, query_text, max_price, type_filter=type_filter)
            state["last_scan_report"][chat_id] = {
                "query": query_text,
                "max_price": max_price,
                "type_filter": type_filter,
                "scanned_count": processed_count,
                "good_ads": good_ads,
                "skipped_ads": skipped_ads,
                "failed_ads": failed_ads,
                "tier_list": tier_list,
            }
            state["last_tier_list"][chat_id] = tier_list + "\n\nОбъявления:\n" + "\n\n".join(good_ads)
            successful_links = []
            for ad in good_ads:
                match = re.search(r"^Ссылка:\s*(https?://\S+)", ad, re.MULTILINE)
                if match:
                    successful_links.append(match.group(1).rstrip(".,)"))
            state["last_search"][chat_id] = {
                "query": query_text,
                "max_price": max_price,
                "type_filter": type_filter,
                "category_slug": category_slug,
                "successful_links": list(dict.fromkeys(successful_links)),
            }
            save_search_context()
            budget_markup = types.InlineKeyboardMarkup()
            budget_markup.add(types.InlineKeyboardButton("📋 Все проверенные и почему", callback_data="full_scan_report"))
            budget_markup.add(types.InlineKeyboardButton("📈 Увеличить бюджет", callback_data="increase_budget"))
            send_long_message(
                chat_id,
                f"📊 ТИР-ЛИСТ: {query_text.upper()}{type_label} (до {max_price} ₽)\n\n{tier_list}",
                reply_markup=budget_markup,
            )
        else:
            state["last_scan_report"][chat_id] = {
                "query": query_text,
                "max_price": max_price,
                "type_filter": type_filter,
                "scanned_count": processed_count,
                "good_ads": [],
                "skipped_ads": skipped_ads,
                "failed_ads": failed_ads,
                "tier_list": "",
            }
            state["last_search"][chat_id] = {
                "query": query_text,
                "max_price": max_price,
                "type_filter": type_filter,
                "category_slug": category_slug,
                "successful_links": [],
            }
            save_search_context()
            reasons_lines = [f"• {r}: {cnt} шт." for r, cnt in sorted(skip_reasons.items(), key=lambda x: -x[1])]
            reasons_text = "\n".join(reasons_lines) if reasons_lines else "• не соответствуют параметрам поиска"
            budget_markup = types.InlineKeyboardMarkup()
            budget_markup.add(types.InlineKeyboardButton("📋 Показать все проверки и причины", callback_data="full_scan_report"))
            budget_markup.add(types.InlineKeyboardButton("📈 Увеличить бюджет", callback_data="increase_budget"))
            safe_send(
                chat_id,
                f"🤷‍♂️ Проверил **{len(links_to_check)}** объявлений по запросу «{query_text}{type_label}» до **{max_price} ₽** — подходящих вариантов не нашлось.\n\n"
                f"📋 **Почему отсеялись объявления:**\n{reasons_text}\n\n"
                f"💡 Попробуйте увеличить бюджет или выбрать «🌐 Все типы сразу».",
                parse_mode="Markdown",
                reply_markup=budget_markup
            )

    except Exception as e:
        safe_send(chat_id, f"⚠️ Ошибка при проверке: {e}", reply_markup=get_main_keyboard())
    finally:
        if driver is not None:
            driver.quit()
        state["is_scanning"] = False
        state["stop_flag"] = False


def run_single_link_check(chat_id, link):
    state["is_scanning"] = True
    safe_send(chat_id, "👁️ Открываю объявление, изучаю фото и характеристики...")
    driver = get_driver()
    try:
        outcome = inspect_single_ad(driver, link, "", 0, single_mode=True)
        if outcome and outcome[0] == "OK":
            send_long_message(chat_id, f"🧠 Разбор объявления:\n\n{outcome[1]}")
        else:
            safe_send(chat_id, "⚠️ Не удалось проанализировать эту ссылку.", reply_markup=get_main_keyboard())
    finally:
        driver.quit()
        state["is_scanning"] = False


def send_full_scan_report(chat_id):
    report = state["last_scan_report"].get(chat_id)
    if not report:
        safe_send(chat_id, "Для последнего поиска нет сохранённого полного отчёта. Он появится после следующего завершённого анализа.")
        state["is_scanning"] = False
        return
    try:
        safe_send(chat_id, "🧠 Сопоставляю все проверенные варианты с тир-листом. Это может занять несколько десятков секунд.")
        report_text = make_full_scan_report(report)
        send_long_message(chat_id, report_text, reply_markup=get_main_keyboard())
    except Exception as exc:
        print("Ошибка подробного отчёта:", exc)
        safe_send(chat_id, f"⚠️ Не удалось собрать полный отчёт: {exc}", reply_markup=get_main_keyboard())
    finally:
        state["is_scanning"] = False


# --- ОБРАБОТЧИКИ КНОПОК И СООБЩЕНИЙ ---

@bot.callback_query_handler(func=lambda call: True)
def handle_callbacks(call):
    if call.message.chat.id != CHAT_ID:
        return
    try:
        bot.answer_callback_query(call.id)
    except Exception:
        pass

    if call.data == "scan_cancel":
        state["pending_search"] = None
        safe_send(call.message.chat.id, "❌ Поиск отменен.", reply_markup=get_main_keyboard())
        return

    if state["is_scanning"]:
        safe_send(call.message.chat.id, "⚠️ Сейчас уже идет проверка. Дождитесь окончания или нажмите «🛑 Остановить поиск».")
        return

    if call.data == "increase_budget":
        previous_search = state["last_search"].get(call.message.chat.id)
        if not previous_search:
            safe_send(call.message.chat.id, "⚠️ Нет завершённого поиска, для которого можно увеличить бюджет.")
            return
        state["awaiting_budget_increase"][call.message.chat.id] = dict(previous_search)
        safe_send(
            call.message.chat.id,
            f"Текущий лимит — до {previous_search['max_price']} ₽. Напишите новый бюджет выше этой суммы.\n\nПредыдущие подходящие объявления останутся в подборке, повторно анализировать их не придётся."
        )
        return

    if call.data == "full_scan_report":
        state["is_scanning"] = True
        threading.Thread(target=send_full_scan_report, args=(call.message.chat.id,)).start()
    elif call.data == "scan_all":
        threading.Thread(target=execute_ai_scan, args=(call.message.chat.id, None)).start()
    elif call.data == "scan_50":
        threading.Thread(target=execute_ai_scan, args=(call.message.chat.id, 50)).start()


@bot.message_handler(commands=["start", "help"])
def handle_start(message):
    if message.chat.id != CHAT_ID:
        return
    welcome = (
        "👋 Привет! Я твой ИИ-помощник для поиска выгодной техники и товаров на Юле в Якутске.\n\n"
        "**Как со мной работать:**\n"
        "1️⃣ Нажми **«💻 Компьютерная техника»** → выбери раздел (Ноутбуки, Видеокарты, Мониторы и др.) → выбери точный **Тип** → укажи бюджет.\n"
        "2️⃣ Или напиши текстом запрос для поиска по словам:\n"
        "• `найди ноутбук до 15000`\n"
        "• `видеокарта до 10 тыс`\n"
        "3️⃣ Скинь **прямую ссылку с Юлы**, и я сразу оценю фото и характеристики.\n"
        "4️⃣ Задай любой вопрос о железе — отвечу как эксперт."
    )
    safe_send(message.chat.id, welcome, parse_mode="Markdown", reply_markup=get_main_keyboard())


@bot.message_handler(func=lambda m: True)
def handle_text(message):
    if message.chat.id != CHAT_ID:
        return

    if not message.text:
        return
    text = message.text.strip()

    if text.casefold() in {"🛑 остановить поиск", "стоп", "остановить", "останови", "отмена", "отменить"}:
        state["awaiting_budget_increase"].pop(message.chat.id, None)
        if state["is_scanning"]:
            state["stop_flag"] = True
            safe_send(message.chat.id, "⏳ Останавливаю проверку после текущей карточки...")
        else:
            state["is_scanning"] = False
            state["awaiting_budget"] = None
            state["selected_category"] = None
            safe_send(message.chat.id, "Активный поиск не запущен. Статус сброшен.", reply_markup=get_main_keyboard())
        return

    if text == "⬅️ В главное меню":
        state["awaiting_budget"] = None
        state["awaiting_budget_increase"].pop(message.chat.id, None)
        state["selected_category"] = None
        safe_send(message.chat.id, "Главное меню:", reply_markup=get_main_keyboard())
        return

    if text == "⬅️ Назад к категориям":
        state["awaiting_budget"] = None
        state["awaiting_budget_increase"].pop(message.chat.id, None)
        state["selected_category"] = None
        safe_send(message.chat.id, "💻 Выберите раздел компьютерной техники:", reply_markup=get_comp_categories_keyboard())
        return

    full_report_request = any(phrase in text.casefold() for phrase in (
        "список всех", "все варианты", "все объявления", "почему не попал", "почему не вош", "не попали в тир", "весь список"
    ))
    if full_report_request:
        if state["is_scanning"]:
            safe_send(message.chat.id, "⚠️ Сначала дождитесь окончания текущей проверки.")
            return
        if state["last_scan_report"].get(message.chat.id):
            state["is_scanning"] = True
            threading.Thread(target=send_full_scan_report, args=(message.chat.id,)).start()
        else:
            safe_send(message.chat.id, "Полный список с причинами появится после следующего завершённого сканирования.")
        return

    if text == "🧹 Очистить кэш ИИ":
        if os.path.exists(CACHE_FILE):
            os.remove(CACHE_FILE)
        safe_send(message.chat.id, "🧹 Кэш проверенных объявлений очищен!", reply_markup=get_main_keyboard())
        return

    if text == "ℹ️ Инструкция":
        handle_start(message)
        return

    increase_context = state["awaiting_budget_increase"].get(message.chat.id)
    if increase_context:
        new_budget = parse_budget_message(text)
        if not new_budget:
            safe_send(message.chat.id, "Напишите только новую сумму, например 10000 или 10 тыс. Предыдущий тир-лист сохранён.")
            return
        if new_budget <= increase_context["max_price"]:
            safe_send(
                message.chat.id,
                f"Новый бюджет должен быть выше {increase_context['max_price']} ₽. Предыдущий тир-лист сохранён."
            )
            return
        if state["is_scanning"]:
            safe_send(message.chat.id, "⚠️ Дождитесь завершения текущего поиска.")
            return
        state["awaiting_budget_increase"].pop(message.chat.id, None)
        threading.Thread(
            target=prepare_search_preview,
            args=(
                message.chat.id,
                increase_context["query"],
                new_budget,
                increase_context.get("category_slug"),
                increase_context.get("type_filter"),
                increase_context.get("successful_links", []),
            ),
        ).start()
        return

    if text == "💻 Компьютерная техника":
        state["awaiting_budget_increase"].pop(message.chat.id, None)
        state["awaiting_budget"] = None
        state["selected_category"] = None
        safe_send(message.chat.id, "💻 Выберите раздел компьютерной техники:", reply_markup=get_comp_categories_keyboard())
        return

    selected_cat = state.get("selected_category")
    if selected_cat and (text == "🌐 Все типы сразу" or text in COMP_CATEGORIES[selected_cat]["types"]):
        cat_slug = COMP_CATEGORIES[selected_cat]["slug"]
        state["awaiting_budget"] = {
            "name": selected_cat,
            "slug": cat_slug,
            "type": text
        }
        safe_send(
            message.chat.id,
            f"✅ Выбрано: **{selected_cat}** → **{text}**\n\n💰 Напишите максимальный бюджет в рублях (например: `5000` или `15 тыс`):",
            parse_mode="Markdown"
        )
        return

    if text in COMP_CATEGORIES:
        state["selected_category"] = text
        state["awaiting_budget"] = None
        safe_send(
            message.chat.id,
            f"📂 Раздел: **{text}**\nТеперь выберите точный **Тип** товара (или «🌐 Все типы сразу»):",
            parse_mode="Markdown",
            reply_markup=get_types_keyboard(text)
        )
        return

    if state.get("awaiting_budget"):
        budget = parse_price_value(text)
        if budget and budget > 0:
            cat_info = state["awaiting_budget"]
            state["awaiting_budget"] = None
            state["selected_category"] = None
            if state["is_scanning"]:
                safe_send(message.chat.id, "⚠️ Дождитесь завершения текущей задачи.")
                return
            threading.Thread(
                target=prepare_search_preview,
                args=(message.chat.id, cat_info["name"], budget, cat_info["slug"], cat_info["type"])
            ).start()
            return

    if "youla.ru" in text:
        url_match = re.search(r'(https?://[^\s]+)', text)
        if url_match:
            if state["is_scanning"]:
                safe_send(message.chat.id, "⚠️ Сейчас идет поиск. Сначала остановите его или дождитесь конца.")
                return
            threading.Thread(target=run_single_link_check, args=(message.chat.id, url_match.group(1))).start()
            return

    if text == "📱 Смартфоны до 1500 ₽":
        if state["is_scanning"]:
            safe_send(message.chat.id, "⚠️ Поиск уже идет! Нажмите «🛑 Остановить поиск».")
            return
        threading.Thread(target=prepare_search_preview, args=(message.chat.id, "Смартфоны", 1500, "smartfony-planshety/smartfony", None)).start()
        return

    search_match = re.search(r'(?:найди|ищи|поиск)?\s*(.+?)\s+до\s+(.+)', text, re.IGNORECASE)
    text_lower = text.casefold()
    explicit_search_command = bool(re.match(r"^\s*(?:найди|ищи|поищи|поиск)\b", text_lower))
    budget_advice_question = (
        any(phrase in text_lower for phrase in ("что думаешь", "как думаешь", "стоит ли", "есть ли смысл", "может мне", "может сейчас"))
        and any(word in text_lower for word in ("бюджет", "лимит", "увелич", "поднять"))
    ) or ("?" in text and any(word in text_lower for word in ("бюджет", "лимит")))
    if search_match and (explicit_search_command or not budget_advice_question):
        query_item = search_match.group(1).strip()
        price_limit = parse_price_value(search_match.group(2))
        if price_limit and price_limit > 0:
            if state["is_scanning"]:
                safe_send(message.chat.id, "⚠️ Поиск уже идет! Сначала нажмите «🛑 Остановить поиск».")
                return
            threading.Thread(target=prepare_search_preview, args=(message.chat.id, query_item, price_limit, None, None)).start()
            return

    history = state["chat_history"].setdefault(message.chat.id, [])
    last_tier = state["last_tier_list"].get(message.chat.id, "Пока в этом чате нет свежего тир-листа.")
    conversation = "\n".join(history[-8:])
    reply = call_gemini(
        f"""Ты — практичный и осторожный советник по покупке подержанной техники и товаров.
Отвечай естественно, по существу и с объяснением причин. Не поддакивай автоматически. Если спрашивают, какой вариант лучше, сравни компромиссы и сначала уточни важные требования, если без них ответ ненадёжен. Объясняй характеристики простыми словами и связывай их с задачами пользователя. Не выдумывай факты объявления, тесты, дефекты и цены. Разделяй подтверждённое и предположения; при нехватке данных предложи точные вопросы продавцу и проверки при встрече.

Вопрос «стоит ли увеличить бюджет», «что будет, если поднять бюджет» и похожие формулировки — просьба посоветовать, а не команда начинать новый поиск. Объясни, что повышение лимита может добавить варианты, но не гарантирует, что они лучше; сравни с текущим тир-листом. Поиск запускай только после явного выбора кнопки увеличения бюджета или прямой команды найти товар.

Последний тир-лист и объявления:
{last_tier}

Недавний диалог:
{conversation or "(начало разговора)"}

Вопрос пользователя: {text}
"""
    )
    if reply:
        history.extend([f"Пользователь: {text}", f"Советник: {reply}"])
        state["chat_history"][message.chat.id] = history[-16:]
    if reply:
        send_long_message(message.chat.id, reply, reply_markup=get_main_keyboard())
    else:
        safe_send(message.chat.id, "⚠️ Сервер нейросети временно перегружен, повторите вопрос через пару секунд.", reply_markup=get_main_keyboard())


if __name__ == "__main__":
    print("Интерактивный Telegram-бот запущен! Откройте чат с ботом в Telegram.")
    restore_scan_report_from_cache()
    startup_text = "🤖 Бот запущен и готов к поиску."
    startup_markup = get_main_keyboard()
    restored_search = state["last_search"].get(CHAT_ID)
    if restored_search:
        type_note = f" · {restored_search['type_filter']}" if restored_search.get("type_filter") else ""
        startup_text += (
            f"\n\n💾 Восстановил прошлый поиск: {restored_search['query']}{type_note}, "
            f"до {restored_search['max_price']} ₽."
        )
        startup_markup = types.InlineKeyboardMarkup()
        if state["last_scan_report"].get(CHAT_ID):
            startup_markup.add(types.InlineKeyboardButton("📋 Все проверенные и почему", callback_data="full_scan_report"))
        startup_markup.add(types.InlineKeyboardButton("📈 Увеличить бюджет", callback_data="increase_budget"))
    safe_send(CHAT_ID, startup_text, reply_markup=startup_markup)
    bot.infinity_polling(timeout=60, long_polling_timeout=60)
