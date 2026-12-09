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

def get_val(df: pd.DataFrame, year_str: str, keywords: list) -> float:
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

# --- МАТЕМАТИЧЕСКИЙ ДВИЖОК РАСЧЕТА ПОКАЗАТЕЛЕЙ ИЗ БАЗОВЫХ СТРОК ---
def compute_financial_model(df_opiu: pd.DataFrame, df_bal: pd.DataFrame, df_dds: pd.DataFrame) -> dict:
    model = {}
    years = ['2022', '2023', '2024', '2025']

    # 1. Расчет ОПиУ (2023-2025)
    for y in ['2023', '2024', '2025']:
        rev = get_val(df_opiu, y, ['выручка от реализации'])
        cogs = abs(get_val(df_opiu, y, ['себестоимость реализованной']))
        gross = get_val(df_opiu, y, ['валовая прибыль']) or (rev - cogs)
        comm = abs(get_val(df_opiu, y, ['коммерческие расходы']))
        admin = abs(get_val(df_opiu, y, ['административные расходы']))
        opex = comm + admin
        ebitda = get_val(df_opiu, y, ['ebitda']) or (gross - opex)
        da = abs(get_val(df_opiu, y, ['амортизация основных средств']))
        ebit = ebitda - da
        fin_inc = get_val(df_opiu, y, ['процентные доходы'])
        fin_exp = abs(get_val(df_opiu, y, ['процентные расходы']))
        fx = get_val(df_opiu, y, ['курсовые разницы'])
        ebt = ebit + fin_inc - fin_exp + fx
        tax = round(ebt * 0.20, 1) if ebt > 0 else 0.0
        net_inc = get_val(df_opiu, y, ['чистая прибыль']) or (ebt - tax)
        model[y] = {'rev': rev, 'cogs': cogs, 'gross': gross, 'opex': opex, 'ebitda': ebitda, 'da': da, 'ebit': ebit, 'fin_inc': fin_inc, 'fin_exp': fin_exp, 'ebt': ebt, 'tax': tax, 'net_inc': net_inc}

    # 2. Расчет Баланса и ОДДС последовательно от базы 2022 года
    cash_prev = get_val(df_bal, '2022', ['денежные средства'])
    acc_da_prev = abs(get_val(df_bal, '2022', ['накопленная амортизация']))
    ret_earn_prev = get_val(df_bal, '2022', ['нераспределенная прибыль'])

    for idx, y in enumerate(['2023', '2024', '2025']):
        y_prev = years[idx]
        m = model[y]

        # Изменения оборотного капитала
        d_ar = -(get_val(df_bal, y, ['дебиторская задолженность']) - get_val(df_bal, y_prev, ['дебиторская задолженность']))
        d_inv = -(get_val(df_bal, y, ['товарно-материальные запасы']) - get_val(df_bal, y_prev, ['товарно-материальные запасы']))
        d_adv_out = -(get_val(df_bal, y, ['авансы выданные']) - get_val(df_bal, y_prev, ['авансы выданные']))
        d_ap = get_val(df_bal, y, ['кредиторская задолженность']) - get_val(df_bal, y_prev, ['кредиторская задолженность'])
        d_tax_pay = get_val(df_bal, y, ['задолженность по налогам']) - get_val(df_bal, y_prev, ['задолженность по налогам'])
        d_adv_in = get_val(df_bal, y, ['авансы полученные']) - get_val(df_bal, y_prev, ['авансы полученные'])
        d_dtl = get_val(df_bal, y, ['отложенные налоговые обязательства']) - get_val(df_bal, y_prev, ['отложенные налоговые обязательства'])

        d_nwc = d_ar + d_inv + d_adv_out + d_ap + d_tax_pay + d_adv_in
        ocf = get_val(df_dds, y, ['чистый денежный поток от операционной']) or (m['net_inc'] + m['da'] + d_dtl + d_nwc)

        # Инвестиционный поток
        capex = -(get_val(df_bal, y, ['основные средства и нма (первоначальная']) - get_val(df_bal, y_prev, ['основные средства и нма (первоначальная']))
        d_lt_fin = -(get_val(df_bal, y, ['долгосрочные финансовые вложения']) - get_val(df_bal, y_prev, ['долгосрочные финансовые вложения']))
        icf = get_val(df_dds, y, ['чистый денежный поток от инвестиционной']) or (capex + d_lt_fin)

        # Финансовый поток
        new_loans = get_val(df_dds, y, ['поступления от привлечения'])
        d_lt_debt = get_val(df_bal, y, ['долгосрочные банковские займы']) - get_val(df_bal, y_prev, ['долгосрочные банковские займы'])
        d_st_debt = get_val(df_bal, y, ['краткосрочные займы']) - get_val(df_bal, y_prev, ['краткосрочные займы'])
        divs = -abs(get_val(df_dds, y, ['дивиденды, выплаченные']))
        fcf = get_val(df_dds, y, ['чистый денежный поток от финансовой']) or (d_lt_debt + d_st_debt + divs)

        net_cf = ocf + icf + fcf
        fcff = ocf + capex
        cash_end = get_val(df_bal, y, ['денежные средства']) or (cash_prev + net_cf)

        # Баланс на конец года
        cur_assets = cash_end + get_val(df_bal, y, ['дебиторская задолженность']) + get_val(df_bal, y, ['товарно-материальные запасы']) + get_val(df_bal, y, ['авансы выданные'])
        acc_da = abs(get_val(df_bal, y, ['накопленная амортизация'])) or (acc_da_prev + m['da'])
        net_ppe = get_val(df_bal, y, ['основные средства и нма (первоначальная']) - acc_da
        lt_assets = net_ppe + get_val(df_bal, y, ['долгосрочные финансовые вложения'])
        tot_assets = get_val(df_bal, y, ['баланс (итого активы)']) or (cur_assets + lt_assets)

        res_cap = get_val(df_bal, y, ['резервный капитал'])
        d_res = res_cap - get_val(df_bal, y_prev, ['резервный капитал'])
        ret_earn = get_val(df_bal, y, ['нераспределенная прибыль']) or (ret_earn_prev + m['net_inc'] + divs - d_res)
        equity = get_val(df_bal, y, ['уставный капитал']) + res_cap + ret_earn
        lt_liab = get_val(df_bal, y, ['долгосрочные банковские займы']) + get_val(df_bal, y, ['отложенные налоговые обязательства'])
        st_liab = get_val(df_bal, y, ['краткосрочные займы']) + get_val(df_bal, y, ['кредиторская задолженность']) + get_val(df_bal, y, ['задолженность по налогам']) + get_val(df_bal, y, ['авансы полученные'])
        tot_passives = equity + lt_liab + st_liab

        model[y].update({
            'ocf': ocf, 'icf': icf, 'fcf': fcf, 'net_cf': net_cf, 'fcff': fcff, 'd_nwc': d_nwc,
            'cash_end': cash_end, 'cur_assets': cur_assets, 'lt_assets': lt_assets, 'tot_assets': tot_assets,
            'equity': equity, 'lt_liab': lt_liab, 'st_liab': st_liab, 'tot_passives': tot_passives
        })
        cash_prev, acc_da_prev, ret_earn_prev = cash_end, acc_da, ret_earn

    return model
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

