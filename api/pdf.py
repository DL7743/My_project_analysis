import io
import math
import re
import unicodedata
from xml.sax.saxutils import escape

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import LongTable, PageBreak, Paragraph, SimpleDocTemplate, Spacer

from api.export_language import export_labels
from api.export_translation import translate_export_content
from pathlib import Path


router = APIRouter()
FONT_REGULAR = Path(__file__).resolve().parents[1] / 'assets' / 'fonts' / 'NotoSans.ttf'


class PdfRequest(BaseModel):
    report: dict = Field(default_factory=dict)
    module: str = Field(default='reporting', max_length=40)
    language: str = Field(default='ru', pattern='^(ru|en)$')
    module_title: str = Field(default='', max_length=120)
    module_data: dict = Field(default_factory=dict)
    ai_answer: str = Field(default='', max_length=100000)
    source_name: str = Field(default='Финансовый отчёт', max_length=255)


def _format_value(value) -> str:
    if value is None:
        return ''
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, (int, float)):
        if not math.isfinite(value):
            return '—'
        if round(value, 2) == 0:
            value = 0
        integer, fraction = f'{value:,.2f}'.split('.')
        fraction = fraction.rstrip('0')
        formatted_integer = integer.replace(',', ' ')
        return f'{formatted_integer},{fraction}' if fraction else formatted_integer
    return str(value)


def _paragraph_text(value) -> str:
    text = ''.join(
        character
        for character in _format_value(value)
        if character >= ' ' or character in '\t\n'
    )
    return escape(text)


def _ascii_filename(source_name: str) -> str:
    normalized = unicodedata.normalize('NFKD', source_name)
    ascii_name = normalized.encode('ascii', 'ignore').decode('ascii')
    ascii_name = re.sub(r'[^A-Za-z0-9_.-]+', '-', ascii_name).strip('-._')
    return ascii_name or 'financial-report'


