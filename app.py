import io
import pandas as pd
import plotly.express as px
import streamlit as st
from sqlalchemy import create_engine
from google import genai

st.set_page_config(page_title='Универсальный финансовый анализ и ИИ', layout='wide')
st.title('Универсальный финансовый анализ и ИИ-аудит')

# --- ПОДКЛЮЧЕНИЕ К NEON DB ---
def get_db_engine():
    raw_url = st.secrets['connections']['neon']['url']
    clean_url = raw_url.replace('postgresql://', 'postgresql+psycopg2://').replace('postgres://', 'postgresql+psycopg2://')
    if '&channel_binding=require' in clean_url:
        clean_url = clean_url.replace('&channel_binding=require', '')
    return create_engine(clean_url)

@st.cache_data(ttl=600)
def load_table_from_db(table_name: str) -> pd.DataFrame:
    try:
        return pd.read_sql(f'SELECT * FROM "{table_name}";', con=get_db_engine())
    except Exception:
        return pd.DataFrame()

def save_table_to_db(df_to_save: pd.DataFrame, table_name: str, mode: str = 'replace'):
    if df_to_save.empty:
        return
    df_to_save.to_sql(name=table_name, con=get_db_engine(), if_exists=mode, index=False)

# --- ПУСТОЙ ШАБЛОН (ТОЛЬКО ЗАГОЛОВКИ, БЕЗ ЗАШИТЫХ ЦИФР) ---
def generate_empty_template() -> bytes:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine='openpyxl') as writer:
        pd.DataFrame(columns=['Дата', 'Деятельность', 'Категория', 'Сумма', 'Тип операции']).to_excel(writer, sheet_name='ДДС', index=False)
        pd.DataFrame(columns=['Месяц', 'Статья', 'Группа', 'Сумма']).to_excel(writer, sheet_name='ОПиУ', index=False)
        pd.DataFrame(columns=['Дата', 'Раздел', 'Подраздел', 'Статья', 'Сумма']).to_excel(writer, sheet_name='Баланс', index=False)
    return buf.getvalue()

def find_sheet_by_keywords(sheet_names: list, keywords: list):
    for s in sheet_names:
        for kw in keywords:
            if kw.lower() in s.lower():
                return s
    return None

def find_col_index(columns: list, keywords: list, fallback_idx: int = 0) -> int:
    for idx, col in enumerate(columns):
        for kw in keywords:
            if kw.lower() in str(col).lower():
                return idx
    return min(fallback_idx, len(columns) - 1)

# --- САЙДБАР: ЗАГРУЗКА ФАЙЛА ---
st.sidebar.header('1. Источник данных')
uploaded_file = st.sidebar.file_uploader('Загрузите любой Excel-файл (.xlsx)', type=['xlsx'])

st.sidebar.download_button(
    label='📄 Скачать пустой шаблон (.xlsx)',
    data=generate_empty_template(),
    file_name='shablon_otchetnosti.xlsx',
    mime='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
)

is_admin = st.session_state.get('is_admin', False)
if is_admin:
    st.sidebar.success('Режим администратора активен')

df_dds, df_opiu, df_bal = pd.DataFrame(), pd.DataFrame(), pd.DataFrame()
raw_sheets_dict = {}

if uploaded_file is not None:
    excel_data = pd.ExcelFile(uploaded_file)
    sheets = excel_data.sheet_names

    for s in sheets:
        raw_sheets_dict[s] = pd.read_excel(excel_data, sheet_name=s)

    s_dds = find_sheet_by_keywords(sheets, ['ддс', 'cash', 'кэш', 'движ', 'операц', 'выписк'])
    s_opiu = find_sheet_by_keywords(sheets, ['опиу', 'pnl', 'p&l', 'прибыл', 'убыт'])
    s_bal = find_sheet_by_keywords(sheets, ['баланс', 'balance', 'актив'])

    # Если в файле 1 лист и он не распознался, отдаем его в ДДС
    if len(sheets) == 1 and not s_dds and not s_opiu and not s_bal:
        s_dds = sheets[0]

    if s_dds:
        df_dds = raw_sheets_dict[s_dds]
    if s_opiu:
        df_opiu = raw_sheets_dict[s_opiu]
    if s_bal:
        df_bal = raw_sheets_dict[s_bal]

    st.sidebar.success(f'Загружен файл: {uploaded_file.name}')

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

if df_dds.empty and df_opiu.empty and df_bal.empty and not raw_sheets_dict:
    st.info('👈 Загрузите любой Excel-файл в меню слева, чтобы построить графики и провести ИИ-аудит.')
    st.stop()

