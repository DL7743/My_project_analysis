import io
import pandas as pd
import plotly.express as px
import streamlit as st
from sqlalchemy import create_engine

st.set_page_config(page_title='Универсальный финансовый дашборд', layout='wide')
st.title('Финансовый анализ операций')

# --- ФУНКЦИИ РАБОТЫ С NEON DB ---


def get_neon_engine():
    # Берем ссылку из Secrets и приводим к формату postgresql+psycopg2://
    raw_url = st.secrets["connections"]["neon"]["url"]
    clean_url = raw_url.replace("postgresql://", "postgresql+psycopg2://")
    clean_url = clean_url.replace("postgres://", "postgresql+psycopg2://")
    # Убираем channel_binding, если Neon добавил его в конец ссылки
    if "&channel_binding=require" in clean_url:
        clean_url = clean_url.replace("&channel_binding=require", "")
    return create_engine(clean_url)

@st.cache_data(ttl=600)
def load_data_from_neon(table_name: str) -> pd.DataFrame:
    engine = get_neon_engine()
    return pd.read_sql(f'SELECT * FROM "{table_name}";', con=engine)

def save_to_neon(df_to_save: pd.DataFrame, table_name: str, mode: str = 'replace'):
    engine = get_neon_engine()
    df_to_save.to_sql(
        name=table_name,
        con=engine,
        if_exists=mode,
        index=False
    )


# --- 1. ВЫБОР ИСТОЧНИКА ДАННЫХ ---
st.sidebar.header('1. Источник данных')
data_source = st.sidebar.radio(
    'Откуда брать данные:',
    ['Загрузить Excel (.xlsx)', 'Демо-файл', 'База данных Neon']
)

raw_df = None
table_name = 'operations'  # Имя таблицы в базе по умолчанию

if data_source == 'База данных Neon':
    table_name = st.sidebar.text_input('Имя таблицы в БД:', value='operations')
    if st.sidebar.button('🔄 Обновить данные из БД'):
        st.cache_data.clear()
    try:
        raw_df = load_data_from_neon(table_name)
        st.sidebar.success(f'Загружено строк из БД: {len(raw_df)}')
    except Exception as e:
        st.error(f'Не удалось прочитать таблицу `{table_name}`. Возможно, она еще не создана. Сначала загрузите Excel и нажмите кнопку сохранения в БД.\n\nДетали: {e}')
        st.stop()

elif data_source == 'Загрузить Excel (.xlsx)':
    uploaded_file = st.sidebar.file_uploader('Выберите файл (.xlsx)', type=['xlsx'])
    if uploaded_file is not None:
        raw_df = pd.read_excel(uploaded_file)
        st.sidebar.success(f'Загружен файл: {uploaded_file.name}')
    else:
        st.info('Загрузите Excel-файл в меню слева, чтобы просмотреть аналитику или отправить данные в Neon DB.')
        st.stop()

else:
    try:
        raw_df = pd.read_excel('operacii_kompanii-v4.xlsx')
        st.sidebar.info('Используется демо-файл: operacii_kompanii-v4.xlsx')
    except FileNotFoundError:
        st.error('Демо-файл не найден. Выберите загрузку Excel или Базу данных.')
        st.stop()

# --- 2. НАСТРОЙКА СООТВЕТСТВИЯ СТОЛБЦОВ ---
cols = list(raw_df.columns)

def get_default_index(columns, target_name, fallback=0):
    return columns.index(target_name) if target_name in columns else fallback

with st.sidebar.expander('2. Настройка столбцов таблицы', expanded=False):
    col_date = st.selectbox('Столбец с датой:', cols, index=get_default_index(cols, 'Дата', 0))
    col_cat = st.selectbox('Столбец с категорией:', cols, index=get_default_index(cols, 'Категория', min(1, len(cols) - 1)))
    col_sum = st.selectbox('Столбец с суммой:', cols, index=get_default_index(cols, 'Сумма', min(2, len(cols) - 1)))
    col_type = st.selectbox('Столбец с типом операции:', cols, index=get_default_index(cols, 'Тип операции', min(3, len(cols) - 1)))

# Приводим выбранные столбцы к единому стандарту и очищаем данные
df = pd.DataFrame({
    'Дата': pd.to_datetime(raw_df[col_date], errors='coerce'),
    'Категория': raw_df[col_cat].astype(str),
    'Сумма': pd.to_numeric(raw_df[col_sum], errors='coerce').abs(),
    'Тип операции': raw_df[col_type].astype(str),
})

df = df.dropna(subset=['Дата', 'Сумма'])

# --- БЛОК ЭКСПОРТА В NEON DB (показывается, если открыт Excel или Демо-файл) ---
if data_source != 'База данных Neon':
    with st.sidebar.expander('💾 Отправка в Neon DB', expanded=True):
        target_table = st.text_input('Имя таблицы в Neon:', value='operations')
        write_mode = st.radio(
            'Режим записи:',
            ['replace', 'append'],
            format_func=lambda x: 'Создать / Перезаписать' if x == 'replace' else 'Добавить к существующим'
        )
        if st.button('📤 Сохранить в Neon DB'):
            try:
                with st.spinner('Создание таблицы и загрузка данных...'):
                    save_to_neon(df, target_table, mode=write_mode)
                    st.cache_data.clear()
                st.success(f'Готово! {len(df)} строк записано в таблицу `{target_table}`.')
            except Exception as e:
                st.error(f'Ошибка при записи в БД: {e}')

