import io
import math
import unicodedata
from html import escape

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import landscape, A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.graphics.shapes import Circle, Drawing, Line, String
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import LongTable, PageBreak, Paragraph, SimpleDocTemplate, Spacer

from api.export_translation import translate_export_content
from pathlib import Path


router = APIRouter()
FONT_REGULAR = Path(__file__).resolve().parents[1] / 'assets' / 'fonts' / 'NotoSans.ttf'


class PresentationRequest(BaseModel):
    report: dict = Field(default_factory=dict)
    selected_modules: list[str] = Field(default_factory=list, max_length=6)
    module_data: dict = Field(default_factory=dict)
    language: str = Field(default='ru', pattern='^(ru|en)$')
    source_name: str = Field(default='Финансовая презентация', max_length=255)


MODULE_TITLES = {
    'ru': {
        'reporting': 'Финансовая отчётность',
        'model': 'Финансовая модель',
        'treasury': 'Казначейство',
        'budget': 'Бюджетирование',
        'valuation': 'Оценка стоимости компании',
        'investment': 'Оценка инвестиций',
    },
    'en': {
        'reporting': 'Financial reporting',
        'model': 'Financial model',
        'treasury': 'Treasury',
        'budget': 'Budgeting',
        'valuation': 'Company valuation',
        'investment': 'Investment analysis',
    },
}


def _format_value(value) -> str:
    if value is None:
        return ''
    if isinstance(value, bool):
        return 'Да' if value else 'Нет'
    if isinstance(value, (int, float)):
        if not math.isfinite(value):
            return '—'
        integer, fraction = f'{value:,.2f}'.split('.')
        fraction = fraction.rstrip('0')
        formatted = integer.replace(',', ' ')
        return f'{formatted},{fraction}' if fraction else formatted
    return str(value)


def _ascii_filename(value: str) -> str:
    normalized = unicodedata.normalize('NFKD', value)
    ascii_name = normalized.encode('ascii', 'ignore').decode('ascii')
    ascii_name = ''.join(char if char.isalnum() or char in '_.-' else '-' for char in ascii_name)
    return ascii_name.strip('-._') or 'financial-presentation'


def _paragraph(value, style) -> Paragraph:
    return Paragraph(escape(str(value)), style)