fin_model = compute_financial_model(df_opiu, df_bal, df_dds)
years = ['2023', '2024', '2025']
st.sidebar.header('2. Отчетный год')
sel_year = st.sidebar.selectbox('Выберите год:', years, index=2)
cur = fin_model[sel_year]

tab_opiu, tab_bal, tab_dds, tab_kpi, tab_ai = st.tabs(['📊 ОПиУ', '⚖️ Баланс', '💸 ОДДС', '🌉 Мост и KPI', '🤖 ИИ-Финдиректор'])

with tab_opiu:
    c1, c2, c3, c4 = st.columns(4)
    c1.metric(f'Выручка ({sel_year} г.)', f"{cur['rev']:,.0f} тыс. ₸")
    c2.metric('Валовая прибыль', f"{cur['gross']:,.0f} тыс. ₸")
    c3.metric('EBITDA', f"{cur['ebitda']:,.0f} тыс. ₸")
    c4.metric('Чистая прибыль', f"{cur['net_inc']:,.0f} тыс. ₸")

    chart_data = []
    for y in years:
        m_y = fin_model[y]
        chart_data.extend([
            {'Год': f'{y} г.', 'Показатель': 'Выручка', 'Сумма': m_y['rev']},
            {'Год': f'{y} г.', 'Показатель': 'Валовая прибыль', 'Сумма': m_y['gross']},
            {'Год': f'{y} г.', 'Показатель': 'EBITDA', 'Сумма': m_y['ebitda']},
            {'Год': f'{y} г.', 'Показатель': 'Чистая прибыль', 'Сумма': m_y['net_inc']},
        ])
    st.plotly_chart(px.bar(pd.DataFrame(chart_data), x='Год', y='Сумма', color='Показатель', barmode='group', title='Динамика ключевых показателей ОПиУ (тыс. тенге)', text_auto='.2s'), use_container_width=True)
    st.dataframe(df_opiu, use_container_width=True, hide_index=True)

