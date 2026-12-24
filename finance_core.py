import ast
import io
import json
import operator
import re
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

import openpyxl
import pandas as pd
from openpyxl.utils.cell import range_boundaries


YEAR_PATTERN = re.compile(r'(?<!\d)(?:18|19|20|21)\d{2}(?!\d)')
QUARTER_PATTERN = re.compile(
    r'(?:(?P<year>(?:18|19|20|21)\d{2})\s*[-/ ]?\s*(?:q|кв(?:артал)?\.?)\s*(?P<quarter>[1-4])'
    r'|(?:q|кв(?:артал)?\.?)\s*(?P<quarter_before>[1-4])\s*[-/, ]*\s*(?P<year_after>(?:18|19|20|21)\d{2}))',
    re.IGNORECASE,
)
YEAR_MONTH_PATTERN = re.compile(r'(?<!\d)((?:18|19|20|21)\d{2})[-/.](0?[1-9]|1[0-2])(?:[-/.]\d{1,2})?(?!\d)')
MONTH_YEAR_PATTERN = re.compile(r'(?<!\d)(0?[1-9]|1[0-2])[-/.]((?:18|19|20|21)\d{2})(?!\d)')
YEAR_MONTH_DAY_PATTERN = re.compile(r'(?<!\d)((?:18|19|20|21)\d{2})[-/.](\d{1,2})[-/.](\d{1,2})(?!\d)')
DAY_MONTH_YEAR_PATTERN = re.compile(r'(?<!\d)(\d{1,2})[./-](\d{1,2})[./-]((?:18|19|20|21)\d{2})(?!\d)')
MONTH_NAMES = {
    1: ('jan', 'january', 'янв', 'январь', 'января'),
    2: ('feb', 'february', 'фев', 'февраль', 'февраля'),
    3: ('mar', 'march', 'мар', 'март', 'марта'),
    4: ('apr', 'april', 'апр', 'апрель', 'апреля'),
    5: ('may', 'май', 'мая'),
    6: ('jun', 'june', 'июн', 'июнь', 'июня'),
    7: ('jul', 'july', 'июл', 'июль', 'июля'),
    8: ('aug', 'august', 'авг', 'август', 'августа'),
    9: ('sep', 'sept', 'september', 'сен', 'сентябрь', 'сентября'),
    10: ('oct', 'october', 'окт', 'октябрь', 'октября'),
    11: ('nov', 'november', 'ноя', 'ноябрь', 'ноября'),
    12: ('dec', 'december', 'дек', 'декабрь', 'декабря'),
}
MONTH_LABELS_RU = ('Январь', 'Февраль', 'Март', 'Апрель', 'Май', 'Июнь', 'Июль', 'Август', 'Сентябрь', 'Октябрь', 'Ноябрь', 'Декабрь')
CATEGORY_ALIASES = {
    'pnl': (
        'опиу', 'отчет о прибылях', 'отчёт о прибылях', 'доходы и расходы',
        'profit and loss', 'income statement', 'statement of profit', 'profit or loss',
    ),
    'balance': (
        'баланс', 'balance sheet', 'statement of financial position', 'financial position',
    ),
    'cashflow': (
        'оддс', 'движение денежных средств', 'cash flow', 'cashflow', 'statement of cash',
    ),
    'kpi': ('kpi', 'мост', 'bridge', 'сверка опиу'),
}
LABEL_GROUPS = (
    ('выручка от реализации', 'выручка', 'revenue', 'sales', 'turnover'),
    ('себестоимость реализованной', 'себестоимость', 'cost of goods sold', 'cost of sales', 'cogs'),
    ('коммерческие расходы', 'selling expenses', 'selling and distribution expenses', 'distribution expenses'),
    ('административные расходы', 'administrative expenses', 'general and administrative expenses', 'g&a'),
    ('амортизация основных средств', 'накопленная амортизация', 'depreciation and amortization', 'depreciation', 'accumulated depreciation', 'd&a'),
    ('процентные доходы', 'interest income', 'finance income'),
    ('процентные расходы', 'interest expense', 'finance costs', 'borrowing costs'),
    ('курсовые разницы', 'foreign exchange', 'exchange differences'),
    ('дебиторская задолженность', 'accounts receivable', 'trade receivables', 'receivables'),
    ('товарно-материальные запасы', 'товарные запасы', 'inventories', 'inventory', 'stock'),
    ('авансы выданные', 'advances paid', 'prepayments'),
    ('кредиторская задолженность', 'accounts payable', 'trade payables', 'payables'),
    ('задолженность по налогам', 'tax payable', 'taxes payable'),
    ('авансы полученные', 'advances received', 'customer advances'),
    ('отложенные налоговые обязательства', 'deferred tax liabilities'),
    ('основные средства и нма (первоначальная', 'property plant and equipment', 'fixed assets', 'ppe'),
    ('долгосрочные финансовые вложения', 'long-term financial investments', 'long term investments'),
    ('уставный капитал', 'share capital', 'authorized capital'),
    ('резервный капитал', 'reserve capital', 'capital reserves'),
    ('нераспределенная прибыль', 'retained earnings'),
    ('долгосрочные банковские займы', 'long-term borrowings', 'long-term loans', 'long term debt'),
    ('краткосрочные займы', 'short-term borrowings', 'short-term loans', 'short term debt'),
    ('денежные средства', 'cash and cash equivalents', 'cash equivalents', 'cash'),
    ('поступления от привлечения', 'proceeds from borrowings', 'proceeds from loans'),
    ('дивиденды, выплаченные', 'dividends paid'),
)


def _period_for_value(value, peer_columns=None) -> str | None:
    text = str(value).strip().casefold()
    date_parts = _parse_full_date(text)
    if date_parts:
        year, month, day = date_parts
        if month == 12 and day >= 28:
            peer_quarter_months = {
                peer_date[1]
                for peer_column in (peer_columns if peer_columns is not None else ())
                if (peer_date := _parse_full_date(str(peer_column)))
                and peer_date[0] == year
                and peer_date[1] in (3, 6, 9)
                and peer_date[2] >= 28
            }
            return f'{year}-Q4' if peer_quarter_months else str(year)
        if month in (3, 6, 9) and day >= 28:
            return f'{year}-Q{month // 3}'
        return f'{year}-{month:02d}'

    quarter_match = QUARTER_PATTERN.search(text)
    if quarter_match:
        year = quarter_match.group('year') or quarter_match.group('year_after')
        quarter = quarter_match.group('quarter') or quarter_match.group('quarter_before')
        return f'{year}-Q{quarter}'

    year_month_match = YEAR_MONTH_PATTERN.search(text)
    if year_month_match:
        return f'{year_month_match.group(1)}-{int(year_month_match.group(2)):02d}'

    month_year_match = MONTH_YEAR_PATTERN.search(text)
    if month_year_match:
        return f'{month_year_match.group(2)}-{int(month_year_match.group(1)):02d}'

    year_match = YEAR_PATTERN.search(text)
    if not year_match:
        return None
    year = year_match.group()
    normalized_text = re.sub(r'[.,]', ' ', text)
    for month, aliases in MONTH_NAMES.items():
        for alias in aliases:
            if re.search(rf'(?<![a-zа-я]){re.escape(alias)}(?![a-zа-я])', normalized_text):
                return f'{year}-{month:02d}'
    return year


def _parse_full_date(value: str) -> tuple[int, int, int] | None:
    iso_match = YEAR_MONTH_DAY_PATTERN.search(value)
    if iso_match:
        year, month, day = map(int, iso_match.groups())
    else:
        date_match = DAY_MONTH_YEAR_PATTERN.search(value)
        if not date_match:
            return None
        first, second, year = map(int, date_match.groups())
        if first > 12:
            day, month = first, second
        elif second > 12:
            month, day = first, second
        else:
            day, month = first, second
    try:
        date(year, month, day)
    except ValueError:
        return None
    return year, month, day


def _period_sort_key(period: str) -> tuple[int, int, int]:
    if '-Q' in period:
        year, quarter = period.split('-Q', 1)
        return int(year), (int(quarter) - 1) * 3 + 1, 1
    if '-' in period:
        year, month = period.split('-', 1)
        return int(year), int(month), 2
    return int(period), 0, 0


def period_kind(period: str) -> str:
    if '-Q' in period:
        return 'quarter'
    if '-' in period:
        return 'month'
    return 'year'


def format_period(period: str) -> str:
    if '-Q' in period:
        year, quarter = period.split('-Q', 1)
        return f'Кв. {quarter} / {year}'
    if '-' in period:
        year, month = period.split('-', 1)
        return f'{MONTH_LABELS_RU[int(month) - 1]} {year}'
    return period


