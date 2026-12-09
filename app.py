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
        best_idx = 0
        for i, r in enumerate(rows[:20]):
            row_text = ' '.join(str(c) for c in r if c is not None)
            if '2023' in row_text and '2024' in row_text:
                best_idx = i
                break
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

def set_cell_val(df: pd.DataFrame, year_str: str, keywords: list, value: float):
    if df.empty:
        return
    name_col = df.columns[0]
    val_cols = [c for c in df.columns if year_str in str(c)]
    if not val_cols:
        return
    val_col = val_cols[0]
    names_lower = df[name_col].astype(str).str.lower().str.strip()
    for kw in keywords:
        matches = df[names_lower.str.contains(kw.lower(), regex=False)]
        if not matches.empty:
            idx = matches.index[0]
            if pd.isna(df.at[idx, val_col]) or clean_num(df.at[idx, val_col]) == 0.0:
                df.at[idx, val_col] = round(value, 1)
            break

def compute_financial_model(df_opiu: pd.DataFrame, df_bal: pd.DataFrame, df_dds: pd.DataFrame) -> dict:
    model = {}
    years = ['2022', '2023', '2024', '2025']

    for y in ['2023', '2024', '2025']:
        rev = get_val(df_opiu, y, ['выручка от реализации'])
        cogs = abs(get_val(df_opiu, y, ['себестоимость реализованной']))
        gross = rev - cogs
        comm = abs(get_val(df_opiu, y, ['коммерческие расходы']))
        admin = abs(get_val(df_opiu, y, ['административные расходы']))
        opex = comm + admin
        ebitda = gross - opex
        da = abs(get_val(df_opiu, y, ['амортизация основных средств']))
        ebit = ebitda - da
        fin_inc = get_val(df_opiu, y, ['процентные доходы'])
        fin_exp = abs(get_val(df_opiu, y, ['процентные расходы']))
        fx = get_val(df_opiu, y, ['курсовые разницы'])
        ebt = ebit + fin_inc - fin_exp + fx
        tax = round(ebt * 0.20, 1) if ebt > 0 else 0.0
        net_inc = ebt - tax

        set_cell_val(df_opiu, y, ['валовая прибыль'], gross)
        set_cell_val(df_opiu, y, ['валовая рентабельность'], (gross / rev * 100) if rev else 0)
        set_cell_val(df_opiu, y, ['итого операционные расходы'], -opex)
        set_cell_val(df_opiu, y, ['ebitda'], ebitda)
        set_cell_val(df_opiu, y, ['рентабельность по ebitda'], (ebitda / rev * 100) if rev else 0)
        set_cell_val(df_opiu, y, ['операционная прибыль (ebit)'], ebit)
        set_cell_val(df_opiu, y, ['прибыль до налогообложения'], ebt)
        set_cell_val(df_opiu, y, ['корпоративный подоходный налог'], -tax)
        set_cell_val(df_opiu, y, ['чистая прибыль'], net_inc)
        set_cell_val(df_opiu, y, ['чистая рентабельность'], (net_inc / rev * 100) if rev else 0)

        model[y] = {'rev': rev, 'cogs': cogs, 'gross': gross, 'opex': opex, 'ebitda': ebitda, 'da': da, 'ebit': ebit, 'fin_inc': fin_inc, 'fin_exp': fin_exp, 'ebt': ebt, 'tax': tax, 'net_inc': net_inc}
    cash_prev = get_val(df_bal, '2022', ['денежные средства'])
    acc_da_prev = abs(get_val(df_bal, '2022', ['накопленная амортизация']))
    ret_earn_prev = get_val(df_bal, '2022', ['нераспределенная прибыль'])

    cur_22 = cash_prev + get_val(df_bal, '2022', ['дебиторская задолженность']) + get_val(df_bal, '2022', ['товарно-материальные запасы']) + get_val(df_bal, '2022', ['авансы выданные'])
    ppe_22 = get_val(df_bal, '2022', ['основные средства и нма (первоначальная']) - acc_da_prev
    lt_22 = ppe_22 + get_val(df_bal, '2022', ['долгосрочные финансовые вложения'])
    set_cell_val(df_bal, '2022', ['итого краткосрочные активы'], cur_22)
    set_cell_val(df_bal, '2022', ['остаточная стоимость ос'], ppe_22)
    set_cell_val(df_bal, '2022', ['итого долгосрочные активы'], lt_22)
    set_cell_val(df_bal, '2022', ['баланс (итого активы)'], cur_22 + lt_22)

    eq_22 = get_val(df_bal, '2022', ['уставный капитал']) + get_val(df_bal, '2022', ['резервный капитал']) + ret_earn_prev
    ltl_22 = get_val(df_bal, '2022', ['долгосрочные банковские займы']) + get_val(df_bal, '2022', ['отложенные налоговые обязательства'])
    stl_22 = get_val(df_bal, '2022', ['краткосрочные займы']) + get_val(df_bal, '2022', ['кредиторская задолженность']) + get_val(df_bal, '2022', ['задолженность по налогам']) + get_val(df_bal, '2022', ['авансы полученные'])
    set_cell_val(df_bal, '2022', ['итого собственный капитал'], eq_22)
    set_cell_val(df_bal, '2022', ['итого долгосрочные обязательства'], ltl_22)
    set_cell_val(df_bal, '2022', ['итого краткосрочные обязательства'], stl_22)
    set_cell_val(df_bal, '2022', ['баланс (итого капитал'], eq_22 + ltl_22 + stl_22)

    for idx, y in enumerate(['2023', '2024', '2025']):
        y_prev = years[idx]
        m = model[y]

        d_ar = -(get_val(df_bal, y, ['дебиторская задолженность']) - get_val(df_bal, y_prev, ['дебиторская задолженность']))
        d_inv = -(get_val(df_bal, y, ['товарно-материальные запасы']) - get_val(df_bal, y_prev, ['товарно-материальные запасы']))
        d_adv_out = -(get_val(df_bal, y, ['авансы выданные']) - get_val(df_bal, y_prev, ['авансы выданные']))
        d_ap = get_val(df_bal, y, ['кредиторская задолженность']) - get_val(df_bal, y_prev, ['кредиторская задолженность'])
        d_tax_pay = get_val(df_bal, y, ['задолженность по налогам']) - get_val(df_bal, y_prev, ['задолженность по налогам'])
        d_adv_in = get_val(df_bal, y, ['авансы полученные']) - get_val(df_bal, y_prev, ['авансы полученные'])
        d_dtl = get_val(df_bal, y, ['отложенные налоговые обязательства']) - get_val(df_bal, y_prev, ['отложенные налоговые обязательства'])

        ocf_before_wc = m['net_inc'] + m['da'] + m['tax'] + m['fin_exp'] - m['fin_inc'] + d_dtl
        d_nwc = d_ar + d_inv + d_adv_out + d_ap + d_tax_pay + d_adv_in
        ocf_before_tax = ocf_before_wc + d_nwc
        ocf = ocf_before_tax - m['tax'] - m['fin_exp'] + m['fin_inc']

        capex = -(get_val(df_bal, y, ['основные средства и нма (первоначальная']) - get_val(df_bal, y_prev, ['основные средства и нма (первоначальная']))
        d_lt_fin = -(get_val(df_bal, y, ['долгосрочные финансовые вложения']) - get_val(df_bal, y_prev, ['долгосрочные финансовые вложения']))
        icf = capex + d_lt_fin

        new_loans = get_val(df_dds, y, ['поступления от привлечения'])
        d_lt_debt = get_val(df_bal, y, ['долгосрочные банковские займы']) - get_val(df_bal, y_prev, ['долгосрочные банковские займы'])
        d_st_debt = get_val(df_bal, y, ['краткосрочные займы']) - get_val(df_bal, y_prev, ['краткосрочные займы'])
        repay_lt = d_lt_debt - new_loans
        repay_st = d_st_debt
        divs = -abs(get_val(df_dds, y, ['дивиденды, выплаченные']))
        fcf = new_loans + repay_lt + repay_st + divs

        net_cf = ocf + icf + fcf
        fcff = ocf + capex
        cash_end = cash_prev + net_cf

        set_cell_val(df_dds, y, ['чистая прибыль отчетного периода'], m['net_inc'])
        set_cell_val(df_dds, y, ['(+) амортизация'], m['da'])
        set_cell_val(df_dds, y, ['(+) начисленный корпоративный'], m['tax'])
        set_cell_val(df_dds, y, ['(+) начисленные процентные расходы'], m['fin_exp'])
        set_cell_val(df_dds, y, ['(-) начисленные процентные доходы'], -m['fin_inc'])
        set_cell_val(df_dds, y, ['(+) изменение отложенных'], d_dtl)
        set_cell_val(df_dds, y, ['операционный денежный поток до изменения'], ocf_before_wc)
        set_cell_val(df_dds, y, ['изменение дебиторской'], d_ar)
        set_cell_val(df_dds, y, ['изменение товарно-материальных'], d_inv)
        set_cell_val(df_dds, y, ['изменение авансов выданных'], d_adv_out)
        set_cell_val(df_dds, y, ['изменение кредиторской'], d_ap)
        set_cell_val(df_dds, y, ['изменение задолженности по налогам'], d_tax_pay)
        set_cell_val(df_dds, y, ['изменение авансов полученных'], d_adv_in)
        set_cell_val(df_dds, y, ['итого влияние изменения оборотного'], d_nwc)
        set_cell_val(df_dds, y, ['денежные потоки от операционной деятельности до налогов'], ocf_before_tax)
        set_cell_val(df_dds, y, ['(-) корпоративный подоходный налог'], -m['tax'])
        set_cell_val(df_dds, y, ['(-) проценты уплаченные'], -m['fin_exp'])
        set_cell_val(df_dds, y, ['(+) проценты полученные'], m['fin_inc'])
        set_cell_val(df_dds, y, ['чистый денежный поток от операционной'], ocf)
        set_cell_val(df_dds, y, ['(-) приобретение основных средств'], capex)
        set_cell_val(df_dds, y, ['(-) приобретение долгосрочных'], d_lt_fin)
        set_cell_val(df_dds, y, ['чистый денежный поток от инвестиционной'], icf)
        set_cell_val(df_dds, y, ['(-) погашение основного долга по долгосрочным'], repay_lt)
        set_cell_val(df_dds, y, ['(-) погашение основного долга по краткосрочным'], repay_st)
        set_cell_val(df_dds, y, ['чистый денежный поток от финансовой'], fcf)
        set_cell_val(df_dds, y, ['чистое изменение денежных средств'], net_cf)
        set_cell_val(df_dds, y, ['свободный денежный поток фирмы'], fcff)
        set_cell_val(df_dds, y, ['коэффициент конверсии ebitda'], (ocf / m['ebitda']) if m['ebitda'] else 0)
        set_cell_val(df_dds, y, ['остаток денежных средств на начало'], cash_prev)
        set_cell_val(df_dds, y, ['остаток денежных средств на конец'], cash_end)

        cur_assets = cash_end + get_val(df_bal, y, ['дебиторская задолженность']) + get_val(df_bal, y, ['товарно-материальные запасы']) + get_val(df_bal, y, ['авансы выданные'])
        acc_da = acc_da_prev + m['da']
        net_ppe = get_val(df_bal, y, ['основные средства и нма (первоначальная']) - acc_da
        lt_assets = net_ppe + get_val(df_bal, y, ['долгосрочные финансовые вложения'])
        tot_assets = cur_assets + lt_assets

        res_cap = get_val(df_bal, y, ['резервный капитал'])
        d_res = res_cap - get_val(df_bal, y_prev, ['резервный капитал'])
        ret_earn = ret_earn_prev + m['net_inc'] + divs - d_res
        equity = get_val(df_bal, y, ['уставный капитал']) + res_cap + ret_earn
        lt_liab = get_val(df_bal, y, ['долгосрочные банковские займы']) + get_val(df_bal, y, ['отложенные налоговые обязательства'])
        st_liab = get_val(df_bal, y, ['краткосрочные займы']) + get_val(df_bal, y, ['кредиторская задолженность']) + get_val(df_bal, y, ['задолженность по налогам']) + get_val(df_bal, y, ['авансы полученные'])
        tot_passives = equity + lt_liab + st_liab

        set_cell_val(df_bal, y, ['денежные средства'], cash_end)
        set_cell_val(df_bal, y, ['итого краткосрочные активы'], cur_assets)
        set_cell_val(df_bal, y, ['накопленная амортизация'], -acc_da)
        set_cell_val(df_bal, y, ['остаточная стоимость ос'], net_ppe)
        set_cell_val(df_bal, y, ['итого долгосрочные активы'], lt_assets)
        set_cell_val(df_bal, y, ['баланс (итого активы)'], tot_assets)
        set_cell_val(df_bal, y, ['нераспределенная прибыль'], ret_earn)
        set_cell_val(df_bal, y, ['итого собственный капитал'], equity)
        set_cell_val(df_bal, y, ['итого долгосрочные обязательства'], lt_liab)
        set_cell_val(df_bal, y, ['итого краткосрочные обязательства'], st_liab)
        set_cell_val(df_bal, y, ['баланс (итого капитал'], tot_passives)
        set_cell_val(df_bal, y, ['контроль баланса'], tot_assets - tot_passives)

        model[y].update({
            'ocf': ocf, 'icf': icf, 'fcf': fcf, 'net_cf': net_cf, 'fcff': fcff, 'd_nwc': d_nwc,
            'cash_end': cash_end, 'cur_assets': cur_assets, 'lt_assets': lt_assets, 'tot_assets': tot_assets,
            'equity': equity, 'lt_liab': lt_liab, 'st_liab': st_liab, 'tot_passives': tot_passives
        })
        cash_prev, acc_da_prev, ret_earn_prev = cash_end, acc_da, ret_earn

    return model

