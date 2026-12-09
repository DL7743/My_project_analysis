import io
import pandas as pd
import plotly.express as px
import streamlit as st
from sqlalchemy import create_engine
from google import genai

st.set_page_config(page_title='Управленческий учет и ИИ-анализ', layout='wide')
st.title('Финансовый анализ: ДДС, ОПиУ, Баланс и ИИ')

# --- ФУНКЦИИ ПОДКЛЮЧЕНИЯ К NEON DB ---
def get_db_engine():
    raw_url = st.secrets['connections']['neon']['url']
    clean_url = raw_url.replace('postgresql://', 'postgresql+psycopg2://')
    clean_url = clean_url.replace('postgres://', 'postgresql+psycopg2://')
    if '&channel_binding=require' in clean_url:
        clean_url = clean_url.replace('&channel_binding=require', '')
    return create_engine(clean_url)

@st.cache_data(ttl=600)
def load_table_from_db(table_name: str) -> pd.DataFrame:
    try:
        engine = get_db_engine()
        return pd.read_sql(f'SELECT * FROM "{table_name}";', con=engine)
    except Exception:
        return pd.DataFrame()

def save_table_to_db(df_to_save: pd.DataFrame, table_name: str, mode: str = 'replace'):
    if df_to_save.empty:
        return
    engine = get_db_engine()
    df_to_save.to_sql(name=table_name, con=engine, if_exists=mode, index=False)

# --- ГЕНЕРАЦИЯ ГОТОВОГО EXCEL-ШАБЛОНА ---
def generate_template_excel() -> bytes:
    sample_dds = pd.DataFrame({
        'Дата': ['2026-10-05', '2026-10-12', '2026-10-20', '2026-11-05', '2026-11-15', '2026-11-25'],
        'Деятельность': ['Операционная', 'Операционная', 'Инвестиционная', 'Операционная', 'Операционная', 'Финансовая'],
        'Категория': ['Оплата от клиентов', 'Аренда и ФОТ', 'Покупка оборудования', 'Оплата от клиентов', 'Закупка сырья', 'Погашение кредита'],
        'Сумма':,
        'Тип операции': ['Поступление', 'Выбытие', 'Выбытие', 'Поступление', 'Выбытие', 'Выбытие']
    })
    sample_opiu = pd.DataFrame({
        'Месяц': ['2026-10', '2026-10', '2026-10', '2026-10', '2026-11', '2026-11', '2026-11', '2026-11'],
        'Статья': ['Реализация товаров', 'Себестоимость продаж', 'Аренда и зарплата', 'Налог УСН', 'Реализация товаров', 'Себестоимость продаж', 'Аренда и зарплата', 'Налог УСН'],
        'Группа': ['Выручка', 'Прямые расходы', 'Косвенные расходы', 'Налоги', 'Выручка', 'Прямые расходы', 'Косвенные расходы', 'Налоги'],
        'Сумма': [1700000, 750000, 500000, 102000, 2100000, 900000, 520000, 126000]
    })
    sample_bal = pd.DataFrame({
        'Дата': ['2026-11-30'] * 6,
        'Раздел': ['Активы', 'Активы', 'Активы', 'Обязательства', 'Обязательства', 'Капитал'],
        'Подраздел': ['Внеоборотные', 'Оборотные', 'Оборотные', 'Долгосрочные', 'Краткосрочные', 'Собственный капитал'],
        'Статья': ['Оборудование и техника', 'Дебиторская задолженность', 'Деньги на счетах', 'Банковский кредит', 'Кредиторская задолженность', 'Нераспределенная прибыль'],
        'Сумма': [1200000, 650000, 1080000, 800000, 430000, 1700000]
    })

    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine='openpyxl') as writer:
        sample_dds.to_excel(writer, sheet_name='ДДС', index=False)
        sample_opiu.to_excel(writer, sheet_name='ОПиУ', index=False)
        sample_bal.to_excel(writer, sheet_name='Баланс', index=False)
    return buf.getvalue()