def get_periods(frame: pd.DataFrame) -> list[str]:
    periods = {
        period
        for column in frame.columns
        if (period := _period_for_value(column, frame.columns)) is not None
    }
    return sorted(periods, key=_period_sort_key)


def get_periods_for_column(column, peer_columns=None) -> set[str]:
    period = _period_for_value(column, peer_columns)
    return {period} if period else set()


def get_years(frame: pd.DataFrame) -> list[str]:
    return get_periods(frame)


def get_years_for_column(column, peer_columns=None) -> set[str]:
    return get_periods_for_column(column, peer_columns)


def _expanded_keywords(keywords: list[str]) -> list[str]:
    expanded = list(keywords)
    requested = [keyword.casefold() for keyword in keywords]
    for group in LABEL_GROUPS:
        normalized_group = [label.casefold() for label in group]
        if any(keyword in normalized_group for keyword in requested):
            expanded.extend(group)
    return list(dict.fromkeys(expanded))


def _find_header_index(rows: list[tuple]) -> int:
    candidates = []
    transaction_header_terms = (
        'дата', 'date', 'сумм', 'amount', 'поступлен', 'приход', 'выплат',
        'расход', 'списан', 'назначен', 'контрагент', 'получател', 'поставщик',
        'платеж', 'payment', 'direction', 'направлен', 'дебет', 'кредит',
        'статус', 'status', 'тип', 'type',
    )
    transaction_headers = []
    for index, row in enumerate(rows[:30]):
        populated = [cell for cell in row if cell is not None and str(cell).strip()]
        if len(populated) < 2:
            continue
        normalized = [str(cell).casefold().replace('ё', 'е') for cell in populated]
        header_score = sum(any(term in cell for term in transaction_header_terms) for cell in normalized)
        if header_score >= 2:
            transaction_headers.append((index, header_score, len(populated)))
        periods = {period for cell in populated if (period := _period_for_value(cell))}
        candidates.append((index, len(periods), len(populated)))

    if transaction_headers:
        return max(transaction_headers, key=lambda candidate: (candidate[1], candidate[2], -candidate[0]))[0]

    period_candidates = [candidate for candidate in candidates if candidate[1]]
    if period_candidates:
        return max(period_candidates, key=lambda candidate: (candidate[1], candidate[2], -candidate[0]))[0]
    if candidates:
        return max(candidates, key=lambda candidate: (candidate[2], -candidate[0]))[0]
    return 0


def _unique_headers(row: tuple, preceding_rows: list[tuple]) -> list[str]:
    headers = []
    counts = {}
    for column_index, value in enumerate(row):
        if value is None or str(value).strip() == '':
            for previous_row in reversed(preceding_rows[-2:]):
                if column_index < len(previous_row) and previous_row[column_index] is not None:
                    value = previous_row[column_index]
                    break
        label = f'Колонка_{column_index + 1}' if value is None or str(value).strip() == '' else str(value).strip()
        counts[label] = counts.get(label, 0) + 1
        headers.append(label if counts[label] == 1 else f'{label}_{counts[label]}')
    return headers


def _extract_company_name(sheet_rows: dict[str, list[tuple]]) -> str | None:
    labels = (
        'наименование организации',
        'наименование компании',
        'название организации',
        'название компании',
        'company name',
        'organization name',
        'organisation name',
        'legal entity',
        'организация',
        'компания',
        'company',
        'organization',
        'organisation',
    )
    normalized_labels = {
        re.sub(r'[^a-zа-я0-9]+', ' ', label.casefold()).strip(): label
        for label in labels
    }

    legal_entity_pattern = re.compile(
        r'\b(?P<form>ТОО|ООО|АО|ИП|LLP|LLC|JSC|PJSC|LTD|INC)\s*[«"“]'
        r'(?P<name>[^»"”]+)[»"”]',
        re.IGNORECASE,
    )

    for rows in sheet_rows.values():
        header_index = _find_header_index(rows)
        for row in rows[:header_index]:
            for index, cell in enumerate(row):
                if cell is None:
                    continue
                text = str(cell).strip()
                normalized = re.sub(r'[^a-zа-я0-9]+', ' ', text.casefold()).strip()
                for label in normalized_labels:
                    if normalized == label:
                        value = next(
                            (
                                str(candidate).strip()
                                for candidate in row[index + 1:]
                                if candidate is not None and str(candidate).strip()
                            ),
                            '',
                        )
                        if value:
                            return value

                    prefix = re.match(
                        rf'^\s*{re.escape(label)}\s*[:\-–]\s*(.+?)\s*$',
                        text,
                        re.IGNORECASE,
                    )
                    if prefix:
                        return prefix.group(1).strip()

                legal_entity = legal_entity_pattern.search(text)
                if legal_entity:
                    form = legal_entity.group('form').upper()
                    name = legal_entity.group('name').strip()
                    return f'{form} «{name}»'

    return None


def _classify_sheet(sheet_name: str, frame: pd.DataFrame) -> str:
    normalized_name = sheet_name.casefold()
    if 'сверка' in normalized_name and ('опиу' in normalized_name or 'оддс' in normalized_name):
        return 'kpi'

    for category, aliases in CATEGORY_ALIASES.items():
        if any(alias.casefold() in normalized_name for alias in aliases):
            return category

    sample = ' '.join(frame.iloc[:, 0].dropna().astype(str).head(40).tolist()) if frame.shape[1] else ''
    for category, aliases in CATEGORY_ALIASES.items():
        if category != 'kpi' and not get_periods(frame):
            continue
        if any(alias.casefold() in sample.casefold() for alias in aliases):
            return category
    return f'sheet:{sheet_name}'


def _recalculate_missing_formula_values(formula_workbook, value_workbook, sheet_rows):
    reference_pattern = re.compile(
        r"(?:'((?:[^']|'')+)'|([A-Za-z_][A-Za-z0-9_ ]*))!"
        r"(\$?[A-Za-z]{1,3}\$?\d+)(?::(\$?[A-Za-z]{1,3}\$?\d+))?"
        r"|(\$?[A-Za-z]{1,3}\$?\d+)(?::(\$?[A-Za-z]{1,3}\$?\d+))?"
    )
    calculated = {}
    evaluating = set()

    def as_decimal(value):
        if value is None:
            return Decimal(0)
        if isinstance(value, bool):
            return Decimal(int(value))
        if isinstance(value, (int, float, Decimal)):
            return Decimal(str(value))
        raise ValueError('Formula reference is not numeric.')

    def resolve_cell(sheet_name, coordinate):
        cached_value = value_workbook[sheet_name][coordinate].value
        if cached_value is not None:
            return cached_value
        formula_cell = formula_workbook[sheet_name][coordinate]
        if formula_cell.data_type != 'f':
            return None
        result = evaluate_cell(sheet_name, coordinate)
        if result is None:
            raise ValueError('Referenced formula cannot be recalculated.')
        return result

    def evaluate_cell(sheet_name, coordinate):
        key = (sheet_name, coordinate)
        if key in calculated:
            return calculated[key]
        if key in evaluating:
            raise ValueError('Circular formula reference.')
        evaluating.add(key)
        try:
            formula = formula_workbook[sheet_name][coordinate].value
            result = evaluate_expression(sheet_name, formula[1:])
        except (ArithmeticError, InvalidOperation, KeyError, SyntaxError, TypeError, ValueError):
            result = None
        finally:
            evaluating.remove(key)
        calculated[key] = result
        return result

    def evaluate_expression(sheet_name, formula):
        references = {}

        def replace_reference(match):
            if match.group(3):
                reference_sheet = (match.group(1) or match.group(2)).replace("''", "'")
                start = match.group(3)
                end = match.group(4)
            else:
                reference_sheet = sheet_name
                start = match.group(5)
                end = match.group(6)
            token = f'_CELL_{len(references)}'
            references[token] = (reference_sheet, start.replace('$', ''), end.replace('$', '') if end else None)
            return token

        expression = reference_pattern.sub(replace_reference, formula).replace('^', '**')
        tree = ast.parse(expression, mode='eval')

        def evaluate_node(node):
            if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
                return Decimal(str(node.value))
            if isinstance(node, ast.Name) and node.id in references:
                reference_sheet, start, end = references[node.id]
                if end is None:
                    return resolve_cell(reference_sheet, start)
                min_column, min_row, max_column, max_row = range_boundaries(f'{start}:{end}')
                worksheet = formula_workbook[reference_sheet]
                return [
                    resolve_cell(reference_sheet, worksheet.cell(row, column).coordinate)
                    for row in range(min_row, max_row + 1)
                    for column in range(min_column, max_column + 1)
                ]
            if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
                value = as_decimal(evaluate_node(node.operand))
                return value if isinstance(node.op, ast.UAdd) else -value
            if isinstance(node, ast.BinOp):
                operations = {
                    ast.Add: operator.add,
                    ast.Sub: operator.sub,
                    ast.Mult: operator.mul,
                    ast.Div: operator.truediv,
                    ast.Pow: operator.pow,
                }
                operation = operations.get(type(node.op))
                if operation is None:
                    raise ValueError('Unsupported formula operator.')
                return operation(as_decimal(evaluate_node(node.left)), as_decimal(evaluate_node(node.right)))
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and not node.keywords:
                function = node.func.id.upper()
                arguments = [evaluate_node(argument) for argument in node.args]
                if function == 'SUM':
                    values = []
                    for argument in arguments:
                        values.extend(argument if isinstance(argument, list) else [argument])
                    return sum((as_decimal(value) for value in values if value is not None), Decimal(0))
                if function == 'ROUND' and len(arguments) == 2:
                    digits = int(as_decimal(arguments[1]))
                    quantum = Decimal('1').scaleb(-digits)
                    return as_decimal(arguments[0]).quantize(quantum, rounding=ROUND_HALF_UP)
            raise ValueError('Unsupported formula expression.')

        return float(as_decimal(evaluate_node(tree.body)))

    missing_by_sheet = {}
    for sheet_name in formula_workbook.sheetnames:
        formula_sheet = formula_workbook[sheet_name]
        value_sheet = value_workbook[sheet_name]
        missing_cells = []
        for row_index, (formula_row, value_row) in enumerate(zip(formula_sheet.iter_rows(), value_sheet.iter_rows())):
            for column_index, (formula_cell, value_cell) in enumerate(zip(formula_row, value_row)):
                if formula_cell.data_type != 'f' or value_cell.value is not None:
                    continue
                result = evaluate_cell(sheet_name, formula_cell.coordinate)
                if result is None:
                    missing_cells.append((row_index, column_index))
                else:
                    sheet_rows[sheet_name][row_index][column_index] = result
        missing_by_sheet[sheet_name] = missing_cells
    return missing_by_sheet


