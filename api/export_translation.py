import json
import os
import re
from typing import Any

from fastapi import HTTPException


PERIOD_PATTERN = re.compile(r'^(?:\d{4}(?:-Q\d|-\d{2})?|Q[1-4]\s+\d{4})$')
TECHNICAL_KEYS = {'key', 'kind', 'module', 'source_name'}
MAX_TRANSLATION_STRINGS = 2500
MAX_TRANSLATION_CHARACTERS = 45000


def _add_text(texts: set[str], value: Any) -> None:
    if not isinstance(value, str):
        return
    normalized = value.strip()
    if not normalized or PERIOD_PATTERN.fullmatch(normalized):
        return
    if not any(character.isalpha() for character in normalized):
        return
    texts.add(normalized)


def _add_table_texts(texts: set[str], table: dict) -> None:
    _add_text(texts, table.get('title'))
    columns = table.get('columns', [])
    for column in columns:
        _add_text(texts, column)
    for row in table.get('rows', []):
        for column, value in row.items():
            _add_text(texts, column)
            _add_text(texts, value)


def _add_validation_texts(texts: set[str], value: Any) -> None:
    if isinstance(value, str):
        _add_text(texts, value)
    elif isinstance(value, dict):
        for key, child in value.items():
            if key not in TECHNICAL_KEYS:
                _add_validation_texts(texts, child)
    elif isinstance(value, list):
        for child in value:
            _add_validation_texts(texts, child)


def collect_export_texts(
    module_title: str,
    report: dict,
    module_data: dict,
    ai_answer: str,
) -> list[str]:
    texts: set[str] = set()
    _add_text(texts, module_title)
    _add_text(texts, ai_answer)

    for period in report.get('periods', []):
        _add_text(texts, period.get('label'))
    if report.get('summary'):
        _add_text(texts, 'Показатель')
    for row in report.get('summary', []):
        _add_text(texts, row.get('Показатель'))
        for column, value in row.items():
            if column != 'Показатель':
                _add_text(texts, column)
                _add_text(texts, value)
    for table in report.get('tables', {}).values():
        _add_table_texts(texts, table)
    _add_validation_texts(texts, report.get('validation', {}))

    for section_name in ('assumptions', 'metrics'):
        for key, value in module_data.get(section_name, {}).items():
            _add_text(texts, key)
            _add_text(texts, value)
    _add_text(texts, module_data.get('assessment'))
    for table in module_data.get('tables', []):
        _add_table_texts(texts, table)

    result = sorted(texts)
    total_characters = sum(map(len, result))
    if len(result) > MAX_TRANSLATION_STRINGS or total_characters > MAX_TRANSLATION_CHARACTERS:
        raise HTTPException(
            status_code=413,
            detail='В отчёте слишком много уникальных подписей для перевода за один экспорт.',
        )
    return result


def _translate_value(value: Any, translations: dict[str, str]) -> Any:
    if isinstance(value, str):
        return translations.get(value, value)
    if isinstance(value, list):
        return [_translate_value(item, translations) for item in value]
    if isinstance(value, dict):
        return {
            translations.get(key, key) if isinstance(key, str) else key: _translate_value(child, translations)
            for key, child in value.items()
        }
    return value


def apply_export_translations(
    module_title: str,
    report: dict,
    module_data: dict,
    ai_answer: str,
    translations: dict[str, str],
) -> tuple[str, dict, dict, str]:
    translated_report = dict(report)
    translated_report['periods'] = [
        {**period, 'label': translations.get(period.get('label', ''), period.get('label', ''))}
        for period in report.get('periods', [])
    ]
    translated_report['summary'] = [
        _translate_value(row, translations)
        for row in report.get('summary', [])
    ]
    translated_report['tables'] = {
        table_key: {
            **table,
            'title': translations.get(table.get('title', table_key), table.get('title', table_key)),
            'columns': [translations.get(column, column) for column in table.get('columns', [])],
            'rows': [_translate_value(row, translations) for row in table.get('rows', [])],
        }
        for table_key, table in report.get('tables', {}).items()
    }
    translated_report['validation'] = _translate_value(report.get('validation', {}), translations)

    translated_module_data = dict(module_data)
    for section_name in ('assumptions', 'metrics'):
        translated_module_data[section_name] = _translate_value(
            module_data.get(section_name, {}),
            translations,
        )
    translated_module_data['assessment'] = translations.get(
        module_data.get('assessment', ''),
        module_data.get('assessment', ''),
    )
    translated_module_data['tables'] = [
        {
            **table,
            'title': translations.get(table.get('title', ''), table.get('title', '')),
            'columns': [translations.get(column, column) for column in table.get('columns', [])],
            'rows': [_translate_value(row, translations) for row in table.get('rows', [])],
        }
        for table in module_data.get('tables', [])
    ]

    return (
        translations.get(module_title, module_title),
        translated_report,
        translated_module_data,
        translations.get(ai_answer, ai_answer),
    )


def translate_export_content(
    module_title: str,
    report: dict,
    module_data: dict,
    ai_answer: str,
    language: str,
) -> tuple[str, dict, dict, str]:
    if language not in {'en', 'ru'}:
        raise HTTPException(status_code=422, detail='Неподдерживаемый язык экспорта.')

    texts = collect_export_texts(module_title, report, module_data, ai_answer)
    if language == 'ru':
        texts = [text for text in texts if re.search(r'[a-z]', text)]
    if not texts:
        return module_title, report, module_data, ai_answer

    api_key = os.getenv('GEMINI_API_KEY', '').strip()
    if not api_key:
        language_name = 'английском' if language == 'en' else 'русском'
        raise HTTPException(
            status_code=503,
            detail=f'Для экспорта на {language_name} языке добавьте GEMINI_API_KEY в переменные окружения сервера.',
        )

    translations = {}
    target_language = 'English' if language == 'en' else 'Russian'

    try:
        from google import genai

        client = genai.Client(api_key=api_key)
        for start in range(0, len(texts), 80):
            batch = texts[start:start + 80]
            prompt = (
                f'Translate every string in this JSON array into {target_language}. '
                'The source may contain Russian, English, or mixed-language text. '
                'Return only a JSON array of translated strings in exactly the same order and length. '
                'Preserve company and personal names, standard financial abbreviations, figures, and period identifiers. '
                'Do not add explanations or markdown.\n\n'
                f'{json.dumps(batch, ensure_ascii=False)}'
            )
            response = client.models.generate_content(
                model=os.getenv('GEMINI_MODEL', 'gemini-3.5-flash-lite'),
                contents=prompt,
                config={'response_mime_type': 'application/json'},
            )
            translated_batch = json.loads(response.text or '')
            if not isinstance(translated_batch, list) or len(translated_batch) != len(batch):
                raise ValueError('Переводчик вернул неверное число строк.')
            if not all(isinstance(item, str) for item in translated_batch):
                raise ValueError('Переводчик вернул некорректный результат.')
            translations.update(zip(batch, translated_batch))
    except Exception as error:
        raise HTTPException(
            status_code=502,
            detail='Не удалось перевести подписи экспортируемого файла через Gemini.',
        ) from error

    return apply_export_translations(module_title, report, module_data, ai_answer, translations)