with tab_bal:
    b1, b2, b3, b4 = st.columns(4)
    b1.metric(f'Всего Активы (31.12.{sel_year})', f"{cur['tot_assets']:,.0f} тыс. ₸")
    b2.metric('Оборотные активы', f"{cur['cur_assets']:,.0f} тыс. ₸")
    b3.metric('Собственный капитал', f"{cur['equity']:,.0f} тыс. ₸")
    b4.metric('Денежные средства', f"{cur['cash_end']:,.0f} тыс. ₸")

    bal_chart = []
    for y in years:
        m_y = fin_model[y]
        bal_chart.extend([
            {'Дата': f'31.12.{y}', 'Раздел': 'Оборотные активы', 'Сумма': m_y['cur_assets']},
            {'Дата': f'31.12.{y}', 'Раздел': 'Внеоборотные активы', 'Сумма': m_y['lt_assets']},
            {'Дата': f'31.12.{y}', 'Раздел': 'Собственный капитал', 'Сумма': m_y['equity']},
            {'Дата': f'31.12.{y}', 'Раздел': 'Обязательства (всего)', 'Сумма': m_y['lt_liab'] + m_y['st_liab']},
        ])
    st.plotly_chart(px.bar(pd.DataFrame(bal_chart), x='Дата', y='Сумма', color='Раздел', barmode='group', title='Структура Баланса в динамике (тыс. тенге)', text_auto='.2s'), use_container_width=True)
    st.dataframe(df_bal, use_container_width=True, hide_index=True)

with tab_dds:
    d1, d2, d3, d4 = st.columns(4)
    d1.metric(f'Операционный поток ({sel_year})', f"{cur['ocf']:,.0f} тыс. ₸")
    d2.metric('Инвестиционный поток', f"{cur['icf']:,.0f} тыс. ₸")
    d3.metric('Финансовый поток', f"{cur['fcf']:,.0f} тыс. ₸")
    d4.metric('Свободный поток (FCFF)', f"{cur['fcff']:,.0f} тыс. ₸")

    cf_chart = []
    for y in years:
        m_y = fin_model[y]
        cf_chart.extend([
            {'Год': f'{y} г.', 'Вид деятельности': 'Операционный (OCF)', 'Сумма': m_y['ocf']},
            {'Год': f'{y} г.', 'Вид деятельности': 'Инвестиционный (ICF)', 'Сумма': m_y['icf']},
            {'Год': f'{y} г.', 'Вид деятельности': 'Финансовый (FCF)', 'Сумма': m_y['fcf']},
        ])
    st.plotly_chart(px.bar(pd.DataFrame(cf_chart), x='Год', y='Сумма', color='Вид деятельности', barmode='group', title='Денежные потоки (ОДДС, тыс. тенге)', text_auto='.2s'), use_container_width=True)
    st.dataframe(df_dds, use_container_width=True, hide_index=True)

