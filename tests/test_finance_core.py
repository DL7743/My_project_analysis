import io
import unittest
from unittest.mock import MagicMock, patch

import pandas as pd
from openpyxl import Workbook

from api_common import save_report_to_database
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

    def test_company_name_from_workbook_metadata_is_in_report(self):
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = 'Income Statement'
        sheet.append(['Наименование компании', 'ТОО Альфа'])
        sheet.append(['Metric', '2024'])
        sheet.append(['Revenue', 1000])
        stream = io.BytesIO()
        workbook.save(stream)

        report = build_report(read_excel_sheets(stream.getvalue(), 'report.xlsx'))

        self.assertEqual(report['company_name'], 'ТОО Альфа')

    def test_company_name_is_extracted_from_financial_statement_title(self):
        workbook = Workbook()
        sheet = workbook.active
        sheet.append(['ОТЧЕТ О ПРИБЫЛЯХ И УБЫТКАХ — ТОО «Алатау ПромСнаб»'])
        sheet.append(['Показатель', '2023', '2024'])
        sheet.append(['Выручка', 100, 120])
        stream = io.BytesIO()
        workbook.save(stream)

        report = build_report(read_excel_sheets(stream.getvalue(), 'report.xlsx'))

        self.assertEqual(report['company_name'], 'ТОО «Алатау ПромСнаб»')

    def test_reconciliation_sheet_gets_calculated_values(self):
        workbook = Workbook()
        pnl = workbook.active
        pnl.title = 'Income Statement'
        pnl.append(['Metric', '2022', '2023'])
        pnl.append(['Revenue', 100, 120])
        pnl.append(['Cost of goods sold', -50, -60])
        pnl.append(['Selling expenses', -5, -5])
        pnl.append(['Administrative expenses', -5, -5])
        pnl.append(['Depreciation', -2, -2])

        balance = workbook.create_sheet('Balance Sheet')
        balance.append(['Account', '2022', '2023'])
        for row in [
            ['Cash and cash equivalents', 20, 25], ['Accounts receivable', 10, 12],
            ['Inventories', 8, 9], ['Advances paid', 2, 2],
            ['Property plant and equipment', 50, 55], ['Accumulated depreciation', -10, -12],
            ['Share capital', 20, 20], ['Reserve capital', 2, 2],
            ['Retained earnings', 15, 20], ['Long-term loans', 10, 10],
            ['Short-term loans', 5, 5], ['Accounts payable', 8, 9],
        ]:
            balance.append(row)

        cashflow = workbook.create_sheet('Cash Flow Statement')
        cashflow.append(['Line item', '2022', '2023'])
        cashflow.append(['Operating activities', 0, 0])

        reconciliation = workbook.create_sheet('Сверка ОПиУ-ОДДС и KPI')
        reconciliation.append(['Financial reconciliation'])
        reconciliation.append(['Показатель / Статья сверки', '2022 г.', '2023 г.', 'Комментарий'])
        for label in [
            'Чистая прибыль по ОПиУ (Net Income)',
            '(+) Неденежная амортизация (D&A) и Δ ОНО',
            '(-/+) Отток денег в оборотный капитал (Δ NWC)',
            'Операционный денежный поток (OCF по ОДДС)',
            'Разница между OCF и Чистой прибылью (OCF - Net Income)',
            'Индекс качества прибыли (OCF / Net Income)',
            'Валовая рентабельность (Gross Margin)',
            'Рентабельность по EBITDA (EBITDA Margin)',
            'Чистая рентабельность (Net Margin)',
            'Рентабельность собственного капитала (ROE)',
            'Коэффициент текущей ликвидности (Current Ratio)',
            'Чистый долг (Net Debt), тыс. тенге',
            'Долговая нагрузка (Net Debt / EBITDA)',
        ]:
            reconciliation.append([label, None, None, ''])

        stream = io.BytesIO()
        workbook.save(stream)
        report = build_report(read_excel_sheets(stream.getvalue(), 'report.xlsx'))
        table = report['tables']['kpi']
        rows = {row[table['columns'][0]]: row for row in table['rows']}

        for label in [
            'Чистая прибыль по ОПиУ (Net Income)',
            'Операционный денежный поток (OCF по ОДДС)',
            'Индекс качества прибыли (OCF / Net Income)',
            'Коэффициент текущей ликвидности (Current Ratio)',
            'Чистый долг (Net Debt), тыс. тенге',
        ]:
            self.assertIsInstance(rows[label]['2023 г.'], (int, float), label)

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

    def test_database_save_uses_filled_reconciliation_sheet(self):
        captured_tables = {}

        def capture_table(frame, name, con, if_exists, index):
            captured_tables[name] = frame.copy()

        connection = MagicMock()
        connection_context = MagicMock()
        connection_context.__enter__.return_value = connection
        engine = MagicMock()
        engine.begin.return_value = connection_context
        sheets = {
            'pnl': pd.DataFrame([{'Metric': 'Revenue', '2024': 10}]),
            'balance': pd.DataFrame([{'Metric': 'Cash', '2024': 5}]),
            'cashflow': pd.DataFrame([{'Metric': 'OCF', '2024': 2}]),
            'kpi': pd.DataFrame([{'Metric': 'Net income', '2024': 7}]),
        }

        with patch('api_common.get_engine', return_value=engine), patch.object(
            pd.DataFrame, 'to_sql', autospec=True, side_effect=capture_table
        ):
            save_report_to_database(
                sheets,
                {
                    'summary': [{'Показатель': 'Fallback'}],
                    'company_name': 'ТОО «Алатау ПромСнаб»',
                },
                'replace',
            )

        self.assertEqual(captured_tables['kpi_bridge'].iloc[0]['Metric'], 'Net income')
        self.assertEqual(captured_tables['kpi_bridge'].iloc[0]['2024'], 7)
        metadata_call = connection.execute.call_args_list[-1]
        self.assertIn('INSERT INTO report_metadata', str(metadata_call.args[0]))
        self.assertEqual(metadata_call.args[1]['company_name'], 'ТОО «Алатау ПромСнаб»')


if __name__ == '__main__':
    unittest.main()