def read_excel_sheets(file_bytes: bytes, file_name: str = '') -> dict[str, pd.DataFrame]:
    is_legacy_excel = file_name.lower().endswith('.xls')
    if is_legacy_excel:
        excel_file = pd.ExcelFile(io.BytesIO(file_bytes), engine='xlrd')
        sheet_rows = {
            sheet_name: [
                tuple(None if pd.isna(value) else value for value in row)
                for row in excel_file.parse(sheet_name, header=None, dtype=object).itertuples(index=False, name=None)
            ]
            for sheet_name in excel_file.sheet_names
        }
        excel_file.close()
        formula_cache_missing_by_sheet = {}
    else:
        formula_workbook = openpyxl.load_workbook(io.BytesIO(file_bytes), data_only=False)
        workbook = openpyxl.load_workbook(io.BytesIO(file_bytes), data_only=True)
        sheet_rows = {
            sheet_name: [list(row) for row in workbook[sheet_name].iter_rows(values_only=True)]
            for sheet_name in workbook.sheetnames
        }
        formula_cache_missing_by_sheet = _recalculate_missing_formula_values(
            formula_workbook,
            workbook,
            sheet_rows,
        )
        workbook.close()
        formula_workbook.close()

    sheet_rows = {sheet_name: [list(row) for row in rows] for sheet_name, rows in sheet_rows.items()}

    company_name = _extract_company_name(sheet_rows)
    sheets = {}
    for sheet_name, rows in sheet_rows.items():
        if not rows:
            continue

        header_index = _find_header_index(rows)
        headers = _unique_headers(rows[header_index], rows[:header_index])
        frame = pd.DataFrame(rows[header_index + 1:], columns=headers)
        frame = frame.dropna(how='all', axis=0)
        populated_columns = frame.notna().any(axis=0)
        period_columns = pd.Series(
            [_period_for_value(column, headers) is not None for column in frame.columns],
            index=frame.columns,
        )
        frame = frame.loc[:, populated_columns | period_columns]
        if frame.empty or frame.shape[1] == 0:
            continue

        formula_cache_missing = []
        missing_cells = set(formula_cache_missing_by_sheet.get(sheet_name, ()))
        for frame_row_index, row in frame.iterrows():
            source_row_index = header_index + 1 + int(frame_row_index)
            label = row.iloc[0]
            if label is None or not str(label).strip():
                continue
            for column_index, header in enumerate(headers):
                period = _period_for_value(header, headers)
                if period and (source_row_index, column_index) in missing_cells:
                    formula_cache_missing.append({
                        'period': period,
                        'article': str(label),
                    })

        table_name = _classify_sheet(sheet_name, frame)
        if table_name in sheets:
            table_name = f'sheet:{sheet_name}'
        frame.attrs['sheet_name'] = sheet_name
        frame.attrs['formula_cache_missing'] = formula_cache_missing
        if company_name:
            frame.attrs['company_name'] = company_name
        sheets[table_name] = frame

    return sheets


LINE_TAG_ALIASES = {
    'revenue': ('Выручка от реализации', 'Revenue', 'Sales'),
    'cogs': ('Себестоимость реализованной', 'Cost of goods sold', 'Cost of sales', 'COGS'),
    'gross_profit': ('Валовая прибыль', 'Gross profit'),
    'ebitda': ('EBITDA',),
    'depreciation': ('Амортизация основных средств', 'Depreciation and amortization', 'Depreciation'),
    'ebit': ('Операционная прибыль (EBIT)', 'Operating profit (EBIT)', 'EBIT'),
    'net_income': ('Чистая прибыль', 'Net income', 'Net profit'),
    'cash': ('Денежные средства', 'Cash and cash equivalents', 'Cash'),
    'receivables': ('Дебиторская задолженность', 'Accounts receivable', 'Trade receivables', 'Receivables'),
    'inventory': ('Товарно-материальные запасы', 'Товарные запасы', 'Inventories', 'Inventory'),
    'payables': ('Кредиторская задолженность', 'Accounts payable', 'Trade payables', 'Payables'),
    'equity': ('Итого собственный капитал', 'Total equity'),
    'total_assets': ('Итого активы', 'Total assets'),
    'interest_expense': ('Процентные расходы', 'Interest expense', 'Finance costs', 'Borrowing costs'),
}


def apply_line_mapping(sheets: dict[str, pd.DataFrame], mapping: dict[str, str]) -> dict[str, pd.DataFrame]:
    if not mapping:
        return sheets

    normalized_mapping = {
        str(source).strip().casefold(): str(tag).strip().casefold()
        for source, tag in mapping.items()
        if source is not None and tag
    }
    mapped_sheets = {}
    for sheet_name, frame in sheets.items():
        mapped = frame.copy()
        if mapped.empty or not len(mapped.columns):
            mapped_sheets[sheet_name] = mapped
            continue
        label_column = mapped.columns[0]
        for row_index, label in mapped[label_column].items():
            tag = normalized_mapping.get(str(label).strip().casefold())
            if tag not in LINE_TAG_ALIASES:
                continue
            mapped.at[row_index, label_column] = LINE_TAG_ALIASES[tag][0]
        mapped_sheets[sheet_name] = mapped
    return mapped_sheets


def clean_num(value) -> float:
    number = _validation_number(value)
    return number if number is not None else 0.0


def _validation_number(value) -> float | None:
    if value is None or pd.isna(value):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().replace('\xa0', '').replace(' ', '').replace('%', '')
    if text in {'', '-', '—', '–'}:
        return 0.0
    is_negative = text.startswith('(') and text.endswith(')')
    if is_negative:
        text = text[1:-1]
    if ',' in text and '.' in text:
        decimal_separator = ',' if text.rfind(',') > text.rfind('.') else '.'
        thousands_separator = '.' if decimal_separator == ',' else ','
        text = text.replace(thousands_separator, '').replace(decimal_separator, '.')
    else:
        text = text.replace(',', '.')
    try:
        number = float(text)
    except ValueError:
        return None
    return -number if is_negative else number


def _normalized_label(value) -> str:
    return re.sub(r'[^a-zа-я0-9]+', ' ', str(value).casefold()).strip()


def _validation_line(frame: pd.DataFrame, period: str, aliases: tuple[str, ...]):
    if frame.empty or not len(frame.columns):
        return None
    period_columns = [
        column for column in frame.columns
        if period in get_periods_for_column(column, frame.columns)
    ]
    if not period_columns:
        return None
    labels = frame.iloc[:, 0].astype(str).map(_normalized_label)
    normalized_aliases = [_normalized_label(alias) for alias in aliases]
    for alias in normalized_aliases:
        for row_index in frame.index[labels == alias]:
            value = _validation_number(frame.at[row_index, period_columns[0]])
            if value is not None:
                return str(frame.at[row_index, frame.columns[0]]), value
    for alias in normalized_aliases:
        pattern = rf'(?<!\w){re.escape(alias)}(?!\w)'
        matches = frame.index[labels.str.contains(pattern, regex=True)]
        for row_index in matches:
            value = _validation_number(frame.at[row_index, period_columns[0]])
            if value is not None:
                return str(frame.at[row_index, frame.columns[0]]), value
    return None


