from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse

from api.ai import router as ai_router
from api.analyze import router as analyze_router
from api.report import router as report_router
from api.save import router as save_router
from api.pdf import router as pdf_router
from api.excel import router as excel_router
from api.presentation import router as presentation_router


PROJECT_ROOT = Path(__file__).resolve().parent
app = FastAPI()

app.include_router(analyze_router)
app.include_router(report_router)
app.include_router(ai_router)
app.include_router(save_router)
app.include_router(pdf_router)
app.include_router(excel_router)
app.include_router(presentation_router)


@app.get('/', include_in_schema=False)
def index():
    return FileResponse(PROJECT_ROOT / 'index.html')


@app.get('/styles.css', include_in_schema=False)
def styles():
    return FileResponse(PROJECT_ROOT / 'styles.css', media_type='text/css')


@app.get('/dashboard.js', include_in_schema=False)
def dashboard_script():
    return FileResponse(PROJECT_ROOT / 'dashboard.js', media_type='application/javascript')