import io
import math
import re
import unicodedata

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from pydantic import BaseModel, Field

from api.export_language import export_labels
from api.export_translation import translate_export_content


router = APIRouter()
NUMBER_FORMAT = '#,##0.##;[Red](#,##0.##);-'
HEADER_FILL = PatternFill('solid', fgColor='173D35')
HEADER_FONT = Font(color='FFFFFF', bold=True)
TITLE_FONT = Font(color='173D35', size=15, bold=True)


class ExcelRequest(BaseModel):
    report: dict = Field(default_factory=dict)
    module: str = Field(default='reporting', max_length=40)
    language: str = Field(default='ru', pattern='^(ru|en)$')
    module_title: str = Field(default='', max_length=120)
    module_data: dict = Field(default_factory=dict)
    ai_answer: str = Field(default='', max_length=100000)
    source_name: str = Field(default='Финансовый отчёт', max_length=255)


def _ascii_filename(value: str) -> str:
    normalized = unicodedata.normalize('NFKD', value)
    ascii_name = normalized.encode('ascii', 'ignore').decode('ascii')
    ascii_name = re.sub(r'[^A-Za-z0-9_.-]+', '-', ascii_name).strip('-._')
    return ascii_name or 'financial-report'


def _safe_sheet_name(value: str, used_names: set[str]) -> str:
    base = re.sub(r'[\\/*?:\[\]]', ' ', str(value)).strip(" '\t\n")[:31] or 'Данные'
    candidate = base
    index = 2
    while candidate.casefold() in used_names:
        suffix = f' {index}'
        candidate = f'{base[:31 - len(suffix)]}{suffix}'
        index += 1
    used_names.add(candidate.casefold())
    return candidate


def _set_cell_value(cell, value) -> None:
    if isinstance(value, float) and not math.isfinite(value):
        value = None
    if isinstance(value, (dict, list, tuple)):
        value = ', '.join(map(str, value))
    cell.value = value
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        cell.number_format = NUMBER_FORMAT
    elif isinstance(value, str) and value.startswith(('=', '+', '-', '@')):
        cell.data_type = 's'


def _write_table(workbook: Workbook, used_names: set[str], title: str, columns: list, rows: list[dict]):
    sheet = workbook.create_sheet(_safe_sheet_name(title, used_names))
    if not columns:
        columns = list(rows[0]) if rows else []
    for column_index, column in enumerate(columns, start=1):
        cell = sheet.cell(row=1, column=column_index)
        _set_cell_value(cell, str(column))
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(vertical='top', wrap_text=True)
    for row_index, row in enumerate(rows, start=2):
        for column_index, column in enumerate(columns, start=1):
            _set_cell_value(sheet.cell(row=row_index, column=column_index), row.get(column))
    sheet.freeze_panes = 'A2'
    if columns and rows:
        sheet.auto_filter.ref = sheet.dimensions
    for column_index, column in enumerate(columns, start=1):
        values = [str(column)] + [str(row.get(column, '')) for row in rows[:200]]
        width = min(max(max(map(len, values), default=10) + 2, 12), 42)
        sheet.column_dimensions[get_column_letter(column_index)].width = width
    return sheet


def _write_key_values(sheet, title: str, values: dict, start_row: int) -> int:
    if not values:
        return start_row
    sheet.cell(row=start_row, column=1, value=title).font = Font(color='173D35', bold=True, size=12)
    for offset, (key, value) in enumerate(values.items(), start=1):
        sheet.cell(row=start_row + offset, column=1, value=str(key)).font = Font(bold=True)
        _set_cell_value(sheet.cell(row=start_row + offset, column=2), value)
    sheet.column_dimensions['A'].width = 38
    sheet.column_dimensions['B'].width = 30
    return start_row + len(values) + 2


@router.post('/api/excel/')
def create_excel(request: ExcelRequest):
    if not request.report and not request.module_data:
        raise HTTPException(status_code=400, detail='Нет данных для Excel-файла.')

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

    workbook = Workbook()
    overview = workbook.active
    overview.title = labels['overview']
    _set_cell_value(overview['A1'], module_title)
    overview['A1'].font = TITLE_FONT
    overview['A2'] = labels['source']
    _set_cell_value(overview['B2'], request.source_name)
    overview['A3'] = labels['company']
    _set_cell_value(overview['B3'], report.get('company_name') or labels['company_fallback'])
    overview.column_dimensions['A'].width = 38
    overview.column_dimensions['B'].width = 48
    used_names = {labels['overview'].casefold()}

    if request.module == 'reporting' and report:
        summary = report.get('summary', [])
        periods = [period.get('label', '') for period in report.get('periods', [])]
        if summary:
            metric_key = 'Metric' if request.language == 'en' else 'Показатель'
            summary_rows = [
                {metric_key: row.get(metric_key, row.get('Показатель', row.get('Metric'))),
                 **{period: row.get(period) for period in periods}}
                for row in summary
            ]
            _write_table(workbook, used_names, labels['summary_sheet'], [metric_key, *periods], summary_rows)
        for table_name, table in report.get('tables', {}).items():
            _write_table(
                workbook,
                used_names,
                table.get('title') or table_name,
                table.get('columns', []),
                table.get('rows', []),
            )
        validation = report.get('validation', {})
        if validation:
            _write_key_values(
                overview,
                labels['validation_heading'],
                {
                    labels['validation_status']: validation.get('status', ''),
                    labels['checked_relationships']: validation.get('checked', 0),
                    labels['total_checks']: validation.get('relationships', 0),
                },
                5,
            )
    else:
        row = _write_key_values(overview, labels['assumptions_heading'], module_data.get('assumptions', {}), 5)
        row = _write_key_values(overview, labels['results_heading'], module_data.get('metrics', {}), row)
        assessment = module_data.get('assessment', '').strip()
        if assessment:
            overview.cell(row=row, column=1, value=labels['assessment']).font = Font(color='173D35', bold=True, size=12)
            assessment_cell = overview.cell(row=row + 1, column=1, value=assessment)
            assessment_cell.alignment = Alignment(wrap_text=True, vertical='top')
            overview.merge_cells(start_row=row + 1, start_column=1, end_row=row + 3, end_column=2)
            overview.row_dimensions[row + 1].height = 68
        for table in module_data.get('tables', []):
            _write_table(
                workbook,
                used_names,
                table.get('title', labels['table']),
                table.get('columns', []),
                table.get('rows', []),
            )

    if ai_answer.strip():
        ai_sheet = workbook.create_sheet(_safe_sheet_name(labels['ai_analysis'], used_names))
        ai_sheet['A1'] = labels['ai_analysis']
        ai_sheet['A1'].font = TITLE_FONT
        _set_cell_value(ai_sheet['A3'], ai_answer.strip())
        ai_sheet['A3'].alignment = Alignment(wrap_text=True, vertical='top')
        ai_sheet.column_dimensions['A'].width = 110
        ai_sheet.row_dimensions[3].height = 120

    stream = io.BytesIO()
    workbook.save(stream)
    stream.seek(0)
    filename = f'{_ascii_filename(request.source_name)}-{_ascii_filename(module_title)}.xlsx'
    return StreamingResponse(
        stream,
        media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        headers={'Content-Disposition': f'attachment; filename="{filename}"'},
    )