from fastapi import APIRouter, HTTPException

from api_common import load_report_from_database


router = APIRouter()


@router.get('/api/report/')
def get_report():
    try:
        return load_report_from_database()
    except RuntimeError as error:
        raise HTTPException(status_code=503, detail='Neon не настроен: добавьте DATABASE_URL в переменные окружения.') from error
    except Exception as error:
        raise HTTPException(status_code=404, detail='Не удалось загрузить отчёт из Neon. Сначала сохраните данные или загрузите Excel-файл.') from error