def _reported_value(frame: pd.DataFrame, period: str, aliases: tuple[str, ...]) -> float | None:
    result = _validation_line(frame, period, aliases)
    return result[1] if result else None


def validate_financial_statements(sheets: dict[str, pd.DataFrame]) -> dict:
    pnl = sheets.get('pnl', pd.DataFrame())
    balance = sheets.get('balance', pd.DataFrame())
    cashflow = sheets.get('cashflow', pd.DataFrame())
    issues = []
    checked = set()
    checked_by_period = {}
    period_checks = 0
    period_relationships = (
        'Валовая прибыль = выручка - себестоимость',
        'EBITDA = валовая прибыль - коммерческие и административные расходы',
        'EBIT = EBITDA - амортизация',
        'Чистая прибыль ОПиУ = чистая прибыль ОДДС',
        'Амортизация ОПиУ = амортизация в ОДДС',
        'Чистое изменение денег = OCF + ICF + финансовый поток',
        'Деньги на конец = деньги на начало + чистое изменение',
        'Деньги на конец ОДДС = деньги в балансе',
        'Активы = капитал + обязательства',
    )
    retained_earnings_relation = 'Нераспределенная прибыль = прошлый остаток + прибыль - дивиденды - изменение резерва'
    periods = sorted(
        {period for frame in (pnl, balance, cashflow) for period in get_periods(frame)},
        key=_period_sort_key,
    )
    pnl_periods = set(get_periods(pnl))
    balance_periods = sorted(get_periods(balance), key=_period_sort_key)
    cashflow_periods = set(get_periods(cashflow))

    for sheet_key, frame in [('pnl', pnl), ('balance', balance), ('cashflow', cashflow)]:
        if frame.empty or not len(frame.columns):
            continue
        label_column = frame.columns[0]
        for row_index, label in frame[label_column].items():
            if label is None or not str(label).strip() or _normalized_label(label) in {'none', 'nan'}:
                continue
            for column in frame.columns:
                period_set = get_periods_for_column(column, frame.columns)
                if not period_set:
                    continue
                raw_value = frame.at[row_index, column]
                if raw_value is None or pd.isna(raw_value) or not str(raw_value).strip():
                    continue
                if _validation_number(raw_value) is None:
                    period = sorted(period_set, key=_period_sort_key)[0]
                    issues.append({
                        'period': period,
                        'relation': 'Некорректное числовое значение',
                        'articles': [str(label)],
                        'message': f"За {format_period(period)}, лист «{frame.attrs.get('sheet_name', sheet_key)}», статья «{label}»: «{raw_value}» не является числом.",
                    })

        formula_groups = {}
        for missing_formula in frame.attrs.get('formula_cache_missing', ()):
            key = missing_formula['period']
            formula_groups.setdefault(key, set()).add(missing_formula['article'])
        for period, articles in formula_groups.items():
            article_list = sorted(articles)
            issues.append({
                'period': period,
                'relation': 'Формулы Excel без сохраненного результата',
                'articles': article_list,
                'message': f"За {format_period(period)}, лист «{frame.attrs.get('sheet_name', sheet_key)}» содержит формулы без сохраненных результатов в статьях: {', '.join(article_list)}. Пересчитайте формулы и сохраните книгу в Excel.",
            })

    def line(frame, period, aliases):
        result = _validation_line(frame, period, aliases)
        return result[1] if result else None

    def compare(period, relation, articles, values, expected, actual):
        nonlocal period_checks
        if any(value is None for value in values):
            return
        checked.add(relation)
        checked_by_period.setdefault(period, set()).add(relation)
        period_checks += 1
        tolerance = max(1.0, max(abs(value) for value in values) * 0.001)
        difference = actual - expected
        if abs(difference) > tolerance:
            issues.append({
                'period': period,
                'relation': relation,
                'articles': articles,
                'difference': round(difference, 2),
                'message': f'{relation} за {format_period(period)}: расхождение {difference:,.2f}. Проверьте статьи: {", ".join(articles)}.',
            })

    for period in periods:
        revenue = line(pnl, period, ('Итого выручка и доходы', 'Total revenue and income', 'Выручка', 'Revenue', 'Sales'))
        cogs = line(pnl, period, ('Себестоимость', 'Cost of goods sold', 'Cost of sales', 'COGS'))
        gross = line(pnl, period, ('Валовая прибыль', 'Gross profit'))
        ebitda = line(pnl, period, ('EBITDA',))
        selling = line(pnl, period, ('Коммерческие расходы', 'Selling expenses'))
        administrative = line(pnl, period, ('Административные расходы', 'Administrative expenses'))
        operating_expenses = line(pnl, period, ('Итого операционные расходы', 'Total operating expenses'))
        depreciation = line(pnl, period, ('Амортизация основных средств', 'Depreciation and amortization', 'Depreciation'))
        ebit = line(pnl, period, ('Операционная прибыль (EBIT)', 'Operating profit (EBIT)', 'EBIT'))
        net_income = line(pnl, period, ('Чистая прибыль', 'Net income', 'Net profit'))
        cf_net_income = line(cashflow, period, ('Чистая прибыль отчетного периода', 'Net income for the period', 'Net income'))
        cf_depreciation = line(cashflow, period, ('(+) Амортизация', 'Depreciation add-back', 'Depreciation'))
        ocf = line(cashflow, period, ('Чистый денежный поток от операционной деятельности', 'Операционный денежный поток (OCF)', 'Net cash from operating activities', 'Operating cash flow'))
        icf = line(cashflow, period, ('Чистый денежный поток от инвестиционной деятельности', 'Net cash from investing activities', 'Investing cash flow'))
        financing_cf = line(cashflow, period, ('Чистый денежный поток от финансовой деятельности', 'Net cash from financing activities', 'Financing cash flow'))
        net_cf = line(cashflow, period, ('Чистое изменение денежных средств', 'Net change in cash', 'Net cash flow'))
        opening_cash = line(cashflow, period, ('Остаток денежных средств на начало', 'Cash at beginning of period', 'Opening cash'))
        closing_cash = line(cashflow, period, ('Остаток денежных средств на конец', 'Cash at end of period', 'Closing cash'))
        balance_cash = line(balance, period, ('Денежные средства', 'Cash and cash equivalents', 'Cash'))
        retained_earnings = line(balance, period, ('Нераспределенная прибыль', 'Retained earnings'))
        total_assets = line(balance, period, ('Баланс (итого активы)', 'Итого активы', 'Total assets'))
        total_passives = line(balance, period, ('Баланс (итого пассивы)', 'Итого пассивы', 'Баланс (итого капитал и обязательства)', 'Баланс (итого капитал', 'Итого капитал и обязательства', 'Total equity and liabilities'))
        equity = line(balance, period, ('Итого собственный капитал', 'Total equity'))
        total_liabilities = line(balance, period, ('Итого обязательства', 'Total liabilities'))
        dividends = line(cashflow, period, ('Дивиденды, выплаченные', 'Dividends paid'))

        compare(period, 'Валовая прибыль = выручка - себестоимость', ['Выручка', 'Себестоимость', 'Валовая прибыль'], [revenue, cogs, gross], revenue - abs(cogs) if revenue is not None and cogs is not None else 0, gross or 0)
        if operating_expenses is not None and (selling is None or administrative is None):
            compare(period, 'EBITDA = валовая прибыль - коммерческие и административные расходы', ['Валовая прибыль', 'Итого операционные расходы', 'EBITDA'], [gross, operating_expenses, ebitda], gross + operating_expenses if gross is not None else 0, ebitda or 0)
        else:
            compare(period, 'EBITDA = валовая прибыль - коммерческие и административные расходы', ['Валовая прибыль', 'Коммерческие расходы', 'Административные расходы', 'EBITDA'], [gross, selling, administrative, ebitda], gross - abs(selling) - abs(administrative) if gross is not None and selling is not None and administrative is not None else 0, ebitda or 0)
        compare(period, 'EBIT = EBITDA - амортизация', ['EBITDA', 'Амортизация', 'EBIT'], [ebitda, depreciation, ebit], ebitda - abs(depreciation) if ebitda is not None and depreciation is not None else 0, ebit or 0)
        compare(period, 'Чистая прибыль ОПиУ = чистая прибыль ОДДС', ['Чистая прибыль ОПиУ', 'Чистая прибыль ОДДС'], [net_income, cf_net_income], net_income or 0, cf_net_income or 0)
        compare(period, 'Амортизация ОПиУ = амортизация в ОДДС', ['Амортизация ОПиУ', 'Амортизация ОДДС'], [depreciation, cf_depreciation], abs(depreciation) if depreciation is not None else 0, abs(cf_depreciation) if cf_depreciation is not None else 0)
        compare(period, 'Чистое изменение денег = OCF + ICF + финансовый поток', ['Операционный поток', 'Инвестиционный поток', 'Финансовый поток', 'Чистое изменение денег'], [ocf, icf, financing_cf, net_cf], (ocf or 0) + (icf or 0) + (financing_cf or 0), net_cf or 0)
        compare(period, 'Деньги на конец = деньги на начало + чистое изменение', ['Деньги на начало', 'Чистое изменение денег', 'Деньги на конец'], [opening_cash, net_cf, closing_cash], (opening_cash or 0) + (net_cf or 0), closing_cash or 0)
        compare(period, 'Деньги на конец ОДДС = деньги в балансе', ['Деньги на конец ОДДС', 'Деньги в балансе'], [closing_cash, balance_cash], closing_cash or 0, balance_cash or 0)
        if total_passives is None and equity is not None and total_liabilities is not None:
            total_passives = equity + total_liabilities
        compare(period, 'Активы = капитал + обязательства', ['Итого активы', 'Собственный капитал и обязательства'], [total_assets, total_passives], total_passives or 0, total_assets or 0)

        previous_periods = [candidate for candidate in balance_periods if _period_sort_key(candidate) < _period_sort_key(period) and period_kind(candidate) == period_kind(period)]
        if previous_periods:
            previous_retained_earnings = line(balance, previous_periods[-1], ('Нераспределенная прибыль', 'Retained earnings'))
            if previous_retained_earnings is not None and retained_earnings is not None and net_income is not None and dividends is not None:
                previous_reserve = line(balance, previous_periods[-1], ('Резервный капитал', 'Reserve capital'))
                current_reserve = line(balance, period, ('Резервный капитал', 'Reserve capital'))
                reserve_change = (current_reserve or 0) - (previous_reserve or 0)
                compare(period, retained_earnings_relation, ['Нераспределенная прибыль на начало', 'Чистая прибыль', 'Дивиденды', 'Изменение резервного капитала', 'Нераспределенная прибыль на конец'], [previous_retained_earnings, retained_earnings, net_income, dividends], previous_retained_earnings + net_income - abs(dividends) - reserve_change, retained_earnings)

    period_coverage = []
    for period in periods:
        has_previous_period = any(
            _period_sort_key(candidate) < _period_sort_key(period)
            and period_kind(candidate) == period_kind(period)
            for candidate in balance_periods
        )
        expected_relations = set()
        if period in pnl_periods:
            expected_relations.update(period_relationships[:3])
        if period in pnl_periods and period in cashflow_periods:
            expected_relations.update(period_relationships[3:5])
        if period in cashflow_periods:
            expected_relations.update(period_relationships[5:7])
        if period in cashflow_periods and period in balance_periods:
            expected_relations.add(period_relationships[7])
        if period in balance_periods:
            expected_relations.add(period_relationships[8])
        if has_previous_period and period in pnl_periods and period in cashflow_periods and period in balance_periods:
            expected_relations.add(retained_earnings_relation)
        checked_relations = checked_by_period.get(period, set())
        period_coverage.append({
            'period': period,
            'checked': len(checked_relations),
            'expected': len(expected_relations),
            'missing': sorted(expected_relations - checked_relations),
        })

    coverage_complete = bool(period_coverage) and all(not item['missing'] for item in period_coverage)

    return {
        'status': 'invalid' if issues else 'ok' if coverage_complete else 'partial' if checked else 'incomplete',
        'checked': len(checked),
        'period_checks': period_checks,
        'relationships': 10,
        'period_coverage': period_coverage,
        'issues': issues,
    }


