import hmac
import json
import os

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from api_common import report_from_excel, save_report_to_database


router = APIRouter()


@router.post('/api/save/')
async def save_report(
    file: UploadFile = File(...),
    admin_password: str = Form(...),
    mode: str = Form(default='replace'),
    mapping: str = Form(default='{}'),
):
    configured_password = os.getenv('ADMIN_PASSWORD', '')
    if not configured_password or not hmac.compare_digest(admin_password, configured_password):
        raise HTTPException(status_code=403, detail='Неверный пароль администратора.')
    if mode not in {'replace', 'append'}:
        raise HTTPException(status_code=422, detail='Выберите режим replace или append.')
    if not file.filename or not file.filename.lower().endswith(('.xlsx', '.xlsm', '.xls')):
        raise HTTPException(status_code=415, detail='Поддерживаются файлы Excel .xlsx, .xlsm и .xls.')

    file_bytes = await file.read()
    if not file_bytes or len(file_bytes) > 4_000_000:
        raise HTTPException(status_code=413, detail='Файл пуст или превышает лимит 4 МБ.')

    try:
        parsed_mapping = json.loads(mapping)
        if not isinstance(parsed_mapping, dict):
            raise ValueError('Маппинг должен быть объектом JSON.')
        report, sheets = report_from_excel(file_bytes, file.filename, parsed_mapping)
        missing_tables = {'pnl', 'balance', 'cashflow'}.difference(sheets)
        if missing_tables:
            raise HTTPException(
                status_code=422,
                detail='Для сохранения в Neon нужны распознанные листы ОПиУ, баланса и денежных потоков.',
            )
        save_report_to_database(sheets, report, mode, parsed_mapping)
        return {'saved': True, 'mode': mode}
    except HTTPException:
        raise
    except RuntimeError as error:
        raise HTTPException(status_code=503, detail='Neon не настроен: добавьте DATABASE_URL.') from error
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except Exception as error:
        raise HTTPException(status_code=500, detail='Не удалось сохранить данные в Neon.') from error