@router.post('/api/pdf/')
def create_pdf(request: PdfRequest):
    if not request.report and not request.module_data:
        raise HTTPException(status_code=400, detail='Нет данных для PDF-отчёта.')
    module_title = request.module_title or ('Financial report' if request.language == 'en' else 'Финансовый отчёт')
    report = request.report
    module_data = request.module_data
    ai_answer = request.ai_answer
    if request.language == 'en':
        module_title, report, module_data, ai_answer = translate_export_content(
            module_title,
            report,
            module_data,
            ai_answer,
            request.language,
        )
    labels = export_labels(request.language)
    try:
        pdfmetrics.registerFont(TTFont('NotoSans', str(FONT_REGULAR)))
    except Exception as error:
        raise HTTPException(status_code=500, detail='PDF-шрифт не найден.') from error

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        rightMargin=10 * mm,
        leftMargin=10 * mm,
        topMargin=10 * mm,
        bottomMargin=10 * mm,
        title=request.source_name,
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        'PdfTitle',
        parent=styles['Title'],
        fontName='NotoSans',
        fontSize=18,
        leading=22,
        alignment=TA_LEFT,
        textColor=colors.HexColor('#173d35'),
    )
    company = report.get('company_name')
    if not company:
        company = labels['company_fallback']
    heading_style = ParagraphStyle(
        'PdfHeading',
        parent=styles['Heading2'],
        fontName='NotoSans',
        fontSize=12,
        leading=15,
        alignment=TA_LEFT,
        textColor=colors.HexColor('#173d35'),
    )
    body_style = ParagraphStyle(
        'PdfBody',
        parent=styles['BodyText'],
        fontName='NotoSans',
        fontSize=8,
        leading=11,
        alignment=TA_LEFT,
    )
    table_header_style = ParagraphStyle(
        'PdfTableHeader',
        parent=body_style,
        fontName='NotoSans',
        fontSize=7,
        leading=9,
        textColor=colors.HexColor('#173d35'),
    )

    story = [
        Paragraph(_paragraph_text(module_title), title_style),
        Spacer(1, 3 * mm),
        Paragraph(_paragraph_text(company), heading_style),
        Spacer(1, 3 * mm),
    ]

    periods = [period.get('label', '') for period in report.get('periods', [])]

    def add_table(title: str, columns: list, rows: list[dict]) -> None:
        if not rows:
            return
        story.append(Paragraph(_paragraph_text(title), heading_style))
        story.append(Spacer(1, 2 * mm))
        table_data = [[Paragraph(_paragraph_text(column), table_header_style) for column in columns]]
        for row in rows:
            table_data.append([
                Paragraph(_paragraph_text(row.get(column)), body_style)
                for column in columns
            ])
        column_count = max(len(columns), 1)
        first_width = 70 * mm
        remaining_width = 207 * mm - first_width
        col_width = remaining_width / max(column_count - 1, 1)
        widths = [first_width] + ([col_width] * max(column_count - 1, 0))
        table = LongTable(
            table_data,
            colWidths=widths,
            repeatRows=1,
            hAlign='LEFT',
        )
        table.setStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#e4eee6')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.HexColor('#173d35')),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#999999')),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('LEFTPADDING', (0, 0), (-1, -1), 4),
            ('RIGHTPADDING', (0, 0), (-1, -1), 4),
            ('TOPPADDING', (0, 0), (-1, -1), 4),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ])
        story.extend([table, Spacer(1, 5 * mm)])

    summary = report.get('summary', [])
    if summary:
        metric_column = 'Metric' if request.language == 'en' else 'Показатель'
        summary_rows = [
            {
                metric_column: row.get(metric_column, row.get('Показатель', row.get('Metric'))),
                **{period: row.get(period) for period in periods},
            }
            for row in summary
        ]
        add_table(
            labels['summary_heading'],
            [metric_column, *periods],
            summary_rows,
        )

    for table_name, table in report.get('tables', {}).items():
        add_table(
            f"{labels['source_sheet']}: {table.get('title') or table_name}",
            table.get('columns', []),
            table.get('rows', []),
        )

    assumptions = module_data.get('assumptions', {})
    if assumptions:
        add_table(
            labels['assumptions_heading'],
            [labels['parameter'], labels['value']],
            [{labels['parameter']: key, labels['value']: value} for key, value in assumptions.items()],
        )

    metrics = module_data.get('metrics', {})
    if metrics:
        add_table(
            labels['results_heading'],
            [labels['metric'], labels['value']],
            [{labels['metric']: key, labels['value']: value} for key, value in metrics.items()],
        )

    assessment = module_data.get('assessment', '').strip()
    if assessment:
        story.append(Paragraph(labels['assessment'], heading_style))
        story.append(Spacer(1, 2 * mm))
        for block in assessment.split('\n'):
            if block.strip():
                story.append(Paragraph(_paragraph_text(block), body_style))
                story.append(Spacer(1, 1 * mm))

    for table in module_data.get('tables', []):
        add_table(
            table.get('title', 'Таблица'),
            table.get('columns', []),
            table.get('rows', []),
        )

    if ai_answer.strip():
        story.append(PageBreak())
        story.append(Paragraph(labels['ai_analysis'], heading_style))
        story.append(Spacer(1, 3 * mm))
        for block in ai_answer.strip().split('\n'):
            text = block.strip()
            if text:
                story.append(Paragraph(_paragraph_text(text), body_style))
                story.append(Spacer(1, 1 * mm))

    try:
        doc.build(story)
    except Exception as error:
        raise HTTPException(status_code=500, detail='Не удалось сформировать PDF-документ.') from error

    buffer.seek(0)
    filename = f'{_ascii_filename(request.source_name)}-{_ascii_filename(module_title)}.pdf'
    return StreamingResponse(
        buffer,
        media_type='application/pdf',
        headers={'Content-Disposition': f'attachment; filename="{filename}"'},
    )
