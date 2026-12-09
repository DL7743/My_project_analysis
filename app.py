import io
import pandas as pd
import plotly.express as px
import streamlit as st
from sqlalchemy import create_engine
from google import genai

st.set_page_config(page_title='Универсальный финансовый анализ и ИИ', layout='wide')
st.title('Финансовый анализ: ДДС, ОПиУ, Баланс и ИИ')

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

# --- УМНОЕ ЧТЕНИЕ И ОЧИСТКА ДАННЫХ ---
def read_excel_smart(excel_file, sheet_name) -> pd.DataFrame:
    preview = pd.read_excel(excel_file, sheet_name=sheet_name, header=None, nrows=25)
    best_row = 0
    max_non_empty = 0

    for idx, row in preview.iterrows():
        non_empty = row.notna().sum()
        if non_empty > max_non_empty:
            max_non_empty = non_empty
            best_row = idx

    df = pd.read_excel(excel_file, sheet_name=sheet_name, header=best_row)
    df = df.dropna(how='all', axis=1).dropna(how='all', axis=0)
    df.columns = [
        f'Колонка_{i+1}' if 'Unnamed' in str(col) else str(col).strip()
        for i, col in enumerate(df.columns)
    ]
    return remove_total_rows(df)

def remove_total_rows(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df
    mask = df.astype(str).apply(
        lambda col: col.str.lower().str.contains(r'\bитого\b|\bвсего\b|\btotal\b', regex=True)
    ).any(axis=1)
    return df[~mask]

def clean_number_column(series: pd.Series) -> pd.Series:
    cleaned = (
        series.astype(str)
        .str.replace('\xa0', '', regex=False)
        .str.replace(' ', '', regex=False)
        .str.replace(',', '.', regex=False)
    )
    return pd.to_numeric(cleaned, errors='coerce')

def find_col_index(columns: list, keywords: list, fallback_idx: int = 0) -> int:
    for idx, col in enumerate(columns):
        for kw in keywords:
            if kw.lower() in str(col).lower():
                return idx
    return min(fallback_idx, max(0, len(columns) - 1))

def find_sheet_index(sheet_options: list, keywords: list) -> int:
    for idx, s in enumerate(sheet_options):
        for kw in keywords:
            if kw.lower() in s.lower():
                return idx
    return 0

# --- САЙДБАР: ЗАГРУЗКА ФАЙЛА И ВЫБОР ЛИСТОВ ---
st.sidebar.header('1. Источник данных')
uploaded_file = st.sidebar.file_uploader('Загрузите Excel-файл (.xlsx)', type=['xlsx'])

is_admin = st.session_state.get('is_admin', False)
if is_admin:
    st.sidebar.success('Режим администратора активен')

df_dds, df_opiu, df_bal = pd.DataFrame(), pd.DataFrame(), pd.DataFrame()
raw_sheets_dict = {}

if uploaded_file is not None:
    excel_data = pd.ExcelFile(uploaded_file)
    sheets = excel_data.sheet_names

    for s in sheets:
        raw_sheets_dict[s] = read_excel_smart(excel_data, s)

    st.sidebar.success(f'Загружен файл: {uploaded_file.name}')

    # Пользователь сам видит и может поменять, какой лист за какой отчет отвечает
    sheet_choices = ['— Не использовать —'] + sheets
    with st.sidebar.expander('2. Выбор листов для отчетов', expanded=True):
        sel_dds = st.selectbox('Лист для Кэшфлоу (ДДС):', sheet_choices, index=find_sheet_index(sheet_choices, ['ддс', 'cash', 'кэш', 'движ', 'операц', 'выписк']))
        sel_opiu = st.selectbox('Лист для ОПиУ (P&L):', sheet_choices, index=find_sheet_index(sheet_choices, ['опиу', 'pnl', 'p&l', 'прибыл', 'убыт', 'доход']))
        sel_bal = st.selectbox('Лист для Баланса:', sheet_choices, index=find_sheet_index(sheet_choices, ['баланс', 'balance', 'актив', 'осв']))

    if sel_dds != '— Не использовать —':
        df_dds = raw_sheets_dict[sel_dds]
    if sel_opiu != '— Не использовать —':
        df_opiu = raw_sheets_dict[sel_opiu]
    if sel_bal != '— Не использовать —':
        df_bal = raw_sheets_dict[sel_bal]

    if not is_admin:
        file_id = f'{uploaded_file.name}_{uploaded_file.size}_{sel_dds}_{sel_opiu}_{sel_bal}'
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
    st.info('👈 Загрузите Excel-файл в меню слева, чтобы построить графики и провести ИИ-аудит.')
    st.stop()

# --- 4 ВКЛАДКИ ---
tab_dds, tab_opiu, tab_bal, tab_ai = st.tabs([
    '💸 Кэшфлоу (ДДС)',
    '📊 ОПиУ (P&L)',
    '⚖️ Управленческий Баланс',
    '🤖 ИИ-Финансовый директор'
])

# ==========================================
# ВКЛАДКА 1: КЭШФЛОУ (ДДС)
# ==========================================
with tab_dds:
    if df_dds.empty:
        st.info('Выберите лист для ДДС в левом меню в разделе «2. Выбор листов для отчетов».')
    else:
        cols = list(df_dds.columns)
        with st.expander('⚙️ Настроить столбцы ДДС', expanded=False):
            c1, c2, c3, c4 = st.columns(4)
            col_date = c1.selectbox('Дата:', cols, index=find_col_index(cols, ['дата', 'date', 'период'], 0), key='dds_d')
            col_cat = c2.selectbox('Категория:', cols, index=find_col_index(cols, ['категор', 'статья', 'назначен', 'описан'], 1), key='dds_c')
            col_sum = c3.selectbox('Сумма:', cols, index=find_col_index(cols, ['сумм', 'amount', 'итого', 'оборот'], 2), key='dds_s')
            col_type = c4.selectbox('Тип (Приход/Расход):', cols, index=find_col_index(cols, ['тип', 'вид', 'направлен'], 3), key='dds_t')

        clean_dds = pd.DataFrame({
            'Дата': pd.to_datetime(df_dds[col_date], errors='coerce'),
            'Категория': df_dds[col_cat].astype(str),
            'Сумма': clean_number_column(df_dds[col_sum]).abs(),
            'Тип операции': df_dds[col_type].astype(str)
        }).dropna(subset=['Дата', 'Сумма'])

        clean_dds['Месяц'] = clean_dds['Дата'].dt.to_period('M').astype(str)

        in_mask = clean_dds['Тип операции'].str.lower().str.contains('поступ|доход|приход|inflow|plus|\+')
        out_mask = clean_dds['Тип операции'].str.lower().str.contains('выбыт|расход|списан|outflow|minus|\-')

        inflow = clean_dds[in_mask]['Сумма'].sum()
        outflow = clean_dds[out_mask]['Сумма'].sum()
        net_cf = inflow - outflow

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
        st.info('Выберите лист для ОПиУ в левом меню в разделе «2. Выбор листов для отчетов».')
    else:
        cols = list(df_opiu.columns)
        with st.expander('⚙️ Настроить столбцы ОПиУ', expanded=True):
            c1, c2 = st.columns(2)
            col_grp = c1.selectbox('Столбец с названием статьи / группы:', cols, index=find_col_index(cols, ['групп', 'статья', 'наимен', 'раздел', 'тип'], 0), key='opiu_g')
            col_sum = c2.selectbox('Столбец с суммой:', cols, index=find_col_index(cols, ['сумм', 'amount', 'итого', 'оборот'], len(cols) - 1), key='opiu_s')

        df_opiu['Сумма_число'] = clean_number_column(df_opiu[col_sum]).abs()
        df_opiu_clean = df_opiu.dropna(subset=['Сумма_число'])

        grp_lower = df_opiu_clean[col_grp].astype(str).str.lower()
        rev = df_opiu_clean[grp_lower.str.contains('выруч|доход|реализ|продаж')]['Сумма_число'].sum()
        direct_exp = df_opiu_clean[grp_lower.str.contains('прям|себестоим|закуп')]['Сумма_число'].sum()
        indirect_exp = df_opiu_clean[grp_lower.str.contains('косвен|постоян|операц|аренд|фот|зарплат|расход')]['Сумма_число'].sum()
        taxes = df_opiu_clean[grp_lower.str.contains('налог|кпн|ипн|ндс')]['Сумма_число'].sum()

        gross_profit = rev - direct_exp
        net_profit = gross_profit - indirect_exp - taxes
        margin = (net_profit / rev * 100) if rev > 0 else 0

        m1, m2, m3, m4 = st.columns(4)
        m1.metric('Выручка', f'{rev:,.0f}')
        m2.metric('Валовая прибыль', f'{gross_profit:,.0f}')
        m3.metric('Чистая прибыль', f'{net_profit:,.0f}')
