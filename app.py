import io
import pandas as pd
import plotly.express as px
import streamlit as st

st.set_page_config(page_title='Финансовый дашборд', layout='wide')
st.title('Финансовый анализ компании (I квартал 2026)')


@st.cache_data
def load_data():
  df = pd.read_excel('operacii_kompanii-v4.xlsx')
  df = df.dropna(subset=['Дата'])
  df['Дата'] = pd.to_datetime(df['Дата'])
  df['Месяц'] = df['Дата'].dt.to_period('M').astype(str)
  return df


df = load_data()

# --- БОКОВАЯ ПАНЕЛЬ С ФИЛЬТРАМИ ---
st.sidebar.header('Фильтры')

months = sorted(df['Месяц'].unique())
selected_months = st.sidebar.multiselect(
    'Выберите месяцы:', options=months, default=months
)

categories = sorted(df['Категория'].unique())
selected_categories = st.sidebar.multiselect(
    'Выберите категории:', options=categories, default=categories
)

filtered_df = df[
    (df['Месяц'].isin(selected_months))
    & (df['Категория'].isin(selected_categories))
]

# --- 1. КЛЮЧЕВЫЕ ПОКАЗАТЕЛИ ---
dohody = filtered_df[filtered_df['Тип операции'] == 'Доход']
rashody = filtered_df[filtered_df['Тип операции'] == 'Расход']

total_rev = dohody['Сумма'].sum()
total_exp = rashody['Сумма'].sum()
net_res = total_rev - total_exp

col1, col2, col3 = st.columns(3)
col1.metric('Общая выручка', f'{total_rev:,.0f}')
col2.metric('Общие расходы', f'{total_exp:,.0f}')
col3.metric('Чистый результат', f'{net_res:,.0f}')

st.divider()

# --- 2. ГРАФИКИ PLOTLY ---
chart_col1, chart_col2 = st.columns(2)

with chart_col1:
  exp_by_cat = (
      rashody.groupby('Категория', as_index=False)['Сумма']
      .sum()
      .sort_values('Сумма', ascending=True)
  )
  fig_cat = px.bar(
      exp_by_cat,
      x='Сумма',
      y='Категория',
      orientation='h',
      title='Расходы по категориям',
      text_auto='.2s',
      color='Сумма',
      color_continuous_scale='Reds',
  )
  fig_cat.update_layout(showlegend=False, yaxis_title='')
  st.plotly_chart(fig_cat, use_container_width=True)

with chart_col2:
  monthly = filtered_df.groupby(['Месяц', 'Тип операции'], as_index=False)[
      'Сумма'
  ].sum()
  fig_month = px.bar(
      monthly,
      x='Месяц',
      y='Сумма',
      color='Тип операции',
      barmode='group',
      title='Доходы и расходы по месяцам',
      text_auto='.2s',
      color_discrete_map={'Доход': '#2ecc71', 'Расход': '#e74c3c'},
  )
  st.plotly_chart(fig_month, use_container_width=True)

st.divider()

# --- 3. ПОДГОТОВКА И ВЫВОД ИТОГОВЫХ ТАБЛИЦ В ДАШБОРДЕ ---
summary_df = pd.DataFrame({
    'Показатель': [
        'Общая выручка',
        'Общие расходы',
        'Чистый денежный результат',
    ],
    'Сумма': [total_rev, total_exp, net_res],
})

cat_export_df = exp_by_cat.sort_values('Сумма', ascending=False)

export_df = filtered_df.drop(columns=['Месяц']).copy()
export_df['Дата'] = export_df['Дата'].dt.date

# Записываем три листа в буфер памяти и в папку проекта
buffer = io.BytesIO()
with pd.ExcelWriter(
    buffer, engine='openpyxl', date_format='DD.MM.YYYY'
) as writer:
  summary_df.to_excel(writer, sheet_name='Общие итоги', index=False)
  cat_export_df.to_excel(
      writer, sheet_name='Расходы по категориям', index=False
  )
  export_df.to_excel(writer, sheet_name='Операции', index=False)

with open('itogovyy_otchet_kompanii.xlsx', 'wb') as f:
  f.write(buffer.getvalue())

# Кнопка скачивания в левой панели
st.sidebar.divider()
st.sidebar.download_button(
    label='📥 Скачать отчет в Excel',
    data=buffer.getvalue(),
    file_name='itogovyy_otchet_kompanii.xlsx',
    mime='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
)

# Вывод всех трех листов прямо на экран в виде вкладок
st.subheader('Таблицы итогового отчета')
tab1, tab2, tab3 = st.tabs(
    ['Общие итоги', 'Расходы по категориям', 'Все операции']
)

with tab1:
  st.dataframe(summary_df, use_container_width=True, hide_index=True)

with tab2:
  st.dataframe(cat_export_df, use_container_width=True, hide_index=True)

with tab3:
  display_df = filtered_df.drop(columns=['Месяц']).copy()
  display_df['Дата'] = display_df['Дата'].dt.strftime('%d.%m.%Y')
  st.dataframe(display_df, use_container_width=True, hide_index=True)