# --- САЙДБАР: СКАЧИВАНИЕ ШАБЛОНА И ЗАГРУЗКА ФАЙЛА ---
st.sidebar.header('1. Шаблон и загрузка')
st.sidebar.download_button(
    label='📥 Скачать шаблон Excel (3 листа)',
    data=generate_template_excel(),
    file_name='shablon_upravlencheskiy_uchet.xlsx',
    mime='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
)

uploaded_file = st.sidebar.file_uploader(
    'Загрузите заполненный файл (.xlsx)',
    type=['xlsx']
)

is_admin = st.session_state.get('is_admin', False)
if is_admin:
    st.sidebar.success('Режим администратора активен')

df_dds, df_opiu, df_bal = pd.DataFrame(), pd.DataFrame(), pd.DataFrame()

if uploaded_file is not None:
    excel_data = pd.ExcelFile(uploaded_file)
    sheets = excel_data.sheet_names
    if 'ДДС' in sheets:
        df_dds = pd.read_excel(excel_data, sheet_name='ДДС')
    if 'ОПиУ' in sheets:
        df_opiu = pd.read_excel(excel_data, sheet_name='ОПиУ')
    if 'Баланс' in sheets:
        df_bal = pd.read_excel(excel_data, sheet_name='Баланс')

    st.sidebar.success(f'Прочитаны листы: {", ".join(sheets)}')

    if not is_admin:
        file_id = f'{uploaded_file.name}_{uploaded_file.size}'
        if st.session_state.get('last_saved_file') != file_id:
            try:
                save_table_to_db(df_dds, 'cashflow', mode='replace')
                save_table_to_db(df_opiu, 'pnl', mode='replace')
                save_table_to_db(df_bal, 'balance', mode='replace')
                st.cache_data.clear()
                st.session_state['last_saved_file'] = file_id
            except Exception:
                pass
else:
    df_dds = load_table_from_db('cashflow')
    df_opiu = load_table_from_db('pnl')
    df_bal = load_table_from_db('balance')

if df_dds.empty and df_opiu.empty and df_bal.empty:
    st.info('👈 Нажмите **«📥 Скачать шаблон Excel (3 листа)»** в меню слева, а затем загрузите этот файл обратно в окно загрузки для проверки всех графиков и ИИ-аналитика.')
    st.stop()

# --- 4 ВКЛАДКИ: 3 ОТЧЕТА + ИИ-АНАЛИТИК ---
tab_dds, tab_opiu, tab_bal, tab_ai = st.tabs([
    '💸 Кэшфлоу (ДДС)',
    '📊 ОПиУ (P&L)',
    '⚖️ Управленческий Баланс',
    '🤖 ИИ-Финансовый директор'
])

ai_context_lines = []

# ==========================================
# ВКЛАДКА 1: КЭШФЛОУ (ДДС)
# ==========================================
with tab_dds:
    if df_dds.empty:
        st.warning('Лист «ДДС» отсутствует.')
    else:
        df_dds['Дата'] = pd.to_datetime(df_dds['Дата'], errors='coerce')
        df_dds['Сумма'] = pd.to_numeric(df_dds['Сумма'], errors='coerce').abs()
        df_dds = df_dds.dropna(subset=['Дата', 'Сумма'])
        df_dds['Месяц'] = df_dds['Дата'].dt.to_period('M').astype(str)

        inflow = df_dds[df_dds['Тип операции'].isin(['Поступление', 'Доход'])]['Сумма'].sum()
        outflow = df_dds[df_dds['Тип операции'].isin(['Выбытие', 'Расход'])]['Сумма'].sum()
        net_cf = inflow - outflow

        ai_context_lines.append(f'ДДС (Cash Flow): Поступления = {inflow:,.0f}, Выбытия = {outflow:,.0f}, Чистый денежный поток = {net_cf:,.0f}.')
        ai_context_lines.append('Детализация ДДС по категориям:\n' + df_dds.groupby(['Тип операции', 'Категория'])['Сумма'].sum().to_string())

        c1, c2, c3 = st.columns(3)
        c1.metric('Поступления денег', f'{inflow:,.0f}')
        c2.metric('Выбытия денег', f'{outflow:,.0f}')
        c3.metric('Чистый денежный поток (NCF)', f'{net_cf:,.0f}')

        col_l, col_r = st.columns(2)
        with col_l:
            monthly_cf = df_dds.groupby(['Месяц', 'Тип операции'], as_index=False)['Сумма'].sum()
            fig_cf = px.bar(monthly_cf, x='Месяц', y='Сумма', color='Тип операции', barmode='group', title='Денежные потоки по месяцам', text_auto='.2s')
            st.plotly_chart(fig_cf, use_container_width=True)
        with col_r:
            if 'Деятельность' in df_dds.columns:
                act_cf = df_dds.groupby(['Деятельность', 'Тип операции'], as_index=False)['Сумма'].sum()
                fig_act = px.bar(act_cf, x='Деятельность', y='Сумма', color='Тип операции', barmode='group', title='Потоки по видам деятельности', text_auto='.2s')
                st.plotly_chart(fig_act, use_container_width=True)

        st.dataframe(df_dds.drop(columns=['Месяц']), use_container_width=True, hide_index=True)

