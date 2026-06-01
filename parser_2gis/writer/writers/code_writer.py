from __future__ import annotations

import os
from typing import Any

from ...logger import logger
from .csv_writer import CSVWriter


class CodeWriter(CSVWriter):
    """Writer that outputs organizations as structured Python code lines.

    Каждая организация выводится отдельной структурированной строкой кода —
    экземпляром dataclass `Organization`. Результирующий файл является
    корректным Python-модулем, который можно импортировать:

        from output import ORGANIZATIONS

    Извлечение контактных данных переиспользуется из `CSVWriter`
    (`_extract_raw`), поэтому форматирование телефонов, e-mail, сайтов и
    соц.сетей идентично табличному выводу.
    """

    # Заголовок результирующего модуля с определением dataclass.
    _header = (
        '# -*- coding: utf-8 -*-\n'
        '# Сгенерировано Parser2GIS — структурированные данные организаций из 2GIS.\n'
        '# Каждая запись ниже — это отдельная строка кода с контактами организации.\n'
        'from __future__ import annotations\n'
        '\n'
        'from dataclasses import dataclass, field\n'
        '\n'
        '\n'
        '@dataclass\n'
        'class Organization:\n'
        '    name: str\n'
        '    rubrics: list[str] = field(default_factory=list)\n'
        '    address: str | None = None\n'
        '    city: str | None = None\n'
        '    phones: list[str] = field(default_factory=list)\n'
        '    emails: list[str] = field(default_factory=list)\n'
        '    websites: list[str] = field(default_factory=list)\n'
        '    socials: dict[str, list[str]] = field(default_factory=dict)\n'
        '    point: tuple[float, float] | None = None\n'
        '    url: str | None = None\n'
        '\n'
        '\n'
        'ORGANIZATIONS: list[Organization] = [\n'
    )

    # Типы контактов, которые относятся к соц.сетям / мессенджерам.
    _social_types = (
        'instagram', 'twitter', 'facebook', 'vkontakte',
        'whatsapp', 'viber', 'telegram', 'youtube', 'skype',
    )

    def __enter__(self) -> CodeWriter:
        # Открываем файл (минуя CSV-инициализацию заголовков таблицы).
        self._file = self._open_file(self._file_path, 'w')
        self._file.write(self._header)
        self._wrote_count = 0
        return self

    def __exit__(self, *exc_info) -> None:
        self._file.write(']\n')
        self._file.close()
        # Сознательно НЕ вызываем CSV-постобработку (удаление пустых
        # колонок / дубликатов), она неприменима к Python-коду.

    def _collect_complex(self, row: dict[str, Any], key: str) -> list[str]:
        """Собрать значения вида key_1, key_2, ... в список без пустых."""
        values: list[str] = []
        for n in range(1, self._options.csv.columns_per_entity + 1):
            value = row.get(f'{key}_{n}')
            if value:
                values.append(value)
        return values

    def _build_record(self, row: dict[str, Any]) -> dict[str, Any]:
        """Сгруппировать плоскую CSV-строку в структурированную запись."""
        socials: dict[str, list[str]] = {}
        for social_type in self._social_types:
            values = self._collect_complex(row, social_type)
            if values:
                socials[social_type] = values

        point = None
        if row.get('point_lat') is not None and row.get('point_lon') is not None:
            point = (row['point_lat'], row['point_lon'])

        rubrics: list[str] = []
        if row.get('rubrics'):
            rubrics = [r.strip() for r in row['rubrics'].split(self._options.csv.join_char) if r.strip()]

        return {
            'name': row.get('name'),
            'rubrics': rubrics,
            'address': row.get('address'),
            'city': row.get('city'),
            'phones': self._collect_complex(row, 'phone'),
            'emails': self._collect_complex(row, 'email'),
            'websites': self._collect_complex(row, 'website'),
            'socials': socials,
            'point': point,
            'url': row.get('url'),
        }

    def _format_record(self, record: dict[str, Any]) -> str:
        """Отрендерить запись в виде строки кода `Organization(...)`."""
        parts = [
            f'name={record["name"]!r}',
            f'rubrics={record["rubrics"]!r}',
            f'address={record["address"]!r}',
            f'city={record["city"]!r}',
            f'phones={record["phones"]!r}',
            f'emails={record["emails"]!r}',
            f'websites={record["websites"]!r}',
            f'socials={record["socials"]!r}',
            f'point={record["point"]!r}',
            f'url={record["url"]!r}',
        ]
        return '    Organization(' + ', '.join(parts) + '),'

    def write(self, catalog_doc: Any) -> None:
        """Извлечь данные организации и записать строкой кода.

        Args:
            catalog_doc: Catalog Item API JSON document.
        """
        if not self._check_catalog_doc(catalog_doc):
            return

        row = self._extract_raw(catalog_doc)
        if not row:
            return

        record = self._build_record(row)
        line = self._format_record(record)

        if self._options.verbose:
            logger.info('Парсинг [%d] > %s', self._wrote_count + 1, record['name'])
            # Выводим структурированную строку кода прямо в консоль.
            logger.info(line.strip().rstrip(','))

        self._file.write(line + os.linesep)
        self._wrote_count += 1
