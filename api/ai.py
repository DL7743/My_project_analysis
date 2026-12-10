import logging
import os

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field


router = APIRouter()
logger = logging.getLogger(__name__)


class AnalysisRequest(BaseModel):
    report: dict
    question: str = Field(default='', max_length=2000)


@router.post('/api/ai/')
def analyze_with_ai(request: AnalysisRequest):
    api_key = os.getenv('GEMINI_API_KEY', '').strip()
    if not api_key:
        raise HTTPException(status_code=503, detail='Добавьте GEMINI_API_KEY в переменные окружения Vercel.')

    summary = request.report.get('summary', [])
    tables = request.report.get('tables', {})
    raw_blocks = []
    for table_name, table in tables.items():
        rows = table.get('rows', [])
        if rows:
            raw_blocks.append(f'=== {table_name.upper()} ===\n{rows[:250]}')
    report_text = f'Итоговые показатели: {summary}\n\n' + '\n\n'.join(raw_blocks)

    if request.question.strip():
        prompt = (
            'Ты финансовый аналитик. Ответь по-русски, опираясь только на данные ниже. '
            'Если данных недостаточно, явно скажи об этом.\n\n'
            f'Данные:\n{report_text}\n\nВопрос: {request.question.strip()}'
        )
    else:
        prompt = (
            'Ты опытный финансовый директор. Составь профессиональный аудит на русском языке: '
            'динамика выручки и прибыли, причины отличий операционного потока от чистой прибыли, '
            'финансовая устойчивость, ключевые риски и три конкретные рекомендации. '
            'Опирайся только на данные; не выдумывай отсутствующие показатели.\n\n'
            f'Данные:\n{report_text}'
        )

    try:
        from google import genai

        client = genai.Client(api_key=api_key)
        response = client.models.generate_content(
            model=os.getenv('GEMINI_MODEL', 'gemini-3.5-flash-lite'),
            contents=prompt,
        )
        if not response or not response.text:
            raise RuntimeError('Пустой ответ модели.')
        return {'answer': response.text}
    except Exception as error:
        error_code = getattr(error, 'code', None)
        error_status = getattr(error, 'status', None)
        logger.error(
            'Gemini request failed: type=%s code=%s status=%s',
            type(error).__name__,
            error_code,
            error_status,
        )
        if error_code in (401, 403) or error_status in ('UNAUTHENTICATED', 'PERMISSION_DENIED'):
            detail = 'Gemini отклонил API-ключ или у него нет доступа. Проверьте GEMINI_API_KEY.'
        elif error_code == 404 or error_status == 'NOT_FOUND':
            detail = 'Модель Gemini не найдена. Проверьте GEMINI_MODEL; рекомендуем gemini-3.5-flash-lite.'
        elif error_code == 429 or error_status == 'RESOURCE_EXHAUSTED':
            detail = 'Превышен лимит Gemini API. Проверьте квоту и биллинг проекта Google AI.'
        else:
            detail = f'Gemini не ответил ({type(error).__name__}). Проверьте ключ, модель и Runtime Logs.'
        raise HTTPException(status_code=502, detail=detail) from error