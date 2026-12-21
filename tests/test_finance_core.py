import io
import unittest
from unittest.mock import MagicMock, patch

import pandas as pd
from openpyxl import Workbook

from api_common import save_report_to_database
from finance_core import (
    build_report,
    clean_num,
    compute_financial_model,
    get_periods,
    read_excel_sheets,
    validate_financial_statements,
    apply_line_mapping,
    calculate_plan_fact,
)


class FinanceCoreTests(unittest.TestCase):
    def test_plan_fact_calculates_absolute_and_percent_variance(self):
        rows = calculate_plan_fact(
            {'revenue': 1200, 'ebitda': 240, 'net_income': 120, 'fcff': 90},
            {'revenue': 1100, 'ebitda': 260, 'net_income': 100, 'fcff': None},
        )

        self.assertEqual(rows['revenue']['absolute'], -100)
        self.assertAlmostEqual(rows['revenue']['percent'], -100 / 1200)
        self.assertEqual(rows['ebitda']['absolute'], 20)
        self.assertEqual(rows['net_income']['absolute'], -20)
        self.assertIsNone(rows['fcff']['absolute'])

    def test_user_line_mapping_is_applied_before_calculation(self):
        sheets = {
            'pnl': pd.DataFrame([
                ['Продажи всего', 1000],
                ['Закупочная цена', -600],
                ['Net result', 400],
            ], columns=['Metric', '2024']),
        }

        mapped = apply_line_mapping(sheets, {
            'Продажи всего': 'revenue',
            'Закупочная цена': 'cogs',
            'Net result': 'net_income',
        })

        report = build_report(mapped)

        self.assertEqual(report['model']['2024']['rev'], 1000)
        self.assertEqual(report['model']['2024']['cogs'], 600)
        self.assertEqual(report['model']['2024']['net_inc'], 400)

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

    def test_balance_control_is_recalculated_as_assets_minus_passives(self):
        balance = pd.DataFrame([
            ['Денежные средства', 100],
            ['Дебиторская задолженность', 20],
            ['Основные средства и НМА (первоначальная стоимость)', 0],
            ['Итого краткосрочные активы', 0],
            ['Остаточная стоимость ОС', 0],
            ['Итого долгосрочные активы', 0],
            ['Баланс (итого активы)', 0],
            ['Уставный капитал', 60],
            ['Резервный капитал', 5],
            ['Нераспределенная прибыль', 10],
            ['Итого собственный капитал', 0],
            ['Долгосрочные банковские займы', 8],
            ['Итого долгосрочные обязательства', 0],
            ['Краткосрочные займы', 2],
            ['Итого краткосрочные обязательства', 0],
            ['Баланс (итого капитал и обязательства)', 0],
            ['Контроль баланса', 999],
        ], columns=['Статья', '2024'])

        compute_financial_model(
            pd.DataFrame(columns=['Статья', '2024']),
            balance,
            pd.DataFrame(columns=['Статья', '2024']),
        )

        control = balance.loc[balance['Статья'] == 'Контроль баланса', '2024'].iloc[0]
        self.assertEqual(control, 35)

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

    def test_reader_recalculates_missing_formula_results(self):
        workbook = Workbook()
        statement = workbook.active
        statement.title = 'ОПиУ'
        statement.append(['Статья', '2024'])
        statement.append(['Выручка', 100])
        statement.append(['Прочие доходы', 25])
        statement.append(['Итого выручка', '=SUM(B2:B3)'])
        statement.append(['Налог', '=ROUND(B4*0.2, 0)'])
        cashflow = workbook.create_sheet('ОДДС')
        cashflow.append(['Статья', '2024'])
        cashflow.append(['Чистый поток', 75])
        cashflow.append(['Остаток', '=B2+B2'])
        balance = workbook.create_sheet('Баланс')
        balance.append(['Статья', '2024'])
        balance.append(['Денежные средства', "='ОДДС'!B3"])
        stream = io.BytesIO()
        workbook.save(stream)

        sheets = read_excel_sheets(stream.getvalue(), 'report.xlsx')

        self.assertEqual(sheets['pnl'].loc[2, '2024'], 125)
        self.assertEqual(sheets['pnl'].loc[3, '2024'], 25)
        self.assertEqual(sheets['cashflow'].loc[1, '2024'], 150)
        self.assertEqual(sheets['balance'].loc[0, '2024'], 150)
        self.assertEqual(sheets['pnl'].attrs['formula_cache_missing'], [])

    def test_overview_sheet_does_not_consume_financial_statement_classification(self):
        workbook = Workbook()
        overview = workbook.active
        overview.title = 'Обзор экспорта'
        overview.append(['Название листа Numbers', 'Название таблицы Numbers'])
        overview.append(['ОПиУ', 'Таблица 1'])
        pnl = workbook.create_sheet('ОПиУ')
        pnl.append(['Статья доходов и расходов', '2024'])
        pnl.append(['Выручка от реализации', 100])
        stream = io.BytesIO()
        workbook.save(stream)

        sheets = read_excel_sheets(stream.getvalue(), 'report.xlsx')

        self.assertIn('pnl', sheets)
        self.assertEqual(sheets['pnl'].attrs['sheet_name'], 'ОПиУ')
        self.assertIn('sheet:Обзор экспорта', sheets)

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

    def test_report_includes_financial_ratios_and_marks_undefined_values(self):
        sheets = {
            'pnl': pd.DataFrame([
                ['Revenue', 1000], ['Cost of goods sold', -600], ['Gross profit', 400],
                ['EBITDA', 200], ['Net income', 100],
            ], columns=['Metric', '2024']),
            'balance': pd.DataFrame([
                ['Cash and cash equivalents', 100], ['Total current assets', 300],
                ['Total current liabilities', 150], ['Total assets', 600],
                ['Total equity', 300],
            ], columns=['Metric', '2024']),
        }

        ratios = build_report(sheets)['financial_ratios']['2024']

        self.assertAlmostEqual(ratios['gross_margin'], 0.4)
        self.assertAlmostEqual(ratios['ebitda_margin'], 0.2)
        self.assertAlmostEqual(ratios['net_margin'], 0.1)
        self.assertAlmostEqual(ratios['current_ratio'], 2.0)
        self.assertAlmostEqual(ratios['cash_ratio'], 2 / 3)
        self.assertAlmostEqual(ratios['equity_ratio'], 0.5)
        self.assertIsNone(ratios['quick_ratio'])

    def test_report_calculates_average_balance_and_debt_ratios(self):
        sheets = {
            'pnl': pd.DataFrame([
                ['Revenue', 1000, 1200], ['Cost of goods sold', -600, -720],
                ['Gross profit', 400, 480], ['EBITDA', 200, 240],
                ['Operating profit (EBIT)', 150, 180], ['Interest expense', -25, -30],
                ['Net income', 100, 120],
            ], columns=['Metric', '2023', '2024']),
            'balance': pd.DataFrame([
                ['Cash and cash equivalents', 50, 60], ['Total current assets', 300, 360],
                ['Total current liabilities', 150, 180], ['Accounts receivable', 100, 120],
                ['Inventories', 40, 50], ['Accounts payable', 80, 90],
                ['Total assets', 600, 720], ['Total equity', 300, 360],
                ['Long-term loans', 100, 120], ['Short-term loans', 50, 60],
            ], columns=['Metric', '2023', '2024']),
        }

        ratios = build_report(sheets)['financial_ratios']['2024']

        self.assertAlmostEqual(ratios['roe'], 120 / 330)
        self.assertAlmostEqual(ratios['roa'], 120 / 660)
        self.assertAlmostEqual(ratios['net_debt_to_ebitda'], 0.5)
        self.assertAlmostEqual(ratios['interest_coverage'], 6.0)
        self.assertAlmostEqual(ratios['dso'], 110 / 1200 * 365)
        self.assertAlmostEqual(ratios['dio'], 45 / 720 * 365)
        self.assertAlmostEqual(ratios['dpo'], 85 / 720 * 365)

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

    def test_unsupported_excel_formula_without_cached_result_is_reported(self):
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = 'Income Statement'
        sheet.append(['Metric', '2024'])
        sheet.append(['Revenue', '=TODAY()'])
        stream = io.BytesIO()
        workbook.save(stream)

        report = build_report(read_excel_sheets(stream.getvalue(), 'report.xlsx'))

        formula_issue = next(
            issue for issue in report['validation']['issues']
            if issue['relation'] == 'Формулы Excel без сохраненного результата'
        )
        self.assertEqual(formula_issue['period'], '2024')
        self.assertIn('Revenue', formula_issue['message'])
        self.assertIn('Пересчитайте формулы', formula_issue['message'])

    def test_report_flags_non_numeric_values_and_linkage_mismatches(self):
        sheets = {
            'pnl': pd.DataFrame([
                ['Revenue', 'ошибка'], ['Cost of goods sold', -50], ['Gross profit', 60],
                ['EBITDA', 40], ['Selling expenses', -5], ['Administrative expenses', -5],
                ['Depreciation', -2], ['Operating profit (EBIT)', 39], ['Net income', 20],
            ], columns=['Metric', '2024']),
            'balance': pd.DataFrame([
                ['Cash and cash equivalents', 30],
            ], columns=['Metric', '2024']),
            'cashflow': pd.DataFrame([
                ['Net income for the period', 18], ['Depreciation add-back', 2],
                ['Net cash from operating activities', 6], ['Net cash from investing activities', -2],
                ['Net cash from financing activities', 1], ['Net change in cash', 5],
                ['Cash at beginning of period', 10], ['Cash at end of period', 15],
            ], columns=['Metric', '2024']),
        }

        report = build_report(sheets)

        validation = report['validation']
        self.assertEqual(validation['status'], 'invalid')
        self.assertEqual(validation['relationships'], 10)
        self.assertTrue(validation['period_coverage'])
        messages = [issue['message'] for issue in validation['issues']]
        self.assertTrue(any('ошибка' in message for message in messages))
        self.assertTrue(any('за 2024' in message for message in messages))
        self.assertTrue(any('EBITDA' in message for message in messages))
        self.assertTrue(any('Чистая прибыль' in message for message in messages))
        self.assertTrue(any('Деньги на конец ОДДС' in message for message in messages))

    def test_validation_handles_other_income_and_distinguishes_ebit_from_ebitda(self):
        pnl = pd.DataFrame([
            ['Выручка от реализации продукции и услуг', 450],
            ['Прочие операционные доходы', 5],
            ['Итого выручка и доходы', 455],
            ['Себестоимость реализованной продукции', -270],
            ['Валовая прибыль', 185],
            ['Прочие административные расходы', -8],
            ['Итого операционные расходы', -118],
            ['EBITDA (Операционная прибыль до амортизации)', 67],
            ['Амортизация основных средств и НМА', -14],
            ['EBIT (Операционная прибыль)', 53],
        ], columns=['Статья', '2024'])
        balance = pd.DataFrame([
            ['БАЛАНС (ИТОГО АКТИВЫ)', 218],
            ['БАЛАНС (ИТОГО ПАССИВЫ)', 218],
        ], columns=['Статья', '2024'])

        validation = validate_financial_statements({'pnl': pnl, 'balance': balance})

        issue_relations = {issue['relation'] for issue in validation['issues']}
        self.assertNotIn('Валовая прибыль = выручка - себестоимость', issue_relations)
        self.assertNotIn('EBIT = EBITDA - амортизация', issue_relations)
        self.assertEqual(validation['period_coverage'][0]['checked'], 4)
        self.assertEqual(validation['period_coverage'][0]['expected'], 4)

    def test_numeric_parser_handles_parenthesized_negative_values(self):
        self.assertEqual(clean_num('(1,234.50)'), -1234.5)
        self.assertEqual(clean_num('(1 234,50)'), -1234.5)

    def test_retained_earnings_check_accounts_for_reserve_transfer(self):
        sheets = {
            'pnl': pd.DataFrame([['Net income', 10, 10, 20]], columns=['Metric', '2022', '2023', '2024']),
            'balance': pd.DataFrame([
                ['Retained earnings', 90, 100, 110], ['Reserve capital', 10, 10, 15],
            ], columns=['Metric', '2022', '2023', '2024']),
            'cashflow': pd.DataFrame([['Dividends paid', 0, 0, -5]], columns=['Metric', '2022', '2023', '2024']),
        }

        validation = validate_financial_statements(sheets)

        self.assertFalse(any('нераспределенная прибыль' in issue['relation'].casefold() for issue in validation['issues']))

    def test_validation_reports_missing_relationships_per_period(self):
        sheets = {
            'pnl': pd.DataFrame([
                ['Revenue', 100, None], ['Cost of goods sold', -50, None],
                ['Gross profit', 50, None], ['EBITDA', 40, None],
                ['Selling expenses', -5, None], ['Administrative expenses', -5, None],
                ['Depreciation', -2, None], ['Operating profit (EBIT)', 38, None],
                ['Net income', 10, 20],
            ], columns=['Metric', '2023', '2024']),
            'balance': pd.DataFrame([
                ['Cash and cash equivalents', 10, 14, None], ['Retained earnings', 90, 100, 120],
                ['Total assets', 200, 200, None], ['Total equity and liabilities', 200, 200, None],
            ], columns=['Metric', '2022', '2023', '2024']),
            'cashflow': pd.DataFrame([
                ['Net income for the period', 10, 20], ['Depreciation add-back', 2, None],
                ['Net cash from operating activities', 5, None],
                ['Net cash from investing activities', -2, None],
                ['Net cash from financing activities', 1, None], ['Net change in cash', 4, None],
                ['Cash at beginning of period', 10, None], ['Cash at end of period', 14, None],
                ['Dividends paid', 0, 0],
            ], columns=['Metric', '2023', '2024']),
        }

        validation = validate_financial_statements(sheets)

        self.assertEqual(validation['status'], 'partial')
        coverage_2022 = next(item for item in validation['period_coverage'] if item['period'] == '2022')
        self.assertEqual(coverage_2022['checked'], 1)
        self.assertEqual(coverage_2022['expected'], 1)
        coverage_2024 = next(item for item in validation['period_coverage'] if item['period'] == '2024')
        self.assertEqual(coverage_2024['checked'], 2)
        self.assertEqual(coverage_2024['expected'], 10)
        self.assertEqual(len(coverage_2024['missing']), 8)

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
        self.assertEqual(model['2023']['ppe'], 40)
        self.assertEqual(model['2024']['ppe'], 45)

    def test_summary_uses_reported_ebitda_when_source_statement_provides_it(self):
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = 'Income Statement'
        sheet.append(['Metric', '2024'])
        sheet.append(['Revenue', 1000000])
        sheet.append(['EBITDA', 200000])
        stream = io.BytesIO()
        workbook.save(stream)

        report = build_report(read_excel_sheets(stream.getvalue(), 'report.xlsx'))
        summary = {row['Показатель']: row['2024'] for row in report['summary']}
        raw_ebitda = next(
            row['2024']
            for row in report['tables']['pnl']['rows']
            if row['Metric'] == 'EBITDA'
        )

        self.assertEqual(summary['EBITDA'], raw_ebitda)

    def test_summary_keeps_reported_balance_and_cash_flow_for_first_period(self):
        workbook = Workbook()
        pnl = workbook.active
        pnl.title = 'Income Statement'
        pnl.append(['Metric', '2024'])
        pnl.append(['Revenue', 1000000])
        pnl.append(['EBITDA', 200000])
        balance = workbook.create_sheet('Balance Sheet')
        balance.append(['Metric', '2024'])
        balance.append(['Cash and cash equivalents', 100000])
        balance.append(['Total assets', 500000])
        balance.append(['Total equity', 300000])
        cashflow = workbook.create_sheet('Cash Flow Statement')
        cashflow.append(['Metric', '2024'])
        cashflow.append(['Net cash from operating activities', 150000])
        stream = io.BytesIO()
        workbook.save(stream)

        report = build_report(read_excel_sheets(stream.getvalue(), 'report.xlsx'))
        summary = {row['Показатель']: row['2024'] for row in report['summary']}

        self.assertEqual(summary['Операционный денежный поток (OCF)'], 150000)
        self.assertEqual(summary['Денежные средства на конец года'], 100000)
        self.assertEqual(summary['Всего активы'], 500000)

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
        metadata_call = next(
            call for call in connection.execute.call_args_list
            if 'INSERT INTO report_metadata' in str(call.args[0])
        )
        self.assertIn('INSERT INTO report_metadata', str(metadata_call.args[0]))
        self.assertEqual(metadata_call.args[1]['company_name'], 'ТОО «Алатау ПромСнаб»')


if __name__ == '__main__':
    unittest.main()