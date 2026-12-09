import io
import openpyxl
import pandas as pd
import plotly.express as px
import streamlit as st
from sqlalchemy import create_engine
from google import genai

st.set_page_config(page_title='Финансовый анализ — ТОО «Алатау ПромСнаб»', layout='wide')
st.title('Управленческий финансовый анализ: ОПиУ, Баланс, ОДДС и ИИ')

def get_db_engine():
    raw_url = st.secrets['connections']['neon']['url']
    clean_url = raw_url.replace('postgresql://', 'postgresql+psycopg2://').replace('postgres://', 'postgresql+psycopg2://').replace('&channel_binding=require', '')
    return create_engine(clean_url)

@st.cache_data(ttl=600)
def load_table_from_db(table_name: str) -> pd.DataFrame:
    try:
        return pd.read_sql(f'SELECT * FROM "{table_name}";', con=get_db_engine())
    except Exception:
        return pd.DataFrame()

def save_table_to_db(df_to_save: pd.DataFrame, table_name: str, mode: str = 'replace'):
    if not df_to_save.empty:
        df_to_save.to_sql(name=table_name, con=get_db_engine(), if_exists=mode, index=False)

def read_excel_with_formulas(file_bytes: bytes) -> dict:
    wb = openpyxl.load_workbook(io.BytesIO(file_bytes), data_only=True)
    result_sheets = {}
    for sheet_name in wb.sheetnames:
        ws = wb[sheet_name]
        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            continue
        best_idx = max(range(min(12, len(rows))), key=lambda i: sum(1 for c in rows[i] if c is not None and str(c).strip() != ''))
        headers = [f'Колонка_{j+1}' if (h is None or str(h).strip() == '') else str(h).strip() for j, h in enumerate(rows[best_idx])]
        df = pd.DataFrame(rows[best_idx + 1:], columns=headers).dropna(how='all', axis=0).dropna(how='all', axis=1)
        result_sheets[sheet_name] = df
    return result_sheets

def clean_num(val) -> float:
    if val is None or pd.isna(val):
        return 0.0
    try:
        return float(str(val).replace('\xa0', '').replace(' ', '').replace(',', '.').replace('%', ''))
    except ValueError:
        return 0.0

def get_metric_val(df: pd.DataFrame, year_str: str, keywords: list) -> float:
    if df.empty:
        return 0.0
    name_col = df.columns[0]
    val_cols = [c for c in df.columns if year_str in str(c)]
    if not val_cols:
        return 0.0
    names_lower = df[name_col].astype(str).str.lower().str.strip()
    for kw in keywords:
        matches = df[names_lower.str.contains(kw.lower(), regex=False)]
        if not matches.empty:
            return clean_num(matches.iloc[0][val_cols[0]])
    return 0.0

st.sidebar.header('1. Источник данных')
uploaded_file = st.sidebar.file_uploader('Загрузите файл отчетности (.xlsx)', type=['xlsx'])
is_admin = st.session_state.get('is_admin', False)
if is_admin:
    st.sidebar.success('Режим администратора активен')

df_opiu, df_bal, df_dds, df_kpi = pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), pd.DataFrame()

if uploaded_file is not None:
    raw_sheets = read_excel_with_formulas(uploaded_file.getvalue())
    st.sidebar.success(f'Загружен файл: {uploaded_file.name}')
    for s_name, s_df in raw_sheets.items():
        low = s_name.lower()
        if any(k in low for k in ['опиу', 'прибыл', 'pnl']): df_opiu = s_df
        elif any(k in low for k in ['баланс', 'balance']): df_bal = s_df
        elif any(k in low for k in ['ддс', 'оддс', 'cash']): df_dds = s_df
        elif any(k in low for k in ['мост', 'kpi']): df_kpi = s_df

    s_list = list(raw_sheets.values())
    if df_opiu.empty and len(s_list) >= 1: df_opiu = s_list[0]
    if df_bal.empty and len(s_list) >= 2: df_bal = s_list[1]
    if df_dds.empty and len(s_list) >= 3: df_dds = s_list[2]
    if df_kpi.empty and len(s_list) >= 4: df_kpi = s_list[3]

    if not is_admin:
        file_id = f'{uploaded_file.name}_{uploaded_file.size}'
        if st.session_state.get('last_saved_file') != file_id:
            try:
                for t_df, t_name in [(df_opiu, 'pnl'), (df_bal, 'balance'), (df_dds, 'cashflow'), (df_kpi, 'kpi_bridge')]:
                    save_table_to_db(t_df, t_name, mode='replace')
                st.cache_data.clear()
                st.session_state['last_saved_file'] = file_id
            except Exception:
                pass
else:
    df_opiu, df_bal, df_dds, df_kpi = load_table_from_db('pnl'), load_table_from_db('balance'), load_table_from_db('cashflow'), load_table_from_db('kpi_bridge')

if df_opiu.empty and df_bal.empty and df_dds.empty:
    st.info('👈 Загрузите Excel-файл отчетности в меню слева.')
    st.stop()

