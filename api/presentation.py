import io
import math
import unicodedata

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import landscape, A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import LongTable, PageBreak, Paragraph, SimpleDocTemplate, Spacer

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


@router.post('/api/presentation/')
def create_presentation(request: PresentationRequest):
    if not request.report and not request.module_data:
        raise HTTPException(status_code=400, detail='Нет данных для презентации.')
    if not request.selected_modules:
        raise HTTPException(status_code=400, detail='Выберите хотя бы один модуль.')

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

    company = request.report.get('company_name') or ('Financial report' if request.language == 'en' else 'Финансовая отчётность')
    periods = [period.get('label', '') for period in request.report.get('periods', [])]

    story = [
        Spacer(1, 35 * mm),
        Paragraph(company, title_style),
        Spacer(1, 10 * mm),
        Paragraph('Управленческая финансовая презентация' if request.language == 'ru' else 'Management financial presentation', slide_style),
        Spacer(1, 5 * mm),
        Paragraph('Периоды: ' + ' · '.join(periods) if periods else ('Периоды не указаны' if request.language == 'ru' else 'Periods not specified'), body_style),
        PageBreak(),
    ]

    titles = MODULE_TITLES[request.language]
    for module_name in request.selected_modules:
        module_title = titles.get(module_name, module_name)
        module_data = request.module_data.get(module_name, {})
        story.append(Paragraph(module_title, slide_style))
        story.append(Spacer(1, 6 * mm))

        metrics = module_data.get('metrics', {})
        if metrics:
            metric_rows = [[
                Paragraph(str(label), body_style),
                Paragraph(_format_value(value), body_style),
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
                    story.append(Paragraph(block.strip(), body_style))
                    story.append(Spacer(1, 2 * mm))

        for table_data in module_data.get('tables', [])[:2]:
            rows = table_data.get('rows', [])
            columns = table_data.get('columns', [])
            if not rows or not columns:
                continue
            table_rows = [[Paragraph(str(column), body_style) for column in columns[:5]]]
            for row in rows[:8]:
                table_rows.append([Paragraph(_format_value(row.get(column)), body_style) for column in columns[:5]])
            table = LongTable(table_rows, repeatRows=1, hAlign='LEFT')
            table.setStyle([
                ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#173d35')),
                ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
                ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#cbd7cf')),
                ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ])
            story.extend([Spacer(1, 4 * mm), table])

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