def _cvp_chart_drawing(chart_data: dict, language: str, width: float) -> Drawing | None:
    try:
        max_revenue = max(float(chart_data['max_revenue']), 1.0)
        variable_ratio = float(chart_data['variable_cost_ratio'])
        fixed_costs = max(float(chart_data['fixed_costs']), 0.0)
        cash_fixed_costs = max(float(chart_data['cash_fixed_costs']), 0.0)
    except (KeyError, TypeError, ValueError):
        return None
    if not 0 <= variable_ratio < 1:
        return None

    chart_height = 66 * mm
    drawing = Drawing(width, chart_height)
    left, right = 48, width - 14
    bottom, top = 23, chart_height - 18
    plot_width, plot_height = right - left, top - bottom
    max_cost = max(
        max_revenue,
        fixed_costs + variable_ratio * max_revenue,
        cash_fixed_costs + variable_ratio * max_revenue,
        1,
    ) * 1.08
    to_x = lambda value: left + float(value) / max_revenue * plot_width
    to_y = lambda value: bottom + float(value) / max_cost * plot_height
    text_color = colors.HexColor('#66756e')
    grid_color = colors.HexColor('#e5e9e5')
    series_colors = {
        'revenue': colors.HexColor('#173d35'),
        'accounting': colors.HexColor('#e8784d'),
        'cash': colors.HexColor('#3987a0'),
    }

    for tick in range(5):
        value = max_cost * tick / 4
        y = to_y(value)
        drawing.add(Line(left, y, right, y, strokeColor=grid_color, strokeWidth=0.5))
        drawing.add(String(left - 5, y - 2, _format_value(value), textAnchor='end', fontName='NotoSans', fontSize=7, fillColor=text_color))
        x_value = max_revenue * tick / 4
        x = to_x(x_value)
        drawing.add(Line(x, bottom, x, top, strokeColor=grid_color, strokeWidth=0.35))
        drawing.add(String(x, bottom - 10, _format_value(x_value), textAnchor='middle', fontName='NotoSans', fontSize=7, fillColor=text_color))
    drawing.add(Line(left, bottom, right, bottom, strokeColor=text_color, strokeWidth=0.8))
    drawing.add(Line(left, bottom, left, top, strokeColor=text_color, strokeWidth=0.8))

    def add_series(start_y: float, end_y: float, color) -> None:
        drawing.add(Line(to_x(0), to_y(start_y), to_x(max_revenue), to_y(end_y), strokeColor=color, strokeWidth=2))

    add_series(0, max_revenue, series_colors['revenue'])
    add_series(fixed_costs, fixed_costs + variable_ratio * max_revenue, series_colors['accounting'])
    add_series(cash_fixed_costs, cash_fixed_costs + variable_ratio * max_revenue, series_colors['cash'])

    labels = {
        'ru': ('Выручка', 'Общие затраты', 'Денежные затраты', 'Выручка', 'Выручка / затраты', 'Бухгалтерская BEP', 'Денежная BEP'),
        'en': ('Revenue', 'Total costs', 'Cash costs', 'Revenue', 'Revenue / costs', 'Accounting BEP', 'Cash BEP'),
    }[language]
    break_even = fixed_costs / (1 - variable_ratio)
    cash_break_even = cash_fixed_costs / (1 - variable_ratio)
    if break_even <= max_revenue:
        x, y = to_x(break_even), to_y(break_even)
        drawing.add(Circle(x, y, 3, fillColor=series_colors['accounting'], strokeColor=colors.white, strokeWidth=0.8))
        drawing.add(String(x + 5, y + 5, labels[5], fontName='NotoSans', fontSize=7, fillColor=series_colors['accounting']))
    if cash_break_even <= max_revenue:
        x, y = to_x(cash_break_even), to_y(cash_break_even)
        drawing.add(Circle(x, y, 3, fillColor=series_colors['cash'], strokeColor=colors.white, strokeWidth=0.8))
        drawing.add(String(x + 5, y - 10, labels[6], fontName='NotoSans', fontSize=7, fillColor=series_colors['cash']))

    legend_y = chart_height - 8
    legend_xs = (left, left + plot_width * 0.34, left + plot_width * 0.67)
    legend_labels = labels[0:3]
    for x, label, color in zip(legend_xs, legend_labels, series_colors.values()):
        drawing.add(Line(x, legend_y, x + 12, legend_y, strokeColor=color, strokeWidth=2))
        drawing.add(String(x + 16, legend_y - 3, label, fontName='NotoSans', fontSize=7, fillColor=text_color))
    drawing.add(String((left + right) / 2, 4, labels[3], textAnchor='middle', fontName='NotoSans', fontSize=8, fillColor=text_color))
    drawing.add(String(8, chart_height / 2, labels[4], textAnchor='middle', angle=90, fontName='NotoSans', fontSize=7, fillColor=text_color))
    return drawing


