import io
import pandas as pd
import plotly.express as px
import streamlit as st
from sqlalchemy import create_engine, text

st.set_page_config(page_title='Финансовый анализ операций', layout='wide')
st.title('Финансовый анализ операций')

# --- ФУНКЦИИ ПОДКЛЮЧЕНИЯ К NEON DB ---
def get_db_engine():
    raw_url = st.secrets['connections']['neon']['url']
    clean_url = raw_url.replace('postgresql://', 'postgresql+psycopg2://')
    clean_url = clean_url.replace('postgres://', 'postgresql+psycopg2://')
    if '&channel_binding=require' in clean_url:
        clean_url = clean_url.replace('&channel_binding=require', '')
    return create_engine(clean_url)

@st.cache_data(ttl=600)
def load_from_db(table_name: str = 'operations') -> pd.DataFrame:
    engine = get_db_engine()
    return pd.read_sql(f'SELECT * FROM "{table_name}";', con=engine)

def save_to_db(df_to_save: pd.DataFrame, table_name: str = 'operations', mode: str = 'append'):
    engine = get_db_engine()
    df_to_save.to_sql(
        name=table_name,
        con=engine,
        if_exists=mode,
        index=False
    )

def clear_db_table(table_name: str = 'operations'):
    engine = get_db_engine()
    with engine.begin() as conn:
        conn.execute(text(f'DROP TABLE IF EXISTS "{table_name}";'))

# --- ПРОВЕРКА АВТОРИЗАЦИИ АДМИНИСТРАТОРА ---
st.sidebar.header('Загрузка данных')
uploaded_file = st.sidebar.file_uploader('Загрузите Excel-файл (.xlsx)', type=['xlsx'])

# Временная проверка пароля из session_state (сам виджет ввода отрисуем внизу сайдбара)
is_admin = st.session_state.get('is_admin', False)

raw_df = pd.DataFrame()
data_source_mode = 'Авто'
target_table = 'operations'

# Если включен режим администратора, даем выбрать источник данных
if is_admin:
    st.sidebar.success('Вы вошли как администратор')
    data_source_mode = st.sidebar.radio(
        'Источник данных (Админ):',
        ['Авто (Excel -> БД)', 'Только База данных Neon']
    )
    target_table = st.sidebar.text_input('Таблица в Neon DB:', value='operations')

# --- ЗАГРУЗКА ДАННЫХ ---
if is_admin and data_source_mode == 'Только База данных Neon':
    try:
        raw_df = load_from_db(target_table)
        st.sidebar.info(f'Загружено строк из БД: {len(raw_df)}')
    except Exception as e:
        st.error(f'Ошибка чтения таблицы `{target_table}`: {e}')
        st.stop()
else:
    if uploaded_file is not None:
        raw_df = pd.read_excel(uploaded_file)
        st.sidebar.success(f'Файл «{uploaded_file.name}» обработан')
    else:
        try:
            raw_df = load_from_db(target_table)
        except Exception:
            raw_df = pd.DataFrame()

        if raw_df.empty:
            try:
                raw_df = pd.read_excel('operacii_kompanii-v4.xlsx')
            except FileNotFoundError:
                st.info('👈 Пожалуйста, загрузите Excel-файл с операциями в меню слева.')
                st.stop()

# --- ОЧИСТКА И СТАНДАРТИЗАЦИЯ СТОЛБЦОВ ---
cols = list(raw_df.columns)

def find_col(columns, target_name, fallback_idx):
    return target_name if target_name in columns else columns[min(fallback_idx, len(columns) - 1)]

col_date = find_col(cols, 'Дата', 0)
col_cat = find_col(cols, 'Категория', 1)
col_sum = find_col(cols, 'Сумма', 2)
col_type = find_col(cols, 'Тип операции', 3)

df = pd.DataFrame({
    'Дата': pd.to_datetime(raw_df[col_date], errors='coerce'),
    'Категория': raw_df[col_cat].astype(str),
    'Сумма': pd.to_numeric(raw_df[col_sum], errors='coerce').abs(),
    'Тип операции': raw_df[col_type].astype(str),
}).dropna(subset=['Дата', 'Сумма'])

# Автоматическое фоновое сохранение для обычных пользователей при загрузке нового Excel
if not is_admin and uploaded_file is not None:
    file_id = f'{uploaded_file.name}_{uploaded_file.size}'
    if st.session_state.get('last_saved_file') != file_id:
        try:
            save_to_db(df, table_name='operations', mode='append')
            st.cache_data.clear()
            st.session_state['last_saved_file'] = file_id
        except Exception:
            pass

df['Месяц'] = df['Дата'].dt.to_period('M').astype(str)

# --- ФИЛЬТРЫ ---
st.sidebar.header('Фильтры')
months = sorted(df['Месяц'].unique())
selected_months = st.sidebar.multiselect('Период (месяцы):', options=months, default=months)

categories = sorted(df['Категория'].unique())
selected_categories = st.sidebar.multiselect('Категории:', options=categories, default=categories)

filtered_df = df[(df['Месяц'].isin(selected_months)) & (df['Категория'].isin(selected_categories))]

if filtered_df.empty:
    st.warning('Нет данных для выбранных фильтров.')
    st.stop()

# --- КЛЮЧЕВЫЕ ПОКАЗАТЕЛИ ---
income_label = 'Доход'
expense_label = 'Расход'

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

# --- ГРАФИКИ ---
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

# --- ВЫГРУЗКА И ПРОСМОТР ОТЧЕТА ---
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

# --- СКРЫТЫЙ БЛОК УПРАВЛЕНИЯ NEON DB ДЛЯ АДМИНИСТРАТОРА ---
st.sidebar.divider()
with st.sidebar.expander('🔐 Режим администратора', expanded=is_admin):
    if not is_admin:
        pwd_input = st.text_input('Пароль:', type='password', key='admin_pwd_field')
        if st.button('Войти'):
            correct_pwd = st.secrets.get('admin', {}).get('password', 'admin123')
            if pwd_input == correct_pwd:
                st.session_state['is_admin'] = True
                st.rerun()
            else:
                st.error('Неверный пароль')
    else:
        st.markdown('**Управление Neon DB**')
        write_mode = st.radio(
            'Режим записи:',
            ['replace', 'append'],
            format_func=lambda x: 'Создать / Перезаписать' if x == 'replace' else 'Добавить к существующим'
        )
        if st.button('📤 Записать текущие данные в БД'):
            try:
                clean_to_save = df.drop(columns=['Месяц'])
                save_to_db(clean_to_save, table_name=target_table, mode=write_mode)
                st.cache_data.clear()
                st.success(f'Успешно записано {len(clean_to_save)} строк в `{target_table}`.')
            except Exception as e:
                st.error(f'Ошибка записи: {e}')

        if st.button('🔄 Сбросить кэш БД'):
            st.cache_data.clear()
            st.info('Кэш очищен.')

        if st.button('🗑️ Удалить таблицу из БД'):
            try:
                clear_db_table(target_table)
                st.cache_data.clear()
                st.warning(f'Таблица `{target_table}` удалена.')
            except Exception as e:
                st.error(f'Ошибка удаления: {e}')

        if st.button('Выйти из режима админа'):
            st.session_state['is_admin'] = False
            st.rerun()