def get_val(frame: pd.DataFrame, year: str, keywords: list[str]) -> float:
    if frame.empty:
        return 0.0
    name_column = frame.columns[0]
    value_columns = [column for column in frame.columns if year in get_years_for_column(column, frame.columns)]
    if not value_columns:
        return 0.0
    names = frame[name_column].astype(str).str.lower().str.strip()
    for keyword in _expanded_keywords(keywords):
        matches = frame[names.str.contains(keyword.lower(), regex=False)]
        if not matches.empty:
            return clean_num(matches.iloc[0][value_columns[0]])
    return 0.0


def set_cell_val(
    frame: pd.DataFrame,
    year: str,
    keywords: list[str],
    value: float,
    overwrite: bool = False,
) -> None:
    if frame.empty:
        return
    name_column = frame.columns[0]
    value_columns = [column for column in frame.columns if year in get_years_for_column(column, frame.columns)]
    if not value_columns:
        return
    value_column = value_columns[0]
    names = frame[name_column].astype(str).str.lower().str.strip()
    for keyword in _expanded_keywords(keywords):
        matches = frame[names.str.contains(keyword.lower(), regex=False)]
        if not matches.empty:
            index = matches.index[0]
            if overwrite or pd.isna(frame.at[index, value_column]) or clean_num(frame.at[index, value_column]) == 0.0:
                frame.at[index, value_column] = round(value, 1)
            break