@router.post('/api/presentation/')
def create_presentation(request: PresentationRequest):
    if not request.report and not request.module_data:
        raise HTTPException(status_code=400, detail='Нет данных для презентации.')
    if not request.selected_modules:
        raise HTTPException(status_code=400, detail='Выберите хотя бы один модуль.')

    module_titles = MODULE_TITLES[request.language]
    translated_titles = {
        module: module_titles.get(module, module)
        for module in request.selected_modules
    }
    _, translated_report, translated_module_data, _ = translate_export_content(
        'Financial presentation' if request.language == 'en' else 'Финансовая презентация',
        request.report,
        request.module_data,
        '',
        request.language,
    )

    try:
        pdfmetrics.registerFont(TTFont('NotoSans', str(FONT_REGULAR)))
    except Exception as error:
        raise HTTPException(status_code=500, detail='PDF-шрифт не найден.') from error

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title=request.source_name,
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        'PresentationTitle', parent=styles['Title'], fontName='NotoSans',
        fontSize=30, leading=34, textColor=colors.HexColor('#173d35'),
    )
    slide_style = ParagraphStyle(
        'SlideTitle', parent=styles['Heading1'], fontName='NotoSans',
        fontSize=22, leading=26, textColor=colors.HexColor('#173d35'),
    )
    body_style = ParagraphStyle(
        'SlideBody', parent=styles['BodyText'], fontName='NotoSans',
        fontSize=11, leading=16, textColor=colors.HexColor('#33423b'),
    )
    table_header_style = ParagraphStyle(
        'PresentationTableHeader', parent=body_style, fontSize=9, leading=12,
        textColor=colors.white,
    )

    company = translated_report.get('company_name') or ('Financial report' if request.language == 'en' else 'Финансовая отчётность')
    periods = [period.get('label', '') for period in translated_report.get('periods', [])]

    story = [
        Spacer(1, 35 * mm),
        _paragraph(company, title_style),
        Spacer(1, 10 * mm),
        Paragraph('Управленческая финансовая презентация' if request.language == 'ru' else 'Management financial presentation', slide_style),
        Spacer(1, 5 * mm),
        _paragraph('Периоды: ' + ' · '.join(periods) if periods else ('Периоды не указаны' if request.language == 'ru' else 'Periods not specified'), body_style),
        PageBreak(),
    ]

    for module_name in request.selected_modules:
        module_title = translated_titles.get(module_name, module_name)
        module_data = translated_module_data.get(module_name, {})
        story.append(Paragraph(module_title, slide_style))
        story.append(Spacer(1, 6 * mm))

        metrics = module_data.get('metrics', {})
        if metrics:
            metric_rows = [[
                _paragraph(label, body_style),
                _paragraph(_format_value(value), body_style),
            ] for label, value in metrics.items()]
            table = LongTable(metric_rows, colWidths=[115 * mm, 100 * mm], hAlign='LEFT')
            table.setStyle([
                ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#edf2ed')),
                ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#cbd7cf')),
                ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                ('LEFTPADDING', (0, 0), (-1, -1), 8),
                ('RIGHTPADDING', (0, 0), (-1, -1), 8),
                ('TOPPADDING', (0, 0), (-1, -1), 7),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 7),
            ])
            story.extend([table, Spacer(1, 6 * mm)])

        assessment = str(module_data.get('assessment', '')).strip()
        if assessment:
            story.append(Paragraph('Ключевые выводы' if request.language == 'ru' else 'Key findings', body_style))
            story.append(Spacer(1, 2 * mm))
            for block in assessment.split('\n'):
                if block.strip():
                    story.append(_paragraph(block.strip(), body_style))
                    story.append(Spacer(1, 2 * mm))

        for table_data in module_data.get('tables', [])[:2]:
            rows = table_data.get('rows', [])
            columns = table_data.get('columns', [])
            if not rows or not columns:
                continue
            visible_columns = columns[:5]
            table_rows = [[_paragraph(column, table_header_style) for column in visible_columns]]
            for row in rows[:8]:
                table_rows.append([_paragraph(_format_value(row.get(column)), body_style) for column in visible_columns])
            table = LongTable(
                table_rows,
                colWidths=[doc.width / len(visible_columns)] * len(visible_columns),
                repeatRows=1,
                hAlign='LEFT',
            )
            table.setStyle([
                ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#173d35')),
                ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
                ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#cbd7cf')),
                ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ])
            story.extend([Spacer(1, 4 * mm), table])

        cvp_chart = module_data.get('cvp_chart')
        if cvp_chart:
            chart = _cvp_chart_drawing(cvp_chart, request.language, doc.width)
            if chart:
                chart_title = 'Точки безубыточности' if request.language == 'ru' else 'Break-even analysis'
                story.extend([Spacer(1, 5 * mm), _paragraph(chart_title, body_style), Spacer(1, 2 * mm), chart])

        story.append(PageBreak())

    try:
        doc.build(story)
    except Exception as error:
        raise HTTPException(status_code=500, detail='Не удалось сформировать презентацию.') from error

    buffer.seek(0)
    filename = f'{_ascii_filename(request.source_name)}-presentation.pdf'
    return StreamingResponse(
        buffer,
        media_type='application/pdf',
        headers={'Content-Disposition': f'attachment; filename="{filename}"'},
    )
