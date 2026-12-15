import json
import logging
import os

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field


router = APIRouter()
logger = logging.getLogger(__name__)


class AnalysisRequest(BaseModel):
    report: dict = Field(default_factory=dict)
    module: str = Field(default='reporting', max_length=40)
    module_context: dict = Field(default_factory=dict)
    question: str = Field(default='', max_length=2000)


def build_analysis_prompt(module: str, report: dict, module_context: dict, question: str) -> str:
    module_names = {
        'reporting': 'анализ финансовой отчётности',
        'model': 'финансовое моделирование и сценарный прогноз',
        'valuation': 'оценка компании методом DCF',
        'investment': 'оценка инвестиционного проекта',
    }
    context = {
        'report': report,
        'module_results': module_context,
    }
    data = json.dumps(context, ensure_ascii=False, default=str)[:30000]
    task = module_names.get(module, 'финансовый анализ')
    instruction = (
        f'Ты финансовый аналитик. Отвечай по-русски и подготовь текстовую оценку для модуля «{task}». '
        'Разделяй факты из данных и интерпретации, указывай ключевые драйверы, риски, '
        'чувствительность к допущениям и практические следующие шаги. '
        'Не выдумывай отсутствующие цифры. Если расчёт предварительный или данных мало, '
        'явно укажи ограничения и не называй результат инвестиционной рекомендацией.'
    )
    if question.strip():
        instruction += f'\n\nВопрос пользователя: {question.strip()}'
    return f'{instruction}\n\nДанные (JSON):\n{data}'


@router.post('/api/ai/')
def analyze_with_ai(request: AnalysisRequest):
    api_key = os.getenv('GEMINI_API_KEY', '').strip()
    if not api_key:
        raise HTTPException(status_code=503, detail='Добавьте GEMINI_API_KEY в переменные окружения сервера.')

    if not request.report and not request.module_context:
        raise HTTPException(status_code=400, detail='Нет данных для анализа. Загрузите отчёт или выполните расчёт модуля.')
    prompt = build_analysis_prompt(
        request.module,
        request.report,
        request.module_context,
        request.question,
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