def compute_financial_model(
    df_opiu: pd.DataFrame,
    df_bal: pd.DataFrame,
    df_dds: pd.DataFrame,
) -> dict[str, dict[str, float]]:
    model = {}
    balance_years = get_years(df_bal)
    pnl_years = get_years(df_opiu)
    base_year = balance_years[0] if balance_years else '__no_year__'

    for year in pnl_years:
        revenue = get_val(df_opiu, year, ['выручка от реализации'])
        cogs = abs(get_val(df_opiu, year, ['себестоимость реализованной']))
        reported_gross = _validation_line(df_opiu, year, ('Валовая прибыль', 'Gross profit'))
        gross = reported_gross[1] if reported_gross else revenue - cogs
        operating_expenses = abs(get_val(df_opiu, year, ['коммерческие расходы'])) + abs(
            get_val(df_opiu, year, ['административные расходы'])
        )
        reported_ebitda = _validation_line(df_opiu, year, ('EBITDA',))
        ebitda = reported_ebitda[1] if reported_ebitda else gross - operating_expenses
        depreciation = abs(get_val(df_opiu, year, ['амортизация основных средств']))
        reported_ebit = _validation_line(
            df_opiu,
            year,
            ('Операционная прибыль (EBIT)', 'Operating profit (EBIT)'),
        )
        ebit = reported_ebit[1] if reported_ebit else ebitda - depreciation
        financial_income = get_val(df_opiu, year, ['процентные доходы'])
        financial_expenses = abs(get_val(df_opiu, year, ['процентные расходы']))
        foreign_exchange = get_val(df_opiu, year, ['курсовые разницы'])
        pretax_income = ebit + financial_income - financial_expenses + foreign_exchange
        tax = round(pretax_income * 0.20, 1) if pretax_income > 0 else 0.0
        reported_net_income = _validation_line(df_opiu, year, ('Чистая прибыль', 'Net income', 'Net profit'))
        net_income = reported_net_income[1] if reported_net_income else pretax_income - tax

        calculated_values = [
            (['валовая прибыль'], gross),
            (['валовая рентабельность'], gross / revenue * 100 if revenue else 0),
            (['итого операционные расходы'], -operating_expenses),
            (['ebitda'], ebitda),
            (['рентабельность по ebitda'], ebitda / revenue * 100 if revenue else 0),
            (['операционная прибыль (ebit)'], ebit),
            (['прибыль до налогообложения'], pretax_income),
            (['корпоративный подоходный налог'], -tax),
            (['чистая прибыль'], net_income),
            (['чистая рентабельность'], net_income / revenue * 100 if revenue else 0),
        ]
        for keywords, value in calculated_values:
            set_cell_val(df_opiu, year, keywords, value)

        model[year] = {
            'rev': revenue, 'cogs': cogs, 'gross': gross, 'opex': operating_expenses,
            'ebitda': ebitda, 'da': depreciation, 'ebit': ebit, 'fin_inc': financial_income,
            'fin_exp': financial_expenses, 'ebt': pretax_income, 'tax': tax, 'net_inc': net_income,
            'ocf': None, 'icf': None, 'fcf': None, 'net_cf': None, 'fcff': None, 'd_nwc': None,
            'd_deferred_tax': None,
            'cash_end': None, 'cur_assets': None, 'lt_assets': None, 'ppe': None, 'tot_assets': None,
            'equity': None, 'lt_liab': None, 'st_liab': None, 'tot_passives': None,
        }

    cash_previous = get_val(df_bal, base_year, ['денежные средства'])
    accumulated_depreciation_previous = abs(get_val(df_bal, base_year, ['накопленная амортизация']))
    retained_earnings_previous = get_val(df_bal, base_year, ['нераспределенная прибыль'])

    current_assets_base = cash_previous + sum(
        get_val(df_bal, base_year, [keyword]) for keyword in [
            'дебиторская задолженность', 'товарно-материальные запасы', 'авансы выданные'
        ]
    )
    ppe_base = get_val(df_bal, base_year, ['основные средства и нма (первоначальная']) - accumulated_depreciation_previous
    if base_year in model:
        model[base_year]['ppe'] = ppe_base
    long_term_assets_base = ppe_base + get_val(df_bal, base_year, ['долгосрочные финансовые вложения'])
    for keywords, value in [
        (['итого краткосрочные активы'], current_assets_base),
        (['остаточная стоимость ос'], ppe_base),
        (['итого долгосрочные активы'], long_term_assets_base),
        (['баланс (итого активы)'], current_assets_base + long_term_assets_base),
    ]:
        set_cell_val(df_bal, base_year, keywords, value)
    equity_base = sum(get_val(df_bal, base_year, [keyword]) for keyword in [
        'уставный капитал', 'резервный капитал', 'нераспределенная прибыль'
    ])
    long_term_liabilities_base = sum(get_val(df_bal, base_year, [keyword]) for keyword in [
        'долгосрочные банковские займы', 'отложенные налоговые обязательства'
    ])
    short_term_liabilities_base = sum(get_val(df_bal, base_year, [keyword]) for keyword in [
        'краткосрочные займы', 'кредиторская задолженность', 'задолженность по налогам', 'авансы полученные'
    ])
    for keywords, value in [
        (['итого собственный капитал'], equity_base),
        (['итого долгосрочные обязательства'], long_term_liabilities_base),
        (['итого краткосрочные обязательства'], short_term_liabilities_base),
        (['баланс (итого капитал'], equity_base + long_term_liabilities_base + short_term_liabilities_base),
    ]:
        set_cell_val(df_bal, base_year, keywords, value)
    base_total_assets = get_val(df_bal, base_year, ['баланс (итого активы)'])
    base_total_passives = get_val(df_bal, base_year, ['баланс (итого капитал'])
    set_cell_val(
        df_bal,
        base_year,
        ['контроль баланса'],
        base_total_assets - base_total_passives,
        overwrite=True,
    )

    period_states = {}
    for index, year in enumerate(balance_years):
        period_frequency = period_kind(year)
        previous_periods = [
            period for period in balance_years[:index]
            if period_kind(period) == period_frequency
        ]
        if not previous_periods:
            period_states[period_frequency] = {
                'cash': get_val(df_bal, year, ['денежные средства']),
                'accumulated_depreciation': abs(get_val(df_bal, year, ['накопленная амортизация'])),
                'retained_earnings': get_val(df_bal, year, ['нераспределенная прибыль']),
            }
            if year in model:
                model[year].update({
                    'ocf': _reported_value(df_dds, year, ('Чистый денежный поток от операционной деятельности', 'Операционный денежный поток (OCF)', 'Net cash from operating activities', 'Operating cash flow')),
                    'icf': _reported_value(df_dds, year, ('Чистый денежный поток от инвестиционной деятельности', 'Net cash from investing activities', 'Investing cash flow')),
                    'fcf': _reported_value(df_dds, year, ('Чистый денежный поток от финансовой деятельности', 'Net cash from financing activities', 'Financing cash flow')),
                    'net_cf': _reported_value(df_dds, year, ('Чистое изменение денежных средств', 'Net change in cash', 'Net cash flow')),
                    'fcff': _reported_value(df_dds, year, ('Свободный денежный поток фирмы', 'Free cash flow to the firm', 'FCFF')),
                    'cash_end': _reported_value(df_bal, year, ('Денежные средства', 'Cash and cash equivalents', 'Cash')),
                    'cur_assets': _reported_value(df_bal, year, ('Итого краткосрочные активы', 'Total current assets', 'Current assets')),
                    'lt_assets': _reported_value(df_bal, year, ('Итого долгосрочные активы', 'Total non-current assets', 'Non-current assets', 'Long-term assets')),
                    'tot_assets': _reported_value(df_bal, year, ('Баланс (итого активы)', 'Итого активы', 'Total assets')),
                    'equity': _reported_value(df_bal, year, ('Итого собственный капитал', 'Total equity')),
                    'lt_liab': _reported_value(df_bal, year, ('Итого долгосрочные обязательства', 'Total non-current liabilities', 'Long-term liabilities')),
                    'st_liab': _reported_value(df_bal, year, ('Итого краткосрочные обязательства', 'Total current liabilities', 'Current liabilities')),
                    'tot_passives': _reported_value(df_bal, year, ('Баланс (итого капитал и обязательства)', 'Итого капитал и обязательства', 'Total equity and liabilities')),
                })
            continue

        previous_year = previous_periods[-1]
        if year not in model:
            period_states[period_frequency] = {
                'cash': get_val(df_bal, year, ['денежные средства']),
                'accumulated_depreciation': abs(get_val(df_bal, year, ['накопленная амортизация'])),
                'retained_earnings': get_val(df_bal, year, ['нераспределенная прибыль']),
            }
            continue

        previous_state = period_states[period_frequency]
        cash_previous = previous_state['cash']
        accumulated_depreciation_previous = previous_state['accumulated_depreciation']
        retained_earnings_previous = previous_state['retained_earnings']
        metrics = model[year]

        change_ar = -(get_val(df_bal, year, ['дебиторская задолженность']) - get_val(df_bal, previous_year, ['дебиторская задолженность']))
        change_inventory = -(get_val(df_bal, year, ['товарно-материальные запасы']) - get_val(df_bal, previous_year, ['товарно-материальные запасы']))
        change_advances_out = -(get_val(df_bal, year, ['авансы выданные']) - get_val(df_bal, previous_year, ['авансы выданные']))
        change_ap = get_val(df_bal, year, ['кредиторская задолженность']) - get_val(df_bal, previous_year, ['кредиторская задолженность'])
        change_tax_payable = get_val(df_bal, year, ['задолженность по налогам']) - get_val(df_bal, previous_year, ['задолженность по налогам'])
        change_advances_in = get_val(df_bal, year, ['авансы полученные']) - get_val(df_bal, previous_year, ['авансы полученные'])
        change_deferred_tax = get_val(df_bal, year, ['отложенные налоговые обязательства']) - get_val(df_bal, previous_year, ['отложенные налоговые обязательства'])

        operating_before_wc = metrics['net_inc'] + metrics['da'] + metrics['tax'] + metrics['fin_exp'] - metrics['fin_inc'] + change_deferred_tax
        change_working_capital = change_ar + change_inventory + change_advances_out + change_ap + change_tax_payable + change_advances_in
        operating_before_tax = operating_before_wc + change_working_capital
        operating_cash_flow = operating_before_tax - metrics['tax'] - metrics['fin_exp'] + metrics['fin_inc']

        capex = -(get_val(df_bal, year, ['основные средства и нма (первоначальная']) - get_val(df_bal, previous_year, ['основные средства и нма (первоначальная']))
        change_long_term_investments = -(get_val(df_bal, year, ['долгосрочные финансовые вложения']) - get_val(df_bal, previous_year, ['долгосрочные финансовые вложения']))
        investing_cash_flow = capex + change_long_term_investments

        new_loans = get_val(df_dds, year, ['поступления от привлечения'])
        change_long_term_debt = get_val(df_bal, year, ['долгосрочные банковские займы']) - get_val(df_bal, previous_year, ['долгосрочные банковские займы'])
        change_short_term_debt = get_val(df_bal, year, ['краткосрочные займы']) - get_val(df_bal, previous_year, ['краткосрочные займы'])
        repayment_long_term = change_long_term_debt - new_loans
        repayment_short_term = change_short_term_debt
        dividends = -abs(get_val(df_dds, year, ['дивиденды, выплаченные']))
        financing_cash_flow = new_loans + repayment_long_term + repayment_short_term + dividends

        net_cash_flow = operating_cash_flow + investing_cash_flow + financing_cash_flow
        free_cash_flow_firm = operating_cash_flow + capex
        cash_end = cash_previous + net_cash_flow

        cashflow_values = [
            (['чистая прибыль отчетного периода'], metrics['net_inc']),
            (['(+) амортизация'], metrics['da']),
            (['(+) начисленный корпоративный'], metrics['tax']),
            (['(+) начисленные процентные расходы'], metrics['fin_exp']),
            (['(-) начисленные процентные доходы'], -metrics['fin_inc']),
            (['(+) изменение отложенных'], change_deferred_tax),
            (['операционный денежный поток до изменения'], operating_before_wc),
            (['изменение дебиторской'], change_ar),
            (['изменение товарно-материальных'], change_inventory),
            (['изменение авансов выданных'], change_advances_out),
            (['изменение кредиторской'], change_ap),
            (['изменение задолженности по налогам'], change_tax_payable),
            (['изменение авансов полученных'], change_advances_in),
            (['итого влияние изменения оборотного'], change_working_capital),
            (['денежные потоки от операционной деятельности до налогов'], operating_before_tax),
            (['(-) корпоративный подоходный налог'], -metrics['tax']),
            (['(-) проценты уплаченные'], -metrics['fin_exp']),
            (['(+) проценты полученные'], metrics['fin_inc']),
            (['чистый денежный поток от операционной'], operating_cash_flow),
            (['(-) приобретение основных средств'], capex),
            (['(-) приобретение долгосрочных'], change_long_term_investments),
            (['чистый денежный поток от инвестиционной'], investing_cash_flow),
            (['(-) погашение основного долга по долгосрочным'], repayment_long_term),
            (['(-) погашение основного долга по краткосрочным'], repayment_short_term),
            (['чистый денежный поток от финансовой'], financing_cash_flow),
            (['чистое изменение денежных средств'], net_cash_flow),
            (['свободный денежный поток фирмы'], free_cash_flow_firm),
            (['коэффициент конверсии ebitda'], operating_cash_flow / metrics['ebitda'] if metrics['ebitda'] else 0),
            (['остаток денежных средств на начало'], cash_previous),
            (['остаток денежных средств на конец'], cash_end),
        ]
        for keywords, value in cashflow_values:
            set_cell_val(df_dds, year, keywords, value)

        current_assets = cash_end + sum(get_val(df_bal, year, [keyword]) for keyword in [
            'дебиторская задолженность', 'товарно-материальные запасы', 'авансы выданные'
        ])
        accumulated_depreciation = accumulated_depreciation_previous + metrics['da']
        net_ppe = get_val(df_bal, year, ['основные средства и нма (первоначальная']) - accumulated_depreciation
        long_term_assets = net_ppe + get_val(df_bal, year, ['долгосрочные финансовые вложения'])
        total_assets = current_assets + long_term_assets

        reserve_capital = get_val(df_bal, year, ['резервный капитал'])
        change_reserve_capital = reserve_capital - get_val(df_bal, previous_year, ['резервный капитал'])
        retained_earnings = retained_earnings_previous + metrics['net_inc'] + dividends - change_reserve_capital
        equity = get_val(df_bal, year, ['уставный капитал']) + reserve_capital + retained_earnings
        long_term_liabilities = get_val(df_bal, year, ['долгосрочные банковские займы']) + get_val(df_bal, year, ['отложенные налоговые обязательства'])
        short_term_liabilities = sum(get_val(df_bal, year, [keyword]) for keyword in [
            'краткосрочные займы', 'кредиторская задолженность', 'задолженность по налогам', 'авансы полученные'
        ])
        total_passives = equity + long_term_liabilities + short_term_liabilities

        balance_values = [
            (['денежные средства'], cash_end),
            (['итого краткосрочные активы'], current_assets),
            (['накопленная амортизация'], -accumulated_depreciation),
            (['остаточная стоимость ос'], net_ppe),
            (['итого долгосрочные активы'], long_term_assets),
            (['баланс (итого активы)'], total_assets),
            (['нераспределенная прибыль'], retained_earnings),
            (['итого собственный капитал'], equity),
            (['итого долгосрочные обязательства'], long_term_liabilities),
            (['итого краткосрочные обязательства'], short_term_liabilities),
            (['баланс (итого капитал'], total_passives),
            (['контроль баланса'], total_assets - total_passives),
        ]
        for keywords, value in balance_values:
            set_cell_val(
                df_bal,
                year,
                keywords,
                value,
                overwrite=keywords == ['контроль баланса'],
            )

        metrics.update({
            'ocf': operating_cash_flow, 'icf': investing_cash_flow, 'fcf': financing_cash_flow,
            'net_cf': net_cash_flow, 'fcff': free_cash_flow_firm, 'd_nwc': change_working_capital,
            'd_deferred_tax': change_deferred_tax,
            'cash_end': cash_end, 'cur_assets': current_assets, 'lt_assets': long_term_assets,
            'ppe': net_ppe,
            'tot_assets': total_assets, 'equity': equity, 'lt_liab': long_term_liabilities,
            'st_liab': short_term_liabilities, 'tot_passives': total_passives,
        })
        source_metrics = {
            'ocf': (df_dds, ('Чистый денежный поток от операционной деятельности', 'Операционный денежный поток (OCF)', 'Net cash from operating activities', 'Operating cash flow')),
            'icf': (df_dds, ('Чистый денежный поток от инвестиционной деятельности', 'Net cash from investing activities', 'Investing cash flow')),
            'fcf': (df_dds, ('Чистый денежный поток от финансовой деятельности', 'Net cash from financing activities', 'Financing cash flow')),
            'net_cf': (df_dds, ('Чистое изменение денежных средств', 'Net change in cash', 'Net cash flow')),
            'fcff': (df_dds, ('Свободный денежный поток фирмы', 'Free cash flow to the firm', 'FCFF')),
            'cash_end': (df_bal, ('Денежные средства', 'Cash and cash equivalents', 'Cash')),
            'cur_assets': (df_bal, ('Итого краткосрочные активы', 'Total current assets', 'Current assets')),
            'lt_assets': (df_bal, ('Итого долгосрочные активы', 'Total non-current assets', 'Non-current assets', 'Long-term assets')),
            'tot_assets': (df_bal, ('Баланс (итого активы)', 'Итого активы', 'Total assets')),
            'equity': (df_bal, ('Итого собственный капитал', 'Total equity')),
            'lt_liab': (df_bal, ('Итого долгосрочные обязательства', 'Total non-current liabilities', 'Long-term liabilities')),
            'st_liab': (df_bal, ('Итого краткосрочные обязательства', 'Total current liabilities', 'Current liabilities')),
            'tot_passives': (df_bal, ('Баланс (итого капитал и обязательства)', 'Итого капитал и обязательства', 'Total equity and liabilities')),
        }
        for key, (frame, aliases) in source_metrics.items():
            reported_value = _reported_value(frame, year, aliases)
            if reported_value is not None:
                metrics[key] = reported_value
        period_states[period_frequency] = {
            'cash': cash_end,
            'accumulated_depreciation': accumulated_depreciation,
            'retained_earnings': retained_earnings,
        }

    return model