df['Месяц'] = df['Дата'].dt.to_period('M').astype(str)

# Определяем значения Дохода и Расхода
unique_types = list(df['Тип операции'].unique())
with st.sidebar.expander('3. Значения доходов и расходов', expanded=False):
    income_label = st.selectbox('Что считать доходом:', unique_types, index=get_default_index(unique_types, 'Доход', 0))
    expense_label = st.selectbox('Что считать расходом:', unique_types, index=get_default_index(unique_types, 'Расход', min(1, len(unique_types) - 1)))

# --- 3. ФИЛЬТРЫ ПО МЕСЯЦАМ И КАТЕГОРИЯМ ---
st.sidebar.header('4. Фильтры')
months = sorted(df['Месяц'].unique())
selected_months = st.sidebar.multiselect('Выберите месяцы:', options=months, default=months)

categories = sorted(df['Категория'].unique())
selected_categories = st.sidebar.multiselect('Выберите категории:', options=categories, default=categories)

filtered_df = df[(df['Месяц'].isin(selected_months)) & (df['Категория'].isin(selected_categories))]

if filtered_df.empty:
    st.warning('Нет данных для выбранных фильтров.')
    st.stop()

# --- 4. КЛЮЧЕВЫЕ ПОКАЗАТЕЛИ ---
dohody = filtered_df[filtered_df['Тип операции'] == income_label]
rashody = filtered_df[filtered_df['Тип операции'] == expense_label]

total_rev = dohody['Сумма'].sum()
total_exp = rashody['Сумма'].sum()
net_res = total_rev - total_exp

col1, col2, col3 = st.columns(3)
col1.metric('Общая выручка', f'{total_rev:,.0f}')
col2.metric('Общие расходы', f'{total_exp:,.0f}')
col3.metric('Чистый результат', f'{net_res:,.0f}')

st.divider()

# --- 5. ГРАФИКИ PLOTLY ---
chart_col1, chart_col2 = st.columns(2)

with chart_col1:
    exp_by_cat = rashody.groupby('Категория', as_index=False)['Сумма'].sum().sort_values('Сумма', ascending=True)
    fig_cat = px.bar(
        exp_by_cat, x='Сумма', y='Категория', orientation='h',
        title='Расходы по категориям', text_auto='.2s',
        color='Сумма', color_continuous_scale='Reds'
    )
    fig_cat.update_layout(showlegend=False, yaxis_title='')
    st.plotly_chart(fig_cat, use_container_width=True)

with chart_col2:
    monthly = filtered_df.groupby(['Месяц', 'Тип операции'], as_index=False)['Сумма'].sum()
    fig_month = px.bar(
        monthly, x='Месяц', y='Сумма', color='Тип операции', barmode='group',
        title='Динамика по месяцам', text_auto='.2s',
        color_discrete_map={income_label: '#2ecc71', expense_label: '#e74c3c'}
    )
    st.plotly_chart(fig_month, use_container_width=True)

st.divider()

# --- 6. ВЫГРУЗКА И ПРОСМОТР ОТЧЕТА ---
summary_df = pd.DataFrame({
    'Показатель': ['Общая выручка', 'Общие расходы', 'Чистый денежный результат'],
    'Сумма': [total_rev, total_exp, net_res],
})
cat_export_df = exp_by_cat.sort_values('Сумма', ascending=False)
export_df = filtered_df.drop(columns=['Месяц']).copy()

buffer = io.BytesIO()
with pd.ExcelWriter(buffer, engine='openpyxl', date_format='DD.MM.YYYY') as writer:
    summary_df.to_excel(writer, sheet_name='Общие итоги', index=False)
    cat_export_df.to_excel(writer, sheet_name='Расходы по категориям', index=False)
    export_df.to_excel(writer, sheet_name='Операции', index=False)

st.sidebar.divider()
st.sidebar.download_button(
    label='📥 Скачать отчет в Excel',
    data=buffer.getvalue(),
    file_name='itogovyy_otchet.xlsx',
    mime='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
)

st.subheader('Таблицы итогового отчета')
tab1, tab2, tab3 = st.tabs(['Общие итоги', 'Расходы по категориям', 'Все операции'])

with tab1:
    st.dataframe(summary_df, use_container_width=True, hide_index=True)
with tab2:
    st.dataframe(cat_export_df, use_container_width=True, hide_index=True)
with tab3:
    display_df = filtered_df.drop(columns=['Месяц']).copy()
    display_df['Дата'] = display_df['Дата'].dt.strftime('%d.%m.%Y')
    st.dataframe(display_df, use_container_width=True, hide_index=True)