def ask_gemini_with_fallback(api_key: str, prompt_text: str) -> str:
    client = genai.Client(api_key=api_key)
    models_to_try = ['gemini-3.8-flash', 'gemini-2.5-flash', 'gemini-3.5-flash', 'gemini-2.5-flash-lite']
    last_error = ''
    for model_name in models_to_try:
        try:
            response = client.models.generate_content(model=model_name, contents=prompt_text)
            if response and response.text:
                return response.text
        except Exception as e:
            last_error = str(e)
            continue
    raise RuntimeError(f'Модели ИИ временно недоступны. Последняя ошибка: {last_error}')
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
        first_col_text = ' '.join(s_df.iloc[:, 0].astype(str).str.lower().tolist())
        if 'выручка от реализации' in first_col_text or 'себестоимость реализованной' in first_col_text:
            df_opiu = s_df
        elif 'дебиторская задолженность покупателей' in first_col_text or 'уставный капитал' in first_col_text:
            df_bal = s_df
        elif 'операционная деятельность' in first_col_text or 'косвенный метод' in first_col_text:
            df_dds = s_df
        elif 'мост:' in first_col_text or 'индекс качества прибыли' in first_col_text:
            df_kpi = s_df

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

fin_model = compute_financial_model(df_opiu, df_bal, df_dds) or {}
default_m = {k: 0.0 for k in ['rev', 'cogs', 'gross', 'opex', 'ebitda', 'da', 'ebit', 'fin_inc', 'fin_exp', 'ebt', 'tax', 'net_inc', 'ocf', 'icf', 'fcf', 'net_cf', 'fcff', 'd_nwc', 'cash_end', 'cur_assets', 'lt_assets', 'tot_assets', 'equity', 'lt_liab', 'st_liab', 'tot_passives']}