def populate_kpi_reconciliation(
    frame: pd.DataFrame,
    model: dict[str, dict[str, float]],
    balance_frame: pd.DataFrame,
) -> None:
    if frame.empty:
        return

    for period, metrics in model.items():
        net_income = metrics['net_inc']
        revenue = metrics['rev']
        ebitda = metrics['ebitda']
        ocf = metrics['ocf']
        equity = metrics['equity']
        current_assets = metrics['cur_assets']
        short_term_liabilities = metrics['st_liab']
        cash_end = metrics['cash_end']

        long_term_debt = get_val(balance_frame, period, ['долгосрочные банковские займы'])
        short_term_debt = get_val(balance_frame, period, ['краткосрочные займы'])
        net_debt = long_term_debt + short_term_debt - (cash_end or 0)
        values = [
            (['чистая прибыль по опиу'], net_income),
            (['неденежная амортизация'], metrics['da'] + (metrics['d_deferred_tax'] or 0)),
            (['отток денег в оборотный капитал'], metrics['d_nwc']),
            (['операционный денежный поток'], ocf),
            (['разница между ocf и чистой прибылью'], ocf - net_income if ocf is not None else None),
            (['индекс качества прибыли'], ocf / net_income if ocf is not None and net_income else None),
            (['валовая рентабельность'], metrics['gross'] / revenue * 100 if revenue else None),
            (['рентабельность по ebitda'], ebitda / revenue * 100 if revenue else None),
            (['чистая рентабельность'], net_income / revenue * 100 if revenue else None),
            (['рентабельность собственного капитала'], net_income / equity * 100 if equity else None),
            (['коэффициент текущей ликвидности'], current_assets / short_term_liabilities if short_term_liabilities else None),
            (['чистый долг'], net_debt),
            (['долговая нагрузка'], net_debt / ebitda if ebitda else None),
        ]
        for keywords, value in values:
            if value is not None:
                set_cell_val(frame, period, keywords, value)


