import io
import unittest

import pandas as pd
from openpyxl import Workbook

from finance_core import build_report, compute_financial_model, get_periods, read_excel_sheets


class FinanceCoreTests(unittest.TestCase):
    def test_full_date_headers_align_annual_and_quarterly_periods(self):
        annual = pd.DataFrame(columns=['Account', '31.12.2022 (base)', '31.12.2023', '31.12.2024'])
        quarterly = pd.DataFrame(columns=[
            'Account', '31.03.2024', '30.06.2024', '30.09.2024', '31.12.2024'
        ])

        self.assertEqual(get_periods(annual), ['2022', '2023', '2024'])
        self.assertEqual(
            get_periods(quarterly),
            ['2024-Q1', '2024-Q2', '2024-Q3', '2024-Q4'],
        )

    def test_reader_keeps_generic_sheets_and_detects_period_headers(self):
        workbook = Workbook()
        statement = workbook.active
        statement.title = 'Income Statement'
        statement.append(['Financial report'])
        statement.append(['Metric', '2024', 'Q1 2024', 'Q2 2024', 'January 2024', 'February 2024'])
        statement.append(['Revenue', 1000, 200, 300, 50, 60])
        regional = workbook.create_sheet('Sales by Region')
        regional.append(['Region', 'Amount'])
        regional.append(['North', 50])
        stream = io.BytesIO()
        workbook.save(stream)

        sheets = read_excel_sheets(stream.getvalue(), 'report.xlsx')
        report = build_report(sheets)

        self.assertEqual(
            get_periods(sheets['pnl']),
            ['2024', '2024-Q1', '2024-01', '2024-02', '2024-Q2'],
        )
        self.assertEqual(report['summary'][0]['Январь 2024'], 50)
        self.assertEqual(report['summary'][0]['Кв. 1 / 2024'], 200)
        self.assertEqual(report['tables']['sheet:Sales by Region']['title'], 'Sales by Region')

    def test_model_compares_previous_period_of_same_frequency(self):
        columns = ['Metric', '2023', '2024', 'Q1 2024', 'Q2 2024', 'January 2024', 'February 2024']
        pnl = pd.DataFrame([
            ['Revenue', 100, 120, 25, 30, 8, 9],
            ['Cost of goods sold', -50, -60, -12, -15, -4, -4],
        ], columns=columns)
        balance = pd.DataFrame([
            ['Cash and cash equivalents', 20, 25, 22, 24, 21, 22],
            ['Accounts receivable', 10, 12, 10, 11, 9, 10],
            ['Inventories', 8, 9, 8, 8, 7, 7],
            ['Advances paid', 2, 2, 2, 2, 2, 2],
            ['Property plant and equipment', 50, 55, 51, 52, 50, 50],
            ['Accumulated depreciation', -10, -12, -10, -10, -10, -10],
            ['Share capital', 20, 20, 20, 20, 20, 20],
            ['Reserve capital', 2, 2, 2, 2, 2, 2],
            ['Retained earnings', 15, 20, 15, 16, 15, 15],
            ['Long-term loans', 10, 10, 10, 10, 10, 10],
            ['Short-term loans', 5, 5, 5, 5, 5, 5],
            ['Accounts payable', 8, 9, 8, 8, 8, 8],
        ], columns=columns)

        model = compute_financial_model(pnl, balance, pd.DataFrame())

        self.assertIsNone(model['2024-Q1']['ocf'])
        self.assertIsNotNone(model['2024-Q2']['ocf'])
        self.assertIsNone(model['2024-01']['ocf'])
        self.assertIsNotNone(model['2024-02']['ocf'])
        self.assertIsNotNone(model['2024']['ocf'])


if __name__ == '__main__':
    unittest.main()