years = ['2023', '2024', '2025']
st.sidebar.header('2. Отчетный год')
sel_year = st.sidebar.selectbox('Выберите год:', years, index=2)

tab_opiu, tab_bal, tab_dds, tab_kpi, tab_ai = st.tabs(['📊 ОПиУ', '⚖️ Баланс', '💸 ОДДС', '🌉 Мост и KPI', '🤖 ИИ-Финдиректор'])

with tab_opiu:
    if not df_opiu.empty:
        rev = get_metric_val(df_opiu, sel_year, ['выручка от реализации'])
        cogs = abs(get_metric_val(df_opiu, sel_year, ['себестоимость реализованной']))
        gross = get_metric_val(df_opiu, sel_year, ['валовая прибыль']) or (rev - cogs)
        ebitda = get_metric_val(df_opiu, sel_year, ['ebitda']) or (gross - abs(get_metric_val(df_opiu, sel_year, ['коммерческие расходы'])) - abs(get_metric_val(df_opiu, sel_year, ['административные расходы'])))
        net_inc = get_metric_val(df_opiu, sel_year, ['чистая прибыль'])

        c1, c2, c3, c4 = st.columns(4)
        c1.metric(f'Выручка ({sel_year})', f'{rev:,.0f} тыс. ₸')
        c2.metric('Валовая прибыль', f'{gross:,.0f} тыс. ₸')
        c3.metric('EBITDA', f'{ebitda:,.0f} тыс. ₸')
        c4.metric('Чистая прибыль', f'{net_inc:,.0f} тыс. ₸')

        chart_data = []
        for y in years:
            r_y = get_metric_val(df_opiu, y, ['выручка от реализации'])
            g_y = get_metric_val(df_opiu, y, ['валовая прибыль']) or (r_y - abs(get_metric_val(df_opiu, y, ['себестоимость реализованной'])))
            e_y = get_metric_val(df_opiu, y, ['ebitda'])
            n_y = get_metric_val(df_opiu, y, ['чистая прибыль'])
            chart_data.extend([{'Год': f'{y} г.', 'Показатель': k, 'Сумма': v} for k, v in [('Выручка', r_y), ('Валовая прибыль', g_y), ('EBITDA', e_y), ('Чистая прибыль', n_y)]])
        st.plotly_chart(px.bar(pd.DataFrame(chart_data), x='Год', y='Сумма', color='Показатель', barmode='group', title='Динамика ОПиУ', text_auto='.2s'), use_container_width=True)
        st.dataframe(df_opiu, use_container_width=True, hide_index=True)

with tab_bal:
    if not df_bal.empty:
        b1, b2, b3, b4 = st.columns(4)
        b1.metric(f'Активы (31.12.{sel_year})', f"{get_metric_val(df_bal, sel_year, ['баланс (итого активы)', 'итого активы']):,.0f} тыс. ₸")
        b2.metric('Оборотные активы', f"{get_metric_val(df_bal, sel_year, ['итого краткосрочные активы']):,.0f} тыс. ₸")
        b3.metric('Собственный капитал', f"{get_metric_val(df_bal, sel_year, ['итого собственный капитал']):,.0f} тыс. ₸")
        b4.metric('Денежные средства', f"{get_metric_val(df_bal, sel_year, ['денежные средства']):,.0f} тыс. ₸")

        bal_chart = []
        for y in years:
            for lbl, kws in [('Оборотные активы', ['итого краткосрочные активы']), ('Внеоборотные активы', ['итого долгосрочные активы']), ('Собственный капитал', ['итого собственный капитал']), ('Обязательства', ['итого долгосрочные обязательства'])]:
                bal_chart.append({'Дата': f'31.12.{y}', 'Раздел': lbl, 'Сумма': get_metric_val(df_bal, y, kws)})
        st.plotly_chart(px.bar(pd.DataFrame(bal_chart), x='Дата', y='Сумма', color='Раздел', barmode='group', title='Структура Баланса', text_auto='.2s'), use_container_width=True)
        st.dataframe(df_bal, use_container_width=True, hide_index=True)
with tab_dds:
    if not df_dds.empty:
        d1, d2, d3, d4 = st.columns(4)
        d1.metric(f'Операционный поток ({sel_year})', f"{get_metric_val(df_dds, sel_year, ['чистый денежный поток от операционной']):,.0f} тыс. ₸")
        d2.metric('Инвестиционный поток', f"{get_metric_val(df_dds, sel_year, ['чистый денежный поток от инвестиционной']):,.0f} тыс. ₸")
        d3.metric('Финансовый поток', f"{get_metric_val(df_dds, sel_year, ['чистый денежный поток от финансовой']):,.0f} тыс. ₸")
        d4.metric('Свободный поток (FCFF)', f"{get_metric_val(df_dds, sel_year, ['свободный денежный поток фирмы']):,.0f} тыс. ₸")

        cf_chart = []
        for y in years:
            for lbl, kws in [('Операционный (OCF)', ['чистый денежный поток от операционной']), ('Инвестиционный (ICF)', ['чистый денежный поток от инвестиционной']), ('Финансовый (FCF)', ['чистый денежный поток от финансовой'])]:
                cf_chart.append({'Год': f'{y} г.', 'Вид деятельности': lbl, 'Сумма': get_metric_val(df_dds, y, kws)})
        st.plotly_chart(px.bar(pd.DataFrame(cf_chart), x='Год', y='Сумма', color='Вид деятельности', barmode='group', title='Денежные потоки (ОДДС)', text_auto='.2s'), use_container_width=True)
        st.dataframe(df_dds, use_container_width=True, hide_index=True)