years = ['2023', '2024', '2025']
st.sidebar.header('2. Отчетный год')
sel_year = st.sidebar.selectbox('Выберите год:', years, index=2)
cur = fin_model.get(sel_year, default_m)

tab_opiu, tab_bal, tab_dds, tab_kpi, tab_ai = st.tabs(['📊 ОПиУ', '⚖️ Баланс', '💸 ОДДС', '🌉 Мост и KPI', '🤖 ИИ-Финдиректор'])

with tab_opiu:
    c1, c2, c3, c4 = st.columns(4)
    c1.metric(f'Выручка ({sel_year} г.)', f"{cur['rev']:,.0f} тыс. ₸")
    c2.metric('Валовая прибыль', f"{cur['gross']:,.0f} тыс. ₸")
    c3.metric('EBITDA', f"{cur['ebitda']:,.0f} тыс. ₸")
    c4.metric('Чистая прибыль', f"{cur['net_inc']:,.0f} тыс. ₸")

    chart_data = []
    for y in years:
        m_y = fin_model.get(y, default_m)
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
        m_y = fin_model.get(y, default_m)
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
        m_y = fin_model.get(y, default_m)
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
        '2023 г.': [fin_model.get('2023', default_m)[k] for k in ['rev', 'gross', 'ebitda', 'net_inc', 'ocf', 'fcff', 'cash_end', 'tot_assets', 'equity']],
        '2024 г.': [fin_model.get('2024', default_m)[k] for k in ['rev', 'gross', 'ebitda', 'net_inc', 'ocf', 'fcff', 'cash_end', 'tot_assets', 'equity']],
        '2025 г.': [fin_model.get('2025', default_m)[k] for k in ['rev', 'gross', 'ebitda', 'net_inc', 'ocf', 'fcff', 'cash_end', 'tot_assets', 'equity']],
    })
    st.dataframe(summary_df, use_container_width=True, hide_index=True)

