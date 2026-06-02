"""Сбор контактных данных организаций из 2GIS по запросу вида бизнеса.

Модуль строит поисковый URL 2GIS из текстового запроса (например "кафе",
"стоматология", "автосервис") и названия города, запускает реальный парсинг
через браузер Google Chrome и выводит контактные данные организаций
структурированными строками кода (формат `py`, см. `writer/writers/code_writer.py`).

Пример запуска::

    python -m parser_2gis.business "кафе" --city Москва --max-records 20

Результат выводится в консоль структурированными строками `Organization(...)`
и сохраняется в Python-модуль (по умолчанию `<запрос>_<город>.py`),
который можно импортировать::

    from кафе_москва import ORGANIZATIONS
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import subprocess
import sys
import urllib.parse

from .chrome.utils import locate_chrome_path
from .config import Configuration
from .logger import logger, setup_cli_logger
from .paths import data_path
from .runner import CLIRunner


def find_chrome_binary() -> str | None:
    """Найти исполняемый Chrome/Chromium.

    Сначала пробуем штатный поиск парсера, затем — типичные расположения
    Chromium от Playwright/Puppeteer (актуально для CI/облачных окружений).

    Returns:
        Путь до бинаря или None, если не найден.
    """
    path = locate_chrome_path()
    if path:
        return path

    # Chromium от Playwright / Puppeteer.
    candidates = [
        '/opt/pw-browsers/chromium-*/chrome-linux/chrome',
        os.path.expanduser('~/.cache/ms-playwright/chromium-*/chrome-linux/chrome'),
        os.path.expanduser('~/.cache/puppeteer/chrome/*/chrome-linux*/chrome'),
    ]
    for pattern in candidates:
        matches = sorted(glob.glob(pattern))
        if matches:
            return matches[-1]

    return None


def url_query_encode(query: str) -> str:
    """URL-кодирование поискового запроса.

    Кириллица (а-яё) и пробелы остаются как есть — так же, как это делает
    штатный генератор ссылок 2GIS, остальные символы экранируются.

    Args:
        query: Поисковый запрос.

    Returns:
        Закодированный запрос.
    """
    encoded_characters = []
    for char in query:
        char_ord = ord(char.lower())
        # Не экранируем [а-яё ]
        if 1072 <= char_ord <= 1103 or char_ord in (1105, 32):
            encoded_characters.append(char)
        else:
            encoded_characters.append(urllib.parse.quote(char, safe=''))
    return ''.join(encoded_characters)


def open_in_default_app(path: str) -> None:
    """Открыть файл в приложении по умолчанию (например, Excel для .xlsx)."""
    try:
        if sys.platform.startswith('win'):
            os.startfile(path)  # type: ignore[attr-defined]
        elif sys.platform == 'darwin':
            subprocess.Popen(['open', path])
        else:
            subprocess.Popen(['xdg-open', path])
    except Exception as e:
        logger.warning('Не удалось открыть файл автоматически: %s', e)


def load_cities() -> list[dict]:
    """Загрузить список поддерживаемых городов из data/cities.json."""
    cities_path = data_path() / 'cities.json'
    if not cities_path.is_file():
        raise FileNotFoundError(f'Файл {cities_path} не найден')
    with open(cities_path, 'r', encoding='utf-8') as f:
        return json.load(f)


def find_city(city_name: str) -> dict:
    """Найти город по названию (регистронезависимо).

    Args:
        city_name: Название города (например "Москва").

    Returns:
        Запись города из cities.json (name, code, domain, country_code).

    Raises:
        ValueError: Если город не найден.
    """
    city_name_norm = city_name.strip().lower()
    for city in load_cities():
        if city['name'].lower() == city_name_norm:
            return city

    raise ValueError(f'Город "{city_name}" не найден среди поддерживаемых 2GIS городов')


def build_search_url(query: str, city_name: str) -> str:
    """Построить поисковый URL 2GIS по запросу вида бизнеса и городу.

    Args:
        query: Запрос вида бизнеса (например "кафе").
        city_name: Название города (например "Москва").

    Returns:
        Поисковый URL 2GIS.
    """
    city = find_city(city_name)
    base_url = f'https://2gis.{city["domain"]}/{city["code"]}'
    rest_url = f'/search/{url_query_encode(query)}/filters/sort=name'
    return base_url + rest_url


def parse_business_contacts(query: str, city_name: str, output_path: str | None = None,
                            max_records: int = 100, headless: bool = True,
                            chrome_path: str | None = None,
                            ignore_cert_errors: bool = False,
                            load_images: bool = False,
                            delay: int = 0,
                            fmt: str = 'py',
                            fix_viewpoint: bool = True,
                            open_file: bool = False) -> str:
    """Спарсить контакты организаций по запросу вида бизнеса.

    Args:
        query: Запрос вида бизнеса (например "кафе").
        city_name: Название города (например "Москва").
        output_path: Путь до результирующего файла. Если не указан —
            формируется автоматически из запроса, города и формата.
        max_records: Максимальное количество собираемых организаций.
        headless: Запускать браузер в фоновом режиме.
        chrome_path: Явный путь до бинаря Chrome/Chromium. Если не указан —
            определяется автоматически (включая Chromium от Playwright).
        ignore_cert_errors: Игнорировать ошибки TLS-сертификатов
            (для MITM / корпоративных прокси).
        load_images: Загружать карту/стили/изображения. Лечит ошибку API
            "Bound is incorrect" (viewpoint1/viewpoint2), т.к. карточки фирм
            берут координаты из инициализированной карты. Медленнее и
            требует больше памяти.
        delay: Задержка между кликами по организациям в миллисекундах
            (помогает против анти-бот ограничений 2GIS).
        fmt: Формат результата: `xlsx` (таблица Excel), `csv`, `json`
            или `py` (структурированные строки кода).
        fix_viewpoint: Вырезать viewpoint1/viewpoint2 из запросов карточек
            фирм — обход ошибки API 2GIS "Bound is incorrect".
        open_file: Открыть готовый файл в приложении по умолчанию (Excel и т.п.).

    Returns:
        Абсолютный путь до созданного файла с данными организаций.
    """
    if output_path is None:
        slug = f'{query}_{city_name}'.lower().replace(' ', '_')
        output_path = f'{slug}.{fmt}'

    output_path = os.path.abspath(output_path)
    url = build_search_url(query, city_name)

    config = Configuration()
    config.chrome.headless = headless
    config.chrome.ignore_certificate_errors = ignore_cert_errors
    config.chrome.disable_images = not load_images
    config.parser.max_records = max_records
    config.parser.delay_between_clicks = delay
    config.parser.fix_viewpoint = fix_viewpoint

    chrome_path = chrome_path or find_chrome_binary()
    if chrome_path:
        config.chrome.binary_path = chrome_path

    setup_cli_logger(config.log)
    logger.info('Запрос: "%s", город: "%s"', query, city_name)
    logger.info('URL поиска: %s', url)
    logger.info('Chrome: %s', chrome_path or 'автоопределение парсером')
    logger.info('Формат: %s', fmt)
    logger.info('Результат будет сохранён в: %s', output_path)

    runner = CLIRunner([url], output_path, fmt, config)
    runner.start()

    if os.path.isfile(output_path):
        logger.info('Файл сохранён: %s', output_path)
        if open_file:
            logger.info('Открываю файл в приложении по умолчанию...')
            open_in_default_app(output_path)

    return output_path


def main() -> None:
    """Точка входа CLI."""
    arg_parser = argparse.ArgumentParser(
        'parser-2gis-business',
        description='Сбор контактов организаций из 2GIS по запросу вида бизнеса '
                    'с выводом структурированными строками кода.',
    )
    arg_parser.add_argument('query', help='Запрос вида бизнеса (например "кафе", "стоматология")')
    arg_parser.add_argument('-c', '--city', default='Москва', help='Город (по умолчанию: Москва)')
    arg_parser.add_argument('-o', '--output', default=None,
                            help='Путь до результирующего .py файла (по умолчанию: <запрос>_<город>.py)')
    arg_parser.add_argument('-n', '--max-records', type=int, default=100,
                            help='Максимальное количество организаций (по умолчанию: 100)')
    arg_parser.add_argument('-f', '--format', choices=['xlsx', 'csv', 'json', 'py'], default='py',
                            help='Формат результата: xlsx (Excel), csv, json, py (по умолчанию: py)')
    arg_parser.add_argument('--show-browser', action='store_true',
                            help='Показать окно браузера (по умолчанию браузер скрыт)')
    arg_parser.add_argument('--chrome-path', default=None,
                            help='Путь до бинаря Chrome/Chromium (по умолчанию определяется автоматически)')
    arg_parser.add_argument('--ignore-cert-errors', action='store_true',
                            help='Игнорировать ошибки TLS-сертификатов (для MITM / корпоративных прокси)')
    arg_parser.add_argument('--load-images', action='store_true',
                            help='Загружать карту/изображения. Лечит ошибку "Bound is incorrect" '
                                 '(viewpoint1/viewpoint2), но медленнее')
    arg_parser.add_argument('--delay', type=int, default=0,
                            help='Задержка между кликами по организациям, мс (против анти-бота 2GIS)')
    arg_parser.add_argument('--no-fix-viewpoint', dest='fix_viewpoint', action='store_false',
                            help='Не вырезать viewpoint из запросов (по умолчанию вырезается — '
                                 'обход ошибки "Bound is incorrect")')
    arg_parser.add_argument('--open', dest='open_file', action='store_true',
                            help='Открыть готовый файл в приложении по умолчанию (Excel и т.п.)')
    args = arg_parser.parse_args()

    output_path = parse_business_contacts(
        query=args.query,
        city_name=args.city,
        output_path=args.output,
        max_records=args.max_records,
        headless=not args.show_browser,
        chrome_path=args.chrome_path,
        ignore_cert_errors=args.ignore_cert_errors,
        load_images=args.load_images,
        delay=args.delay,
        fmt=args.format,
        fix_viewpoint=args.fix_viewpoint,
        open_file=args.open_file,
    )

    logger.info('Готово. Данные организаций сохранены в %s', output_path)


if __name__ == '__main__':
    main()
