import os

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field


router = APIRouter()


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
            model=os.getenv('GEMINI_MODEL', 'gemini-2.5-flash'),
            contents=prompt,
        )
        if not response or not response.text:
            raise RuntimeError('Пустой ответ модели.')
        return {'answer': response.text}
    except Exception as error:
        raise HTTPException(status_code=502, detail='Gemini не смог обработать запрос. Проверьте ключ и доступность модели.') from error