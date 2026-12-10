import os

import pandas as pd
from sqlalchemy import create_engine, text

from finance_core import build_report, read_excel_sheets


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


def report_from_excel(file_bytes: bytes, file_name: str = '') -> tuple[dict, dict[str, pd.DataFrame]]:
    sheets = read_excel_sheets(file_bytes, file_name)
    return build_report(sheets), sheets


def load_report_from_database() -> dict:
    engine = get_engine()
    sheets = {}
    try:
        with engine.connect() as connection:
            for sheet_name, table_name in TABLE_NAMES.items():
                query = text(f'SELECT * FROM "{table_name}"')
                sheets[sheet_name] = pd.read_sql_query(query, connection)
    finally:
        engine.dispose()
    return build_report(sheets)


def save_report_to_database(sheets: dict[str, pd.DataFrame], report: dict, mode: str) -> None:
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
    finally:
        engine.dispose()