# --- ВКЛАДКИ ---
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
        st.info('Лист с движением денежных средств (ДДС) не найден.')
    else:
        cols = list(df_dds.columns)
        with st.expander('⚙️ Настроить соответствие столбцов для ДДС', expanded=False):
            c1, c2, c3, c4 = st.columns(4)
            col_date = c1.selectbox('Дата:', cols, index=find_col_index(cols, ['дата', 'date', 'период'], 0), key='dds_d')
            col_cat = c2.selectbox('Категория:', cols, index=find_col_index(cols, ['категор', 'статья', 'назначен', 'описан'], 1), key='dds_c')
            col_sum = c3.selectbox('Сумма:', cols, index=find_col_index(cols, ['сумм', 'amount', 'итого', 'оборот'], 2), key='dds_s')
            col_type = c4.selectbox('Тип (Приход/Расход):', cols, index=find_col_index(cols, ['тип', 'вид', 'направлен'], 3), key='dds_t')

        clean_dds = pd.DataFrame({
            'Дата': pd.to_datetime(df_dds[col_date], errors='coerce'),
            'Категория': df_dds[col_cat].astype(str),
            'Сумма': pd.to_numeric(df_dds[col_sum], errors='coerce').abs(),
            'Тип операции': df_dds[col_type].astype(str)
        }).dropna(subset=['Дата', 'Сумма'])

        clean_dds['Месяц'] = clean_dds['Дата'].dt.to_period('M').astype(str)

        in_mask = clean_dds['Тип операции'].str.lower().str.contains('поступ|доход|приход|inflow|plus|\+')
        out_mask = clean_dds['Тип операции'].str.lower().str.contains('выбыт|расход|списан|outflow|minus|\-')

        inflow = clean_dds[in_mask]['Сумма'].sum()
        outflow = clean_dds[out_mask]['Сумма'].sum()
        net_cf = inflow - outflow

        ai_context_lines.append(f'ДДС: Поступления = {inflow:,.0f}, Выбытия = {outflow:,.0f}, Чистый поток = {net_cf:,.0f}.')
        ai_context_lines.append('Сводка ДДС по категориям:\n' + clean_dds.groupby(['Тип операции', 'Категория'])['Сумма'].sum().to_string())

        m1, m2, m3 = st.columns(3)
        m1.metric('Поступления', f'{inflow:,.0f}')
        m2.metric('Выбытия', f'{outflow:,.0f}')
        m3.metric('Чистый денежный поток', f'{net_cf:,.0f}')

        col_l, col_r = st.columns(2)
        with col_l:
            monthly_cf = clean_dds.groupby(['Месяц', 'Тип операции'], as_index=False)['Сумма'].sum()
            fig_cf = px.bar(monthly_cf, x='Месяц', y='Сумма', color='Тип операции', barmode='group', title='Динамика по месяцам', text_auto='.2s')
            st.plotly_chart(fig_cf, use_container_width=True)
        with col_r:
            exp_cat = clean_dds[out_mask].groupby('Категория', as_index=False)['Сумма'].sum().sort_values('Сумма', ascending=True)
            fig_cat = px.bar(exp_cat, x='Сумма', y='Категория', orientation='h', title='Выбытия по категориям', text_auto='.2s')
            st.plotly_chart(fig_cat, use_container_width=True)

        st.dataframe(clean_dds.drop(columns=['Месяц']), use_container_width=True, hide_index=True)

# ==========================================
# ВКЛАДКА 2: ОПиУ (P&L)
# ==========================================
with tab_opiu:
    if df_opiu.empty:
        st.info('Лист ОПиУ (Прибыли и убытки) не найден.')
    else:
        cols = list(df_opiu.columns)
        with st.expander('⚙️ Настроить соответствие столбцов для ОПиУ', expanded=False):
            c1, c2 = st.columns(2)
            col_grp = c1.selectbox('Группа (Выручка/Расходы):', cols, index=find_col_index(cols, ['групп', 'раздел', 'тип'], 2), key='opiu_g')
            col_sum = c2.selectbox('Сумма:', cols, index=find_col_index(cols, ['сумм', 'amount', 'итого'], 3), key='opiu_s')

        df_opiu['Сумма_число'] = pd.to_numeric(df_opiu[col_sum], errors='coerce').abs()
        df_opiu_clean = df_opiu.dropna(subset=['Сумма_число'])

        grp_lower = df_opiu_clean[col_grp].astype(str).str.lower()
        rev = df_opiu_clean[grp_lower.str.contains('выруч|доход|реализ')]['Сумма_число'].sum()
        direct_exp = df_opiu_clean[grp_lower.str.contains('прям|себестоим')]['Сумма_число'].sum()
        indirect_exp = df_opiu_clean[grp_lower.str.contains('косвен|постоян|операц|аренд|фот')]['Сумма_число'].sum()
        taxes = df_opiu_clean[grp_lower.str.contains('налог')]['Сумма_число'].sum()

        gross_profit = rev - direct_exp
        net_profit = gross_profit - indirect_exp - taxes
        margin = (net_profit / rev * 100) if rev > 0 else 0

        ai_context_lines.append(f'ОПиУ: Выручка = {rev:,.0f}, Валовая прибыль = {gross_profit:,.0f}, Чистая прибыль = {net_profit:,.0f}, Рентабельность = {margin:.1f}%.')
        ai_context_lines.append('Данные ОПиУ:\n' + df_opiu_clean.drop(columns=['Сумма_число']).to_string(index=False))

        m1, m2, m3, m4 = st.columns(4)
        m1.metric('Выручка', f'{rev:,.0f}')
        m2.metric('Валовая прибыль', f'{gross_profit:,.0f}')
        m3.metric('Чистая прибыль', f'{net_profit:,.0f}')
        m4.metric('Рентабельность', f'{margin:.1f}%')

        pnl_summary = df_opiu_clean.groupby(col_grp, as_index=False)['Сумма_число'].sum()
        fig_pnl = px.bar(pnl_summary, x=col_grp, y='Сумма_число', color=col_grp, title='Структура ОПиУ', text_auto='.2s')
        st.plotly_chart(fig_pnl, use_container_width=True)