with tab_ai:
    st.subheader('Анализ отчетности с помощью ИИ')
    api_key = st.secrets.get('ai', {}).get('gemini_api_key', '')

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
                2. Мост ОПиУ -> ОДДС: почему операционный поток отличается от чистой прибыли (дебиторка, запасы, кредиторка).
                3. Финансовая устойчивость по Балансу: ликвидность, долговая нагрузка и собственный капитал.
                4. Главные финансовые риски и 3 конкретные рекомендации на 2026 год.\n\nДанные:\n{full_data_text}"""
                try:
                    st.session_state['ai_audit_result'] = ask_gemini_with_fallback(api_key, prompt)
                except Exception as e:
                    st.error(f'❌ {e}')

        if 'ai_audit_result' in st.session_state:
            st.markdown(st.session_state['ai_audit_result'])

        st.divider()
        user_q = st.text_input('Задайте любой вопрос по отчетности:')
        if st.button('Спросить ИИ') and user_q.strip():
            with st.spinner('Анализирую...'):
                try:
                    ans = ask_gemini_with_fallback(api_key, f'Опираясь строго на эти данные компании:\n{full_data_text}\n\nОтветь на вопрос: {user_q}')
                    st.info(ans)
                except Exception as e:
                    st.error(f'❌ {e}')

st.sidebar.divider()
with st.sidebar.expander('🔐 Режим администратора', expanded=is_admin):
    if not is_admin:
        pwd_input = st.text_input('Пароль:', type='password', key='admin_pwd_field')
        if st.button('Войти'):
            if pwd_input == st.secrets.get('admin', {}).get('password', 'admin123'):
                st.session_state['is_admin'] = True
                st.rerun()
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
