import os
from tempfile import TemporaryDirectory

from parser_2gis.business import build_search_url, url_query_encode
from parser_2gis.config import Configuration
from parser_2gis.writer import CodeWriter, get_writer


def make_catalog_doc():
    """Минимальный валидный Catalog Item API документ для одной организации."""
    return {
        'meta': {'code': 200},
        'result': {'items': [{
            'id': '123_abc',
            'locale': 'ru_RU',
            'type': 'branch',
            'name_ex': {'primary': 'Солнышко', 'extension': 'кафе'},
            'address_name': 'Тверская, 1',
            'adm_div': [{'type': 'city', 'name': 'Москва'}],
            'point': {'lat': 55.7, 'lon': 37.6},
            'rubrics': [
                {'id': '1', 'kind': 'primary', 'name': 'Кафе', 'short_id': 10},
                {'id': '2', 'kind': 'additional', 'name': 'Кофейня', 'short_id': 11},
            ],
            'contact_groups': [{'contacts': [
                {'type': 'phone', 'value': '+74951234567', 'text': '+7 495 123-45-67'},
                {'type': 'email', 'value': 'info@solnyshko.ru'},
                {'type': 'website', 'value': 'solnyshko.ru', 'url': 'http://solnyshko.ru'},
                {'type': 'instagram', 'value': 'ig', 'url': 'https://instagram.com/solnyshko'},
            ]}],
        }]},
    }


def test_code_writer_produces_importable_module():
    """CodeWriter создаёт корректный импортируемый Python-модуль."""
    config = Configuration()
    config.writer.verbose = False

    with TemporaryDirectory() as tmpdir:
        out_path = os.path.join(tmpdir, 'output.py')
        with get_writer(out_path, 'py', config.writer) as writer:
            assert isinstance(writer, CodeWriter)
            writer.write(make_catalog_doc())
            writer.write(make_catalog_doc())

        with open(out_path, 'r', encoding='utf-8-sig') as f:
            content = f.read()

    namespace = {}
    exec(compile(content, 'output.py', 'exec'), namespace)
    organizations = namespace['ORGANIZATIONS']

    assert len(organizations) == 2
    org = organizations[0]
    assert org.name == 'Солнышко'
    assert org.rubrics == ['Кафе', 'Кофейня']
    assert org.address == 'Тверская, 1'
    assert org.city == 'Москва'
    assert org.phones == ['84951234567']
    assert org.emails == ['info@solnyshko.ru']
    assert org.websites == ['http://solnyshko.ru']
    assert org.socials == {'instagram': ['https://instagram.com/solnyshko']}
    assert org.point == (55.7, 37.6)
    assert org.url == 'https://2gis.com/firm/123'


def test_build_search_url():
    """URL поиска строится из запроса вида бизнеса и города."""
    url = build_search_url('кафе', 'Москва')
    assert url == 'https://2gis.ru/moscow/search/кафе/filters/sort=name'


def test_url_query_encode_keeps_cyrillic_escapes_rest():
    assert url_query_encode('кафе') == 'кафе'
    assert url_query_encode('кафе & бар') == 'кафе %26 бар'
