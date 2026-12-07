import pandas as pd
import plotly.express as px
import streamlit as st

# Загружаем файл из текущей папки проекта
df = pd.read_excel('operacii_kompanii-v4.xlsx')

# Убираем нижние строки с формулами итогов, где столбец «Дата» пустой
df = df.dropna(subset=['Дата'])

# Приводим столбец к формату даты
df['Дата'] = pd.to_datetime(df['Дата'])

# Выводим первые 10 строк таблицы в терминал
print(df.head(10))

# Выводим общую информацию о таблице (типы столбцов и количество строк)
print('\n--- Информация о таблице ---')
print(df.info())

df = pd.read_excel('operacii_kompanii-v4.xlsx')
df = df.dropna(subset=['Дата'])
df['Дата'] = pd.to_datetime(df['Дата'])

# Разделяем данные на два отдельных DataFrame
dohody = df[df['Тип операции'] == 'Доход'].copy()
rashody = df[df['Тип операции'] == 'Расход'].copy()

# Проверяем количество операций и общие суммы
print(f"Доходов: {len(dohody)} шт., сумма: {dohody['Сумма'].sum():,.2f}")
print(f"Расходов: {len(rashody)} шт., сумма: {rashody['Сумма'].sum():,.2f}")

# Выводим первые 5 строк каждой таблицы
print('\n--- ДОХОДЫ ---')
print(dohody.head())

print('\n--- РАСХОДЫ ---')
print(rashody.head())

with pd.ExcelWriter('razdelennye_operacii.xlsx') as writer:
    dohody.to_excel(writer, sheet_name='Доходы', index=False)
    rashody.to_excel(writer, sheet_name='Расходы', index=False)

print('Файл razdelennye_operacii.xlsx успешно создан!')


# Читаем созданные листы для проверки
check_dohody = pd.read_excel('razdelennye_operacii.xlsx', sheet_name='Доходы')
check_rashody = pd.read_excel('razdelennye_operacii.xlsx', sheet_name='Расходы')

print(check_dohody.head())
print(check_rashody.head())

df = pd.read_excel('operacii_kompanii-v4.xlsx')
df = df.dropna(subset=['Дата'])

# Преобразуем в чистую дату (без часов и минут)
df['Дата'] = pd.to_datetime(df['Дата']).dt.date

dohody = df[df['Тип операции'] == 'Доход'].copy()
rashody = df[df['Тип операции'] == 'Расход'].copy()

# Указываем формат даты при записи в Excel
with pd.ExcelWriter('razdelennye_operacii.xlsx', date_format='DD.MM.YYYY') as writer:
    dohody.to_excel(writer, sheet_name='Доходы', index=False)
    rashody.to_excel(writer, sheet_name='Расходы', index=False)

# Загружаем и очищаем данные
df = pd.read_excel('operacii_kompanii-v4.xlsx')
df = df.dropna(subset=['Дата'])

# Разделяем доходы и расходы
dohody = df[df['Тип операции'] == 'Доход']
rashody = df[df['Тип операции'] == 'Расход']

# 1. Общая выручка
total_revenue = dohody['Сумма'].sum()

# 2. Общие расходы
total_expenses = rashody['Сумма'].sum()

# 3. Чистый денежный результат
net_result = total_revenue - total_expenses

# Выводим общие показатели (с разделением разрядов для удобства чтения)
print(f'Общая выручка:            {total_revenue:,.2f}')
print(f'Общие расходы:            {total_expenses:,.2f}')
print(f'Чистый денежный результат: {net_result:,.2f}')

# 4. Расходы по категориям (с сортировкой от больших к меньшим)
print('\n--- Расходы по категориям ---')
expenses_by_cat = (
    rashody.groupby('Категория')['Сумма'].sum().sort_values(ascending=False)
)

for category, amount in expenses_by_cat.items():
  print(f'{category:<25} {amount:,.2f}')

# Создаем таблицу с общими итогами
summary_df = pd.DataFrame({
    'Показатель': [
        'Общая выручка',
        'Общие расходы',
        'Чистый денежный результат',
    ],
    'Сумма': [total_revenue, total_expenses, net_result],
})

# Превращаем серии расходов по категориям в обычную таблицу
cat_df = expenses_by_cat.reset_index()

# Сохраняем на разные листы
with pd.ExcelWriter('itogi_kompanii.xlsx') as writer:
  summary_df.to_excel(writer, sheet_name='Общие итоги', index=False)
  cat_df.to_excel(writer, sheet_name='Расходы по категориям', index=False)

print('\nФайл itogi_kompanii.xlsx сохранен!')

# 1. Загружаем и подготавливаем данные
df = pd.read_excel('operacii_kompanii-v4.xlsx')
df = df.dropna(subset=['Дата'])
df['Дата'] = pd.to_datetime(df['Дата'])

# Добавляем столбец с месяцем (в формате ГГГГ-ММ) для группировки
df['Месяц'] = df['Дата'].dt.to_period('M').astype(str)

# --- ГРАФИК 1: Структура расходов по категориям (столбчатая диаграмма) ---
rashody = df[df['Тип операции'] == 'Расход']
expenses_by_cat = (
    rashody.groupby('Категория', as_index=False)['Сумма']
    .sum()
    .sort_values(by='Сумма', ascending=True)
)

fig_cat = px.bar(
    expenses_by_cat,
    x='Сумма',
    y='Категория',
    orientation='h',
    title='Расходы компании по категориям (I квартал 2026)',
    text_auto='.2s',  # Подписи значений на столбцах
    color='Сумма',
    color_continuous_scale='Reds',
)
fig_cat.update_layout(xaxis_title='Сумма', yaxis_title='', showlegend=False)
fig_cat.show()

# --- ГРАФИК 2: Сравнение доходов и расходов по месяцам ---
monthly_summary = df.groupby(['Месяц', 'Тип операции'], as_index=False)[
    'Сумма'
].sum()

fig_month = px.bar(
    monthly_summary,
    x='Месяц',
    y='Сумма',
    color='Тип операции',
    barmode='group',  # Столбцы рядом друг с другом
    title='Динамика доходов и расходов по месяцам (2026)',
    text_auto='.2s',
    color_discrete_map={'Доход': '#2ecc71', 'Расход': '#e74c3c'},
)
fig_month.update_layout(xaxis_title='Месяц', yaxis_title='Сумма')
fig_month.show()
fig_cat.write_html('rashody_po_kategoriyam.html')
fig_month.write_html('dinamika_po_mesyacam.html')


# Настройка страницы на всю ширину экрана
st.set_page_config(page_title='Финансовый дашборд', layout='wide')
st.title('Финансовый анализ компании (I квартал 2026)')


# Загрузка и очистка данных с кэшированием для быстрой работы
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

# Применяем фильтры к таблице
filtered_df = df[
    (df['Месяц'].isin(selected_months))
    & (df['Категория'].isin(selected_categories))
]

# --- 1. КАРТОЧКИ С КЛЮЧЕВЫМИ ПОКАЗАТЕЛЯМИ ---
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

# --- 2. ГРАФИКИ PLOTLY В ДВЕ КОЛОНКИ ---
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

# --- 3. ИНТЕРАКТИВНАЯ ТАБЛИЦА ОПЕРАЦИЙ ---
st.subheader('Детализация операций')
display_df = filtered_df.drop(columns=['Месяц']).copy()
display_df['Дата'] = display_df['Дата'].dt.strftime('%d.%m.%Y')
st.dataframe(display_df, use_container_width=True, hide_index=True)
