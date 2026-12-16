import os

import pandas as pd
from sqlalchemy import create_engine, inspect, text

from finance_core import apply_line_mapping, build_report, read_excel_sheets


TABLE_NAMES = {
    'pnl': 'pnl',
    'balance': 'balance',
    'cashflow': 'cashflow',
    'kpi': 'kpi_bridge',
}


def get_engine():
    database_url = os.getenv('DATABASE_URL', '').strip()
    if not database_url:
        raise RuntimeError('DATABASE_URL is not configured.')
    database_url = database_url.replace('postgres://', 'postgresql+psycopg2://', 1)
    database_url = database_url.replace('postgresql://', 'postgresql+psycopg2://', 1)
    database_url = database_url.replace('&channel_binding=require', '')
    return create_engine(database_url, pool_pre_ping=True, pool_recycle=300)


def report_from_excel(
    file_bytes: bytes,
    file_name: str = '',
    mapping: dict[str, str] | None = None,
) -> tuple[dict, dict[str, pd.DataFrame]]:
    sheets = read_excel_sheets(file_bytes, file_name)
    sheets = apply_line_mapping(sheets, mapping or {})
    return build_report(sheets), sheets


def load_report_from_database() -> dict:
    engine = get_engine()
    sheets = {}
    company_name = None
    line_mapping = {}
    try:
        with engine.connect() as connection:
            for sheet_name, table_name in TABLE_NAMES.items():
                query = text(f'SELECT * FROM "{table_name}"')
                sheets[sheet_name] = pd.read_sql_query(query, connection)
            if inspect(connection).has_table('report_metadata'):
                company_name = connection.execute(
                    text('SELECT company_name FROM report_metadata WHERE id = 1')
                ).scalar_one_or_none()
            if inspect(connection).has_table('line_mapping'):
                line_mapping = dict(connection.execute(text(
                    'SELECT source_label, system_tag FROM line_mapping'
                )).tuples().all())
    finally:
        engine.dispose()
    report = build_report(sheets)
    if company_name:
        report['company_name'] = company_name
    report['line_mapping'] = line_mapping
    return report


def save_report_to_database(
    sheets: dict[str, pd.DataFrame],
    report: dict,
    mode: str,
    mapping: dict[str, str] | None = None,
) -> None:
    if mode not in {'replace', 'append'}:
        raise ValueError('Save mode must be replace or append.')
    engine = get_engine()
    kpi_frame = sheets.get('kpi')
    if kpi_frame is None or kpi_frame.empty:
        kpi_frame = pd.DataFrame(report['summary'])
    save_tables = {
        'pnl': sheets['pnl'],
        'balance': sheets['balance'],
        'cashflow': sheets['cashflow'],
        'kpi_bridge': kpi_frame,
    }
    try:
        with engine.begin() as connection:
            for table_name, frame in save_tables.items():
                frame.to_sql(table_name, connection, if_exists=mode, index=False)
            connection.execute(text(
                'CREATE TABLE IF NOT EXISTS report_metadata ('
                'id SMALLINT PRIMARY KEY CHECK (id = 1), company_name TEXT)'
            ))
            connection.execute(
                text(
                    'INSERT INTO report_metadata (id, company_name) VALUES (1, :company_name) '
                    'ON CONFLICT (id) DO UPDATE SET company_name = EXCLUDED.company_name'
                ),
                {'company_name': report.get('company_name')},
            )
            connection.execute(text(
                'CREATE TABLE IF NOT EXISTS line_mapping ('
                'source_label TEXT PRIMARY KEY, system_tag TEXT NOT NULL)'
            ))
            for source_label, system_tag in (mapping or {}).items():
                connection.execute(
                    text(
                        'INSERT INTO line_mapping (source_label, system_tag) VALUES (:source_label, :system_tag) '
                        'ON CONFLICT (source_label) DO UPDATE SET system_tag = EXCLUDED.system_tag'
                    ),
                    {'source_label': str(source_label), 'system_tag': str(system_tag)},
                )
    finally:
        engine.dispose()
