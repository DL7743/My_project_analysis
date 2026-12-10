"""Compatibility exports for the Vercel financial-analysis API."""

from finance_core import (
    build_report,
    clean_num,
    compute_financial_model,
    get_val,
    get_periods,
    get_years,
    read_excel_sheets,
    set_cell_val,
)

__all__ = [
    'build_report',
    'clean_num',
    'compute_financial_model',
    'get_val',
    'get_periods',
    'get_years',
    'read_excel_sheets',
    'set_cell_val',
]
