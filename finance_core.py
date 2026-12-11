import io
import json
import re
from datetime import date

import openpyxl
import pandas as pd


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
    for index, row in enumerate(rows[:30]):
        populated = [cell for cell in row if cell is not None and str(cell).strip()]
        if len(populated) < 2:
            continue
        periods = {period for cell in populated if (period := _period_for_value(cell))}
        candidates.append((index, len(periods), len(populated)))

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

    sample = ' '.join(frame.iloc[:, 0].dropna().astype(str).head(40).tolist()) if frame.shape[1] else ''
    search_text = f'{sheet_name} {sample}'.casefold()
    for category, aliases in CATEGORY_ALIASES.items():
        if any(alias.casefold() in search_text for alias in aliases):
            return category
    return f'sheet:{sheet_name}'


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
    else:
        workbook = openpyxl.load_workbook(io.BytesIO(file_bytes), data_only=True)
        sheet_rows = {
            sheet_name: list(workbook[sheet_name].iter_rows(values_only=True))
            for sheet_name in workbook.sheetnames
        }
        workbook.close()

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

        table_name = _classify_sheet(sheet_name, frame)
        if table_name in sheets:
            table_name = f'sheet:{sheet_name}'
        frame.attrs['sheet_name'] = sheet_name
        if company_name:
            frame.attrs['company_name'] = company_name
        sheets[table_name] = frame

    return sheets


def clean_num(value) -> float:
    if value is None or pd.isna(value):
        return 0.0
    try:
        return float(str(value).replace('\xa0', '').replace(' ', '').replace(',', '.').replace('%', ''))
    except ValueError:
        return 0.0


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


def set_cell_val(frame: pd.DataFrame, year: str, keywords: list[str], value: float) -> None:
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
            if pd.isna(frame.at[index, value_column]) or clean_num(frame.at[index, value_column]) == 0.0:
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
        gross = revenue - cogs
        operating_expenses = abs(get_val(df_opiu, year, ['коммерческие расходы'])) + abs(
            get_val(df_opiu, year, ['административные расходы'])
        )
        ebitda = gross - operating_expenses
        depreciation = abs(get_val(df_opiu, year, ['амортизация основных средств']))
        ebit = ebitda - depreciation
        financial_income = get_val(df_opiu, year, ['процентные доходы'])
        financial_expenses = abs(get_val(df_opiu, year, ['процентные расходы']))
        foreign_exchange = get_val(df_opiu, year, ['курсовые разницы'])
        pretax_income = ebit + financial_income - financial_expenses + foreign_exchange
        tax = round(pretax_income * 0.20, 1) if pretax_income > 0 else 0.0
        net_income = pretax_income - tax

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
            'cash_end': None, 'cur_assets': None, 'lt_assets': None, 'tot_assets': None,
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
            set_cell_val(df_bal, year, keywords, value)

        metrics.update({
            'ocf': operating_cash_flow, 'icf': investing_cash_flow, 'fcf': financing_cash_flow,
            'net_cf': net_cash_flow, 'fcff': free_cash_flow_firm, 'd_nwc': change_working_capital,
            'd_deferred_tax': change_deferred_tax,
            'cash_end': cash_end, 'cur_assets': current_assets, 'lt_assets': long_term_assets,
            'tot_assets': total_assets, 'equity': equity, 'lt_liab': long_term_liabilities,
            'st_liab': short_term_liabilities, 'tot_passives': total_passives,
        })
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


def frame_records(frame: pd.DataFrame) -> list[dict]:
    return json.loads(frame.to_json(orient='records', date_format='iso', force_ascii=False))


def build_report(sheets: dict[str, pd.DataFrame]) -> dict:
    if not sheets:
        raise ValueError('В книге не найдено листов с табличными данными.')

    tables = sheets
    model = compute_financial_model(
        tables.get('pnl', pd.DataFrame()),
        tables.get('balance', pd.DataFrame()),
        tables.get('cashflow', pd.DataFrame()),
    )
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
        'periods': [
            {'key': period, 'label': format_period(period), 'kind': period_kind(period)}
            for period in period_keys
        ],
        'model': model,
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