with tab_kpi:
    st.subheader('Сводная таблица вычисленных показателей за 2023–2025 гг. (тыс. тенге)')
    summary_df = pd.DataFrame({
        'Показатель': ['Выручка', 'Валовая прибыль', 'EBITDA', 'Чистая прибыль', 'Операционный денежный поток (OCF)', 'Свободный денежный поток (FCFF)', 'Остаток денег на конец года', 'Всего Активы', 'Собственный капитал'],
        '2023 г.': [fin_model['2023'][k] for k in ['rev', 'gross', 'ebitda', 'net_inc', 'ocf', 'fcff', 'cash_end', 'tot_assets', 'equity']],
        '2024 г.': [fin_model['2024'][k] for k in ['rev', 'gross', 'ebitda', 'net_inc', 'ocf', 'fcff', 'cash_end', 'tot_assets', 'equity']],
        '2025 г.': [fin_model['2025'][k] for k in ['rev', 'gross', 'ebitda', 'net_inc', 'ocf', 'fcff', 'cash_end', 'tot_assets', 'equity']],
    })
    st.dataframe(summary_df, use_container_width=True, hide_index=True)

with tab_ai:
    st.subheader('Анализ отчетности с помощью ИИ')
    api_key = st.secrets.get('ai', {}).get('gemini_api_key', '')

    # Передаем ИИ и вычисленные сводные показатели, и исходные таблицы
    calc_summary_text = summary_df.to_string(index=False)
    raw_blocks = [f'=== {title} ===\n{t_df.to_string(index=False)}' for title, t_df in [('ОПиУ', df_opiu), ('БАЛАНС', df_bal), ('ОДДС', df_dds)] if not t_df.empty]
    full_data_text = f'=== РАССЧИТАННЫЕ ИТОГОВЫЕ ПОКАЗАТЕЛИ (тыс. тенге) ===\n{calc_summary_text}\n\n' + '\n\n'.join(raw_blocks)

    if not api_key:
        st.error('❌ API-ключ ИИ не найден! Добавьте в Secrets:\n\n[ai]\ngemini_api_key = "ваш_ключ"')
    else:
        if st.button('🔍 Сформировать полный финансовый аудит за 2023–2025 гг.', type='primary'):
            with st.spinner('ИИ анализирует отчетность компании...'):
                prompt = f"""Ты — опытный финансовый директор. Проанализируй отчетность компании ТОО «Алатау ПромСнаб» за 2023–2025 гг. (в тыс. тенге). Дай четкий, профессиональный отчет на русском языке:
                1. Динамика роста выручки, валовой рентабельности, EBITDA и чистой прибыли.
                2. Мост ОПиУ -> ОДДС: почему операционный денежный поток (OCF) отличается от чистой прибыли (влияние роста дебиторки, запасов и кредиторки).
                3. Финансовая устойчивость по Балансу: ликвидность, долговая нагрузка и рост собственного капитала.
                4. Главные финансовые риски и 3 конкретные рекомендации на 2026 год.\n\nДанные:\n{full_data_text}"""
                try:
                    client = genai.Client(api_key=api_key)
                    response = client.models.generate_content(model='gemini-3.8-flash', contents=prompt)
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
                    q_resp = client.models.generate_content(model='gemini-3.8-flash', contents=f'Опираясь строго на эти данные компании:\n{full_data_text}\n\nОтветь на вопрос: {user_q}')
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
                for t_df, t_name in [(df_opiu, 'pnl'), (df_bal, 'balance'), (df_dds, 'cashflow'), (summary_df, 'kpi_bridge')]:
                    save_table_to_db(t_df, t_name, mode=write_mode)
                st.cache_data.clear()
                st.success('Все 4 таблицы сохранены в Neon DB!')
            except Exception as e:
                st.error(f'Ошибка БД: {e}')
        if st.button('Выйти из режима админа'):
            st.session_state['is_admin'] = False
            st.rerun()
