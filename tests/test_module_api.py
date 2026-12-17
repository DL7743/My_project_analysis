import asyncio
from io import BytesIO
import json
import os
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from openpyxl import load_workbook

from api.ai import AnalysisRequest, build_analysis_prompt, gemini_error_detail
from api.excel import ExcelRequest, create_excel
from api.export_translation import apply_export_translations, translate_export_content
from api.pdf import PdfRequest, _format_value, _roman_section_label, create_pdf
from api.presentation import PresentationRequest, create_presentation


class ModuleApiTests(unittest.TestCase):
    def test_russian_export_translates_english_table_labels(self):
        class FakeModels:
            def generate_content(self, model, contents, config):
                batch = json.loads(contents.rsplit('\n\n', 1)[-1])
                return SimpleNamespace(text=json.dumps([f'RU {value}' for value in batch]))

        client = SimpleNamespace(models=FakeModels())
        fake_google = ModuleType('google')
        fake_google.genai = SimpleNamespace(Client=lambda api_key: client)
        report = {
            'tables': {
                'cashflow': {
                    'title': 'Cash flow',
                    'columns': ['Статья', '2025'],
                    'rows': [{'Статья': 'Operating income', '2025': 100}],
                },
            },
        }

        with patch.dict(os.environ, {'GEMINI_API_KEY': 'test-key'}), patch.dict(sys.modules, {'google': fake_google}):
            _, translated_report, _, _ = translate_export_content(
                'Финансовая отчётность', report, {}, '', 'ru',
            )

        translated_table = translated_report['tables']['cashflow']
        self.assertEqual(translated_table['title'], 'RU Cash flow')
        self.assertEqual(translated_table['columns'], ['Статья', '2025'])
        self.assertEqual(translated_table['rows'][0]['Статья'], 'RU Operating income')

    def test_russian_only_content_does_not_require_translation_api(self):
        report = {'summary': [{'Показатель': 'Выручка'}]}
        result = translate_export_content('Отчётность', report, {}, '', 'ru')
        self.assertEqual(result[1], report)

    def test_presentation_pdf_is_generated_for_selected_modules(self):
        async def render_presentation():
            response = create_presentation(PresentationRequest(
                report={'company_name': 'ТОО Тест', 'periods': [{'label': '2025'}]},
                selected_modules=['reporting', 'investment'],
                module_data={
                    'reporting': {
                        'metrics': {'Выручка': 1000},
                        'assessment': 'Рост выручки.',
                        'cvp_chart': {
                            'max_revenue': 1500,
                            'variable_cost_ratio': 0.4,
                            'fixed_costs': 300,
                            'cash_fixed_costs': 250,
                        },
                    },
                    'investment': {'metrics': {'NPV': 1200, 'IRR, %': 18}},
                },
            ))
            return b''.join([chunk async for chunk in response.body_iterator])

        body = asyncio.run(render_presentation())
        self.assertTrue(body.startswith(b'%PDF-'))

    def test_presentation_requires_selected_module(self):
        with self.assertRaises(HTTPException) as context:
            create_presentation(PresentationRequest(report={'company_name': 'Тест'}))
        self.assertEqual(context.exception.status_code, 400)

    def test_ai_prompt_includes_module_context_and_question(self):
        request = AnalysisRequest(
            module='valuation',
            report={'summary': [{'Выручка': 1000}]},
            module_context={'metrics': {'equity_value': 800}},
            question='Какие главные риски оценки?',
        )

        prompt = build_analysis_prompt(
            request.module,
            request.report,
            request.module_context,
            request.question,
        )

        self.assertIn('оценка стоимости компании методом DCF', prompt)
        self.assertIn('equity_value', prompt)
        self.assertIn('Какие главные риски оценки?', prompt)
        self.assertIn('Отвечай по-русски', prompt)

    def test_gemini_server_error_suggests_retry_and_runtime_logs(self):
        class FakeServerError(Exception):
            code = 500
            status = 'INTERNAL'

        detail = gemini_error_detail(FakeServerError())

        self.assertIn('временно', detail)
        self.assertIn('Повторите', detail)
        self.assertIn('Vercel Runtime Logs', detail)

    def test_module_pdf_can_be_created_without_excel_report(self):
        async def render_pdf():
            response = create_pdf(PdfRequest(
                module='investment',
                module_title='Оценка инвестиций',
                source_name='Тест',
                module_data={
                    'assumptions': {'discount_rate_percent': 12},
                    'metrics': {'npv': 1200, 'irr_percent': 18},
                    'assessment': 'NPV положительная.',
                    'tables': [{
                        'title': 'Денежные потоки',
                        'columns': ['Период', 'Поток'],
                        'rows': [{'Период': 1, 'Поток': 1000}],
                    }],
                },
            ))
            return b''.join([chunk async for chunk in response.body_iterator])

        body = asyncio.run(render_pdf())
        self.assertTrue(body.startswith(b'%PDF-'))

    def test_english_pdf_export_uses_translated_payload(self):
        async def render_pdf():
            request = PdfRequest(
                module='valuation',
                language='en',
                module_title='Company valuation',
                source_name='Test',
                module_data={'metrics': {'Equity value': 1200}},
            )
            with patch('api.pdf.translate_export_content', return_value=(
                request.module_title,
                request.report,
                request.module_data,
                request.ai_answer,
            )):
                response = create_pdf(request)
                return b''.join([chunk async for chunk in response.body_iterator])

        body = asyncio.run(render_pdf())
        self.assertTrue(body.startswith(b'%PDF-'))

    def test_pdf_rejects_empty_report_and_module_data(self):
        with self.assertRaises(HTTPException) as context:
            create_pdf(PdfRequest())

        self.assertEqual(context.exception.status_code, 400)

    def test_pdf_uses_consistent_russian_number_format(self):
        self.assertEqual(_format_value(1234567), '1 234 567')
        self.assertEqual(_format_value(1234567.49), '1 234 567')
        self.assertEqual(_format_value(1234567.5), '1 234 568')

    def test_pdf_formats_pnl_section_numbers_as_roman_numerals(self):
        self.assertEqual(_roman_section_label(1), 'I')
        self.assertEqual(_roman_section_label('1. Доходы'), 'I. Доходы')
        self.assertEqual(_roman_section_label('2) Расходы'), 'II) Расходы')
        self.assertEqual(_roman_section_label('3.1 Амортизация'), '3.1 Амортизация')

    def test_excel_export_contains_report_and_preserves_numbers_as_values(self):
        async def render_workbook():
            response = create_excel(ExcelRequest(
                module='reporting',
                module_title='Отчётность',
                source_name='Тест',
                report={
                    'periods': [{'label': '2024'}],
                    'summary': [{'Показатель': 'EBITDA', '2024': 1234.5}],
                    'tables': {
                        'pnl': {
                            'title': 'ОПиУ',
                            'columns': ['Показатель', '2024'],
                            'rows': [{'Показатель': '=FORMULA()', '2024': 1234.5}],
                        },
                    },
                },
            ))
            return b''.join([chunk async for chunk in response.body_iterator])

        content = asyncio.run(render_workbook())
        workbook = load_workbook(BytesIO(content), data_only=False)

        self.assertEqual(workbook.sheetnames, ['Обзор', 'Показатели модели', 'ОПиУ'])
        self.assertEqual(workbook['Показатели модели']['B2'].value, 1234.5)
        self.assertEqual(workbook['ОПиУ']['A2'].value, '=FORMULA()')
        self.assertEqual(workbook['ОПиУ']['A2'].data_type, 's')

    def test_module_excel_export_contains_assumptions_assessment_and_forecast(self):
        async def render_workbook():
            response = create_excel(ExcelRequest(
                module='valuation',
                module_title='Оценка компании',
                source_name='Тест',
                module_data={
                    'assumptions': {'wacc_percent': 12},
                    'metrics': {'equity_value': 800},
                    'assessment': 'Оценка предварительная.',
                    'tables': [{
                        'title': 'Прогноз DCF',
                        'columns': ['Год', 'FCFF'],
                        'rows': [{'Год': 1, 'FCFF': 250.5}],
                    }],
                },
                ai_answer='Ключевые риски изложены отдельно.',
            ))
            return b''.join([chunk async for chunk in response.body_iterator])

        content = asyncio.run(render_workbook())
        workbook = load_workbook(BytesIO(content), data_only=True)

        self.assertIn('Обзор', workbook.sheetnames)
        self.assertIn('Прогноз DCF', workbook.sheetnames)
        self.assertIn('Анализ Gemini', workbook.sheetnames)
        self.assertIn('Оценка предварительная.', workbook['Обзор']['A12'].value)
        self.assertEqual(workbook['Прогноз DCF']['B2'].value, 250.5)

    def test_export_translation_preserves_company_periods_and_numeric_values(self):
        module_title, report, module_data, ai_answer = apply_export_translations(
            'Оценка компании',
            {
                'company_name': 'ТОО Альфа',
                'periods': [{'key': '2024-Q1', 'label': 'Кв. 1 / 2024', 'kind': 'quarter'}],
                'summary': [{'Показатель': 'Выручка', 'Кв. 1 / 2024': 1250.5}],
                'tables': {
                    'pnl': {
                        'title': 'Доходы и расходы',
                        'columns': ['Статья', 'Значение'],
                        'rows': [{'Статья': 'Чистая прибыль', 'Значение': 1250.5}],
                    },
                },
            },
            {
                'assumptions': {'WACC, %': 12},
                'metrics': {'Стоимость капитала': 1500},
                'assessment': 'Оценка предварительная.',
                'tables': [],
            },
            'Оценка чувствительна к ставке.',
            {
                'Оценка компании': 'Company valuation',
                'Кв. 1 / 2024': 'Q1 2024',
                'Выручка': 'Revenue',
                'Доходы и расходы': 'Income statement',
                'Показатель': 'Metric',
                'Статья': 'Item',
                'Значение': 'Value',
                'Чистая прибыль': 'Net income',
                'WACC, %': 'WACC, %',
                'Стоимость капитала': 'Equity value',
                'Оценка предварительная.': 'The valuation is preliminary.',
                'Оценка чувствительна к ставке.': 'The valuation is sensitive to the discount rate.',
            },
        )

        self.assertEqual(module_title, 'Company valuation')
        self.assertEqual(report['company_name'], 'ТОО Альфа')
        self.assertEqual(report['periods'][0]['key'], '2024-Q1')
        self.assertEqual(report['periods'][0]['label'], 'Q1 2024')
        self.assertEqual(report['summary'][0]['Metric'], 'Revenue')
        self.assertEqual(report['summary'][0]['Q1 2024'], 1250.5)
        self.assertEqual(report['tables']['pnl']['rows'][0]['Value'], 1250.5)
        self.assertEqual(module_data['metrics']['Equity value'], 1500)
        self.assertEqual(module_data['assessment'], 'The valuation is preliminary.')
        self.assertEqual(ai_answer, 'The valuation is sensitive to the discount rate.')

    def test_english_excel_export_localizes_fixed_sheet_and_column_names(self):
        async def render_workbook():
            request = ExcelRequest(
                module='reporting',
                language='en',
                module_title='Company valuation',
                source_name='Test',
                report={
                    'company_name': 'Alpha Ltd',
                    'periods': [{'key': '2024', 'label': '2024', 'kind': 'year'}],
                    'summary': [{'Metric': 'Revenue', '2024': 1200}],
                    'tables': {
                        'pnl': {
                            'title': 'Income statement',
                            'columns': ['Item', '2024'],
                            'rows': [{'Item': 'Revenue', '2024': 1200}],
                        },
                    },
                },
            )
            with patch('api.excel.translate_export_content', return_value=(
                request.module_title,
                request.report,
                request.module_data,
                request.ai_answer,
            )):
                response = create_excel(request)
                return b''.join([chunk async for chunk in response.body_iterator])

        content = asyncio.run(render_workbook())
        workbook = load_workbook(BytesIO(content), data_only=True)

        self.assertEqual(workbook.sheetnames, ['Overview', 'Model indicators', 'Income statement'])
        self.assertEqual(workbook['Model indicators']['A1'].value, 'Metric')
        self.assertEqual(workbook['Model indicators']['B2'].value, 1200)

    def test_english_translation_requires_server_gemini_key(self):
        from api.export_translation import translate_export_content

        with patch.dict('os.environ', {'GEMINI_API_KEY': ''}):
            with self.assertRaises(HTTPException) as context:
                translate_export_content('Report', {}, {}, '', 'en')

        self.assertEqual(context.exception.status_code, 503)


if __name__ == '__main__':
    unittest.main()