with tab_kpi:
    if df_kpi.empty:
        st.info('Лист с мостом ОПиУ-ОДДС и KPI не найден в файле.')
    else:
        st.subheader('Сверка прибыли и денежного потока + Финансовые коэффициенты')
        st.dataframe(df_kpi, use_container_width=True, hide_index=True)

with tab_ai:
    st.subheader('Анализ отчетности с помощью ИИ')
    api_key = st.secrets.get('ai', {}).get('gemini_api_key', '')
    ai_blocks = [f'=== {title} ===\n{t_df.to_string(index=False)}' for title, t_df in [('ОПиУ', df_opiu), ('БАЛАНС', df_bal), ('ОДДС', df_dds), ('МОСТ И KPI', df_kpi)] if not t_df.empty]

    if not api_key:
        st.error('❌ API-ключ ИИ не найден! Добавьте в Secrets:\n\n[ai]\ngemini_api_key = "ваш_ключ"')
    elif not ai_blocks:
        st.warning('Нет данных для анализа. Загрузите файл в меню слева.')
    else:
        full_data_text = '\n\n'.join(ai_blocks)
        if st.button('🔍 Сформировать полный финансовый аудит за 2023–2025 гг.', type='primary'):
            with st.spinner('ИИ анализирует отчетность компании...'):
                prompt = f"""Ты — опытный финансовый директор. Проанализируй отчетность компании (ОПиУ, Баланс, ОДДС, Мост KPI) за 2023–2025 гг. (тыс. тенге). Дай четкий отчет на русском языке:
                1. Динамика роста выручки, валовой рентабельности, EBITDA и чистой прибыли.
                2. Мост ОПиУ -> ОДДС: почему операционный поток отличается от чистой прибыли (дебиторка, запасы, кредиторка).
                3. Финансовая устойчивость по Балансу: ликвидность, долговая нагрузка и собственный капитал.
                4. Главные риски и 3 конкретные управленческие рекомендации.\n\nДанные:\n{full_data_text}"""
                try:
                    client = genai.Client(api_key=api_key)
                    try:
                        response = client.models.generate_content(model='gemini-2.5-flash', contents=prompt)
                    except Exception:
                        response = client.models.generate_content(model='gemini-2.0-flash', contents=prompt)
                    st.session_state['ai_audit_result'] = response.text
                except Exception as e:
                    st.error(f'❌ Ошибка при обращении к ИИ: {e}')

        if 'ai_audit_result' in st.session_state:
            st.markdown(st.session_state['ai_audit_result'])

        st.divider()
        user_q = st.text_input('Задайте любой вопрос по отчетности:')
        if st.button('Спросить ИИ') and user_q.strip():
            with st.spinner('Анализирую...'):
                try:
                    client = genai.Client(api_key=api_key)
                    q_resp = client.models.generate_content(model='gemini-2.5-flash', contents=f'Опираясь строго на эти данные:\n{full_data_text}\n\nОтветь на вопрос: {user_q}')
                    st.info(q_resp.text)
                except Exception as e:
                    st.error(f'❌ Ошибка: {e}')

st.sidebar.divider()
with st.sidebar.expander('🔐 Режим администратора', expanded=is_admin):
    if not is_admin:
        pwd_input = st.text_input('Пароль:', type='password', key='admin_pwd_field')
        if st.button('Войти'):
            if pwd_input == st.secrets.get('admin', {}).get('password', 'admin123'):
                st.session_state['is_admin'] = True
                st.rerun()
            else:
                st.error('Неверный пароль')
    else:
        write_mode = st.radio('Режим записи:', ['replace', 'append'], format_func=lambda x: 'Перезаписать' if x == 'replace' else 'Добавить')
        if st.button('📤 Сохранить все отчеты в Neon DB'):
            try:
                for t_df, t_name in [(df_opiu, 'pnl'), (df_bal, 'balance'), (df_dds, 'cashflow'), (df_kpi, 'kpi_bridge')]:
                    save_table_to_db(t_df, t_name, mode=write_mode)
                st.cache_data.clear()
                st.success('Все 4 таблицы сохранены в Neon DB!')
            except Exception as e:
                st.error(f'Ошибка БД: {e}')
        if st.button('Выйти из режима админа'):
            st.session_state['is_admin'] = False
            st.rerun()