# ==========================================
# ВКЛАДКА 2: ОПиУ (P&L)
# ==========================================
with tab_opiu:
    if df_opiu.empty:
        st.warning('Лист «ОПиУ» отсутствует.')
    else:
        df_opiu['Сумма'] = pd.to_numeric(df_opiu['Сумма'], errors='coerce').abs()
        df_opiu = df_opiu.dropna(subset=['Сумма'])

        rev = df_opiu[df_opiu['Группа'] == 'Выручка']['Сумма'].sum()
        direct_exp = df_opiu[df_opiu['Группа'] == 'Прямые расходы']['Сумма'].sum()
        indirect_exp = df_opiu[df_opiu['Группа'] == 'Косвенные расходы']['Сумма'].sum()
        taxes = df_opiu[df_opiu['Группа'] == 'Налоги']['Сумма'].sum()

        gross_profit = rev - direct_exp
        ebitda = gross_profit - indirect_exp
        net_profit = ebitda - taxes
        margin = (net_profit / rev * 100) if rev > 0 else 0

        ai_context_lines.append(f'ОПиУ (P&L): Выручка = {rev:,.0f}, Валовая прибыль = {gross_profit:,.0f}, EBITDA = {ebitda:,.0f}, Чистая прибыль = {net_profit:,.0f}, Рентабельность = {margin:.1f}%.')
        ai_context_lines.append('Детализация ОПиУ по статьям:\n' + df_opiu.groupby(['Группа', 'Статья'])['Сумма'].sum().to_string())

        m1, m2, m3, m4 = st.columns(4)
        m1.metric('Выручка (начислено)', f'{rev:,.0f}')
        m2.metric('Валовая прибыль', f'{gross_profit:,.0f}')
        m3.metric('Чистая прибыль', f'{net_profit:,.0f}')
        m4.metric('Рентабельность (ROS)', f'{margin:.1f}%')

        pnl_summary = df_opiu.groupby('Группа', as_index=False)['Сумма'].sum()
        fig_pnl = px.bar(pnl_summary, x='Группа', y='Сумма', color='Группа', title='Структура доходов и расходов', text_auto='.2s')
        st.plotly_chart(fig_pnl, use_container_width=True)
        st.dataframe(df_opiu, use_container_width=True, hide_index=True)

# ==========================================
# ВКЛАДКА 3: БАЛАНС
# ==========================================
with tab_bal:
    if df_bal.empty:
        st.warning('Лист «Баланс» отсутствует.')
    else:
        df_bal['Сумма'] = pd.to_numeric(df_bal['Сумма'], errors='coerce').fillna(0)

        assets = df_bal[df_bal['Раздел'] == 'Активы']['Сумма'].sum()
        liabilities = df_bal[df_bal['Раздел'] == 'Обязательства']['Сумма'].sum()
        equity = df_bal[df_bal['Раздел'] == 'Капитал']['Сумма'].sum()
        pasives_total = liabilities + equity

