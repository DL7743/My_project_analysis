import json

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from api_common import report_from_excel


router = APIRouter()


@router.post('/api/analyze/')
async def analyze(file: UploadFile = File(...), mapping: str = Form(default='{}')):
    if not file.filename or not file.filename.lower().endswith(('.xlsx', '.xlsm', '.xls')):
        raise HTTPException(status_code=415, detail='Поддерживаются файлы Excel .xlsx, .xlsm и .xls.')

    file_bytes = await file.read()
    if not file_bytes:
        raise HTTPException(status_code=400, detail='Файл пуст.')
    if len(file_bytes) > 4_000_000:
        raise HTTPException(status_code=413, detail='Размер файла превышает лимит 4 МБ.')

    try:
        parsed_mapping = json.loads(mapping)
        if not isinstance(parsed_mapping, dict):
            raise ValueError('Маппинг должен быть объектом JSON.')
        report, _ = report_from_excel(file_bytes, file.filename, parsed_mapping)
        return report
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except Exception as error:
        raise HTTPException(status_code=400, detail='Не удалось прочитать книгу Excel.') from error