def calculate_financial_ratios(
    sheets: dict[str, pd.DataFrame],
    model: dict[str, dict[str, float]],
) -> dict[str, dict[str, float | None]]:
    pnl = sheets.get('pnl', pd.DataFrame())
    balance = sheets.get('balance', pd.DataFrame())
    ratios = {}
    balance_periods = sorted(get_periods(balance), key=_period_sort_key)

    def divide(numerator, denominator):
        if numerator is None or denominator in (None, 0):
            return None
        return numerator / denominator

    def reported(frame, period, aliases):
        return _reported_value(frame, period, aliases)

    def average_balance(period, previous_period, aliases):
        if previous_period is None:
            return None
        current_value = reported(balance, period, aliases)
        previous_value = reported(balance, previous_period, aliases)
        if current_value is None or previous_value is None:
            return None
        return (current_value + previous_value) / 2

    for period, metrics in model.items():
        previous_periods = [
            candidate for candidate in balance_periods
            if _period_sort_key(candidate) < _period_sort_key(period)
            and period_kind(candidate) == period_kind(period)
        ]
        previous_period = previous_periods[-1] if previous_periods else None
        revenue = reported(pnl, period, ('Выручка', 'Revenue', 'Sales'))
        gross = reported(pnl, period, ('Валовая прибыль', 'Gross profit'))
        ebitda = reported(pnl, period, ('EBITDA',))
        ebit = reported(pnl, period, ('Операционная прибыль (EBIT)', 'Operating profit (EBIT)', 'EBIT'))
        interest_expense = reported(
            pnl, period,
            ('Процентные расходы', 'Interest expense', 'Finance costs', 'Borrowing costs'),
        )
        net_income = reported(pnl, period, ('Чистая прибыль', 'Net income', 'Net profit'))
        cogs = reported(pnl, period, ('Себестоимость', 'Cost of goods sold', 'Cost of sales', 'COGS'))
        current_assets = reported(
            balance, period,
            ('Итого краткосрочные активы', 'Total current assets', 'Current assets'),
        )
        current_liabilities = reported(
            balance, period,
            ('Итого краткосрочные обязательства', 'Total current liabilities', 'Current liabilities'),
        )
        inventory = reported(
            balance, period,
            ('Товарно-материальные запасы', 'Товарные запасы', 'Inventories', 'Inventory'),
        )
        cash = reported(balance, period, ('Денежные средства', 'Cash and cash equivalents', 'Cash'))
        total_assets = reported(balance, period, ('Итого активы', 'Total assets'))
        equity = reported(balance, period, ('Итого собственный капитал', 'Total equity'))
        receivables = reported(
            balance, period,
            ('Дебиторская задолженность', 'Accounts receivable', 'Trade receivables', 'Receivables'),
        )
        payables = reported(
            balance, period,
            ('Кредиторская задолженность', 'Accounts payable', 'Trade payables', 'Payables'),
        )
        long_term_debt = reported(
            balance, period,
            ('Долгосрочные банковские займы', 'Long-term borrowings', 'Long-term loans', 'Long term debt'),
        )
        short_term_debt = reported(
            balance, period,
            ('Краткосрочные займы', 'Short-term borrowings', 'Short-term loans', 'Short term debt'),
        )

        if current_assets is None:
            current_assets = metrics.get('cur_assets')
        if current_liabilities is None:
            current_liabilities = metrics.get('st_liab')
        if cash is None:
            cash = metrics.get('cash_end')
        if total_assets is None:
            total_assets = metrics.get('tot_assets')
        if equity is None:
            equity = metrics.get('equity')

        average_equity = average_balance(
            period, previous_period,
            ('Итого собственный капитал', 'Total equity'),
        )
        average_assets = average_balance(period, previous_period, ('Итого активы', 'Total assets'))
        average_receivables = average_balance(
            period, previous_period,
            ('Дебиторская задолженность', 'Accounts receivable', 'Trade receivables', 'Receivables'),
        )
        average_inventory = average_balance(
            period, previous_period,
            ('Товарно-материальные запасы', 'Товарные запасы', 'Inventories', 'Inventory'),
        )
        average_payables = average_balance(
            period, previous_period,
            ('Кредиторская задолженность', 'Accounts payable', 'Trade payables', 'Payables'),
        )
        period_days = {
            'year': 365,
            'quarter': 365 / 4,
            'month': 365 / 12,
        }[period_kind(period)]
        net_debt = (
            long_term_debt + short_term_debt - cash
            if long_term_debt is not None and short_term_debt is not None and cash is not None
            else None
        )
        dso = divide(average_receivables, revenue)
        dio = divide(average_inventory, abs(cogs) if cogs is not None else None)
        dpo = divide(average_payables, abs(cogs) if cogs is not None else None)

        ratios[period] = {
            'gross_margin': divide(gross, revenue),
            'ebitda_margin': divide(ebitda, revenue),
            'net_margin': divide(net_income, revenue),
            'current_ratio': divide(current_assets, current_liabilities),
            'quick_ratio': divide(current_assets - inventory, current_liabilities)
            if current_assets is not None and inventory is not None
            else None,
            'cash_ratio': divide(cash, current_liabilities),
            'equity_ratio': divide(equity, total_assets),
            'roe': divide(net_income, average_equity),
            'roa': divide(net_income, average_assets),
            'net_debt_to_ebitda': divide(net_debt, ebitda),
            'interest_coverage': divide(ebit, abs(interest_expense) if interest_expense is not None else None),
            'dso': dso * period_days if dso is not None else None,
            'dio': dio * period_days if dio is not None else None,
            'dpo': dpo * period_days if dpo is not None else None,
            'cash_conversion_cycle': dso * period_days + dio * period_days - dpo * period_days
            if dso is not None and dio is not None and dpo is not None
            else None,
        }

    return ratios


def calculate_plan_fact(plan: dict[str, float | None], fact: dict[str, float | None]) -> dict[str, dict[str, float | None]]:
    rows = {}
    for metric in ('revenue', 'ebitda', 'net_income', 'fcff'):
        plan_value = plan.get(metric)
        fact_value = fact.get(metric)
        absolute = (
            fact_value - plan_value
            if fact_value is not None and plan_value is not None
            else None
        )
        percent = (
            absolute / abs(plan_value)
            if absolute is not None and plan_value not in (None, 0)
            else None
        )
        rows[metric] = {
            'plan': plan_value,
            'fact': fact_value,
            'absolute': absolute,
            'percent': percent,
        }
    return rows


def frame_records(frame: pd.DataFrame) -> list[dict]:
    return json.loads(frame.to_json(orient='records', date_format='iso', force_ascii=False))


def build_report(sheets: dict[str, pd.DataFrame]) -> dict:
    if not sheets:
        raise ValueError('В книге не найдено листов с табличными данными.')

    tables = sheets
    validation = validate_financial_statements(tables)
    model = compute_financial_model(
        tables.get('pnl', pd.DataFrame()),
        tables.get('balance', pd.DataFrame()),
        tables.get('cashflow', pd.DataFrame()),
    )
    financial_ratios = calculate_financial_ratios(tables, model)
    if 'kpi' in tables:
        populate_kpi_reconciliation(tables['kpi'], model, tables.get('balance', pd.DataFrame()))
    available_periods = sorted(
        {period for frame in tables.values() for period in get_periods(frame)},
        key=_period_sort_key,
    )
    period_keys = sorted(model, key=_period_sort_key) if model else available_periods
    metrics = [
        ('Выручка', 'rev'), ('Валовая прибыль', 'gross'), ('EBITDA', 'ebitda'),
        ('Чистая прибыль', 'net_inc'), ('Операционный денежный поток (OCF)', 'ocf'),
        ('Свободный денежный поток (FCFF)', 'fcff'), ('Денежные средства на конец года', 'cash_end'),
        ('Всего активы', 'tot_assets'), ('Собственный капитал', 'equity'),
    ]
    summary = []
    if model:
        summary = [
            {'Показатель': label, **{format_period(period): model.get(period, {}).get(key) for period in period_keys}}
            for label, key in metrics
        ]

    return {
        'company_name': next(
            (frame.attrs['company_name'] for frame in tables.values() if frame.attrs.get('company_name')),
            None,
        ),
        'validation': validation,
        'periods': [
            {'key': period, 'label': format_period(period), 'kind': period_kind(period)}
            for period in period_keys
        ],
        'model': model,
        'financial_ratios': financial_ratios,
        'summary': summary,
        'tables': {
            name: {
                'title': frame.attrs.get('sheet_name', name),
                'columns': list(frame.columns),
                'rows': frame_records(frame),
            }
            for name, frame in tables.items()
        },
    }
