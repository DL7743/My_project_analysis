const viewConfig = {
  pnl: {
    kicker: 'ФИНАНСОВЫЙ ОБЗОР / ОПиУ', title: 'Доходы и расходы', table: 'pnl',
    tableTitle: 'Отчёт о прибылях и убытках',
    metrics: [['Выручка', 'rev'], ['Валовая прибыль', 'gross'], ['EBITDA', 'ebitda'], ['Чистая прибыль', 'net_inc']],
    chartTitle: 'Динамика показателей ОПиУ',
    traces: [['Выручка', 'rev', '#173d35'], ['Валовая прибыль', 'gross', '#e8784d'], ['EBITDA', 'ebitda', '#3987a0'], ['Чистая прибыль', 'net_inc', '#8d9d4b']],
  },
  balance: {
    kicker: 'ФИНАНСОВЫЙ ОБЗОР / БАЛАНС', title: 'Активы и капитал', table: 'balance',
    tableTitle: 'Баланс',
    metrics: [['Всего активы', 'tot_assets'], ['Оборотные активы', 'cur_assets'], ['Собственный капитал', 'equity'], ['Денежные средства', 'cash_end']],
    chartTitle: 'Структура баланса',
    traces: [['Оборотные активы', 'cur_assets', '#173d35'], ['Внеоборотные активы', 'lt_assets', '#3987a0'], ['Собственный капитал', 'equity', '#e8784d'], ['Обязательства', 'liabilities', '#8d9d4b']],
  },
  cashflow: {
    kicker: 'ФИНАНСОВЫЙ ОБЗОР / ОДДС', title: 'Движение денежных средств', table: 'cashflow',
    tableTitle: 'Отчёт о движении денежных средств',
    metrics: [['Операционный поток', 'ocf'], ['Инвестиционный поток', 'icf'], ['Финансовый поток', 'fcf'], ['FCFF', 'fcff']],
    chartTitle: 'Денежные потоки по видам деятельности',
    traces: [['Операционный поток', 'ocf', '#173d35'], ['Инвестиционный поток', 'icf', '#3987a0'], ['Финансовый поток', 'fcf', '#e8784d']],
  },
  summary: {
    kicker: 'ФИНАНСОВЫЙ ОБЗОР / ИТОГИ', title: 'Сводные показатели', table: 'summary',
    tableTitle: 'Итоговые показатели',
    metrics: [['Выручка', 'rev'], ['EBITDA', 'ebitda'], ['Чистая прибыль', 'net_inc'], ['FCFF', 'fcff']],
    chartTitle: 'Прибыль и денежный поток',
    traces: [['Выручка', 'rev', '#173d35'], ['EBITDA', 'ebitda', '#3987a0'], ['Чистая прибыль', 'net_inc', '#e8784d'], ['FCFF', 'fcff', '#8d9d4b']],
  },
};

const numberFormat = new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 0 });
const ratioFormat = new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 1 });
const currency = (value) => {
  const numericValue = Number(value);
  return value === null || value === undefined || value === '' || !Number.isFinite(numericValue)
    ? '—'
    : numberFormat.format(numericValue);
};
const ratioLabels = [
  ['Валовая маржа', 'gross_margin', 'percent'],
  ['Маржа EBITDA', 'ebitda_margin', 'percent'],
  ['Чистая маржа', 'net_margin', 'percent'],
  ['Текущая ликвидность', 'current_ratio', 'multiple'],
  ['Быстрая ликвидность', 'quick_ratio', 'multiple'],
  ['Абсолютная ликвидность', 'cash_ratio', 'multiple'],
  ['Автономия', 'equity_ratio', 'percent'],
  ['ROE', 'roe', 'percent'],
  ['ROA', 'roa', 'percent'],
  ['Чистый долг / EBITDA', 'net_debt_to_ebitda', 'multiple'],
  ['Покрытие процентов', 'interest_coverage', 'multiple'],
  ['DSO', 'dso', 'days'],
  ['DIO', 'dio', 'days'],
  ['DPO', 'dpo', 'days'],
  ['Финансовый цикл', 'cash_conversion_cycle', 'days'],
];
let currentReport = null;
let currentFile = null;
let currentModelReport = null;
let currentModelFile = null;
let currentBudgetPlanFileName = '';
let activeView = 'pnl';
let dynamicViews = {};
let activeFrequency = null;
let uploadTargetModule = 'reporting';
let cvpClassifications = {};
let lineMappings = {};
let modelLineMappings = {};
let treasuryEntries = [];
let treasuryFileName = '';
const moduleResults = { model: {}, valuation: {}, investment: {}, budget: {}, treasury: {} };
const moduleTitles = {
  reporting: 'Финансовая отчётность',
  model: 'Финансовая модель',
  valuation: 'Оценка стоимости компании',
  investment: 'Оценка инвестиций',
  budget: 'Бюджетирование',
  treasury: 'Казначейство',
};
const moduleExportLabels = {
  reporting: 'отчётность',
  model: 'финансовую модель',
  valuation: 'оценку стоимости компании',
  investment: 'оценку инвестиций',
  budget: 'бюджетирование',
  treasury: 'казначейство',
};
const moduleTitlesEn = {
  reporting: 'Financial-reporting',
  model: 'Financial-model',
  valuation: 'Company-valuation',
  investment: 'Investment-analysis',
  budget: 'Budgeting',
  treasury: 'Treasury',
};

function moduleSourceName(moduleName) {
  const source = moduleName === 'model'
    ? currentModelFile?.name
    : moduleName === 'treasury' ? treasuryFileName : currentFile?.name;
  return source?.replace(/\.[^.]+$/, '') || 'financial-report';
}

const elements = {
  notice: document.querySelector('#notice'),
  emptyState: document.querySelector('#empty-state'),
  dashboard: document.querySelector('#dashboard'),
  fileInput: document.querySelector('#file-input'),
  connection: document.querySelector('.connection'),
  connectionLabel: document.querySelector('#connection-label'),
};

function showNotice(message, isError = false) {
  elements.notice.textContent = message;
  elements.notice.hidden = !message;
  elements.notice.classList.toggle('is-error', isError);
}

async function responseJson(response) {
  const responseText = await response.text();
  let body = null;
  if (responseText) {
    try {
      body = JSON.parse(responseText);
    } catch {
      const excerpt = responseText.replace(/\s+/g, ' ').trim().slice(0, 180);
      throw new Error(`Сервер вернул не JSON (HTTP ${response.status})${excerpt ? `: ${excerpt}` : '.'}`);
    }
  }
  if (!response.ok) {
    const detail = typeof body?.detail === 'string' ? body.detail : '';
    throw new Error(detail || `Запрос не выполнен (HTTP ${response.status}).`);
  }
  if (body === null) throw new Error(`Сервер вернул пустой ответ (HTTP ${response.status}).`);
  return body;
}

function setConnection(online, label) {
  elements.connection.classList.toggle('is-online', online);
  elements.connectionLabel.textContent = label;
}

function findCompanyName(report) {
  if (report.company_name) return report.company_name;

  const legalEntityPattern = /(?:ТОО|ООО|АО|ИП)\s*[«"“][^»"”]+[»"”]/i;
  for (const table of Object.values(report.tables || {})) {
    const titleMatch = (table.title || '').match(legalEntityPattern);
    if (titleMatch) return titleMatch[0];
    for (const row of table.rows || []) {
      for (const value of Object.values(row)) {
        if (typeof value !== 'string') continue;
        const rowMatch = value.match(legalEntityPattern);
        if (rowMatch) return rowMatch[0];
      }
    }
  }
  return '';
}

function configureReport(report) {
  const periods = report.periods || [];
  const frequencies = [...new Set(periods.map((period) => period.kind))];
  const frequencyControl = document.querySelector('#frequency-control');
  activeFrequency = frequencies[frequencies.length - 1] || null;
  frequencyControl.hidden = frequencies.length < 2;
  frequencyControl.querySelectorAll('button').forEach((button) => {
    button.hidden = !frequencies.includes(button.dataset.frequency);
    button.classList.toggle('is-active', button.dataset.frequency === activeFrequency);
  });
  updatePeriodSelect(periods.filter((period) => period.kind === activeFrequency));

  const periodSelect = document.querySelector('#period-select');
  periodSelect.closest('.year-select-label').hidden = periods.length === 0;

  const navigation = document.querySelector('.navigation');
  navigation.querySelectorAll('.dynamic-nav-item').forEach((item) => item.remove());
  dynamicViews = {};
  navigation.querySelectorAll('.nav-item:not(.dynamic-nav-item)').forEach((button) => {
    const view = button.dataset.view;
    button.hidden = view !== 'summary' && !report.tables?.[view];
  });

  let index = navigation.querySelectorAll('.nav-item:not([hidden])').length + 1;
  for (const [tableName, table] of Object.entries(report.tables || {})) {
    if (viewConfig[tableName]) continue;
    const title = table.title || tableName;
    dynamicViews[tableName] = {
      kicker: 'ЛИСТ КНИГИ / ДАННЫЕ',
      title,
      table: tableName,
      tableTitle: title,
      metrics: [],
      chartTitle: '',
      traces: [],
    };
    const button = document.createElement('button');
    button.className = 'nav-item dynamic-nav-item';
    button.dataset.view = tableName;
    button.type = 'button';
    const number = document.createElement('span');
    number.className = 'nav-index';
    number.textContent = String(index++).padStart(2, '0');
    button.append(number, document.createTextNode(title));
    navigation.append(button);
  }

  const availableViews = [...navigation.querySelectorAll('.nav-item:not([hidden])')];
  if (!availableViews.some((button) => button.dataset.view === activeView)) {
    activeView = availableViews[0]?.dataset.view || 'summary';
  }
  navigation.querySelectorAll('.nav-item').forEach((button) => {
    button.classList.toggle('is-active', button.dataset.view === activeView);
  });
  document.querySelector('#footer-file').textContent = periods.length
    ? `Периоды: ${periods.map((period) => period.label).join(' · ')}`
    : 'Периоды в книге не указаны';
}

function updatePeriodSelect(periods) {
  const periodSelect = document.querySelector('#period-select');
  periodSelect.replaceChildren(...periods.map((period) => {
    const option = document.createElement('option');
    option.value = period.key;
    option.textContent = period.label;
    return option;
  }));
  if (periods.length) periodSelect.value = periods[periods.length - 1].key;
}

function displayReport(report, sourceName) {
  currentReport = report;
  if (report.line_mapping && typeof report.line_mapping === 'object') {
    lineMappings = { ...report.line_mapping };
  }
  configureReport(report);
  elements.emptyState.hidden = true;
  elements.dashboard.hidden = false;
  document.querySelector('#print-trigger').hidden = false;
  const company = document.querySelector('#report-company');
  company.textContent = findCompanyName(report);
  company.hidden = !company.textContent;
  document.querySelector('#report-source').textContent = sourceName;
  document.querySelector('#footer-file').textContent = currentFile ? 'Файл хранится только до закрытия страницы' : 'Отчёт загружен из Neon';
  renderView();
  setActiveModule(activeModule);
}

function metricsForPeriod(periodKey) {
  const modelMetrics = currentReport?.model?.[periodKey];
  const metrics = { ...(modelMetrics || {}) };
  const kpiTable = currentReport?.tables?.kpi;
  const valueColumn = periodColumn(kpiTable, periodKey);
  if (!kpiTable || !valueColumn) return metrics;
  const metricAliases = [
    ['rev', /выручк|revenue|sales/],
    ['gross', /валов.{0,12}прибыл|gross profit/],
    ['ebitda', /ebitda/],
    ['net_inc', /чист.{0,12}прибыл|net income|net profit/],
    ['ocf', /операцион.{0,16}денежн.{0,12}поток|operating cash flow|\bocf\b/],
    ['fcff', /свободн.{0,20}денежн.{0,12}поток|free cash flow to firm|\bfcff\b/],
    ['cash_end', /денежн.{0,12}средств.{0,12}конц|cash.{0,8}end/],
    ['tot_assets', /итого активы|всего активы|total assets/],
    ['equity', /собственн.{0,12}капитал|total equity/],
  ];
  for (const row of kpiTable.rows || []) {
    const label = String(row[kpiTable.columns[0]] ?? '').toLocaleLowerCase('ru-RU').replace(/[ё]/g, 'е');
    const value = typeof row[valueColumn] === 'number'
      ? row[valueColumn]
      : Number(String(row[valueColumn] ?? '').replace(/\s/g, '').replace(',', '.').replace(/[^\d.-]/g, ''));
    if (!Number.isFinite(value)) continue;
    const match = metricAliases.find(([, pattern]) => pattern.test(label));
    if (match && !Number.isFinite(metrics[match[0]])) metrics[match[0]] = value;
  }
  return metrics;
}

function currentMetrics() {
  return metricsForPeriod(document.querySelector('#period-select').value);
}

function activePeriods() {
  return (currentReport?.periods || []).filter((period) => period.kind === activeFrequency);
}

function renderMetrics(config) {
  const container = document.querySelector('#metrics');
  container.hidden = config.metrics.length === 0;
  const metrics = currentMetrics();
  container.replaceChildren(...config.metrics.map(([label, key]) => {
    const item = document.createElement('div');
    item.className = 'metric';
    const name = document.createElement('span');
    name.className = 'metric-label';
    name.textContent = label;
    const value = document.createElement('strong');
    value.className = 'metric-value';
    value.textContent = currency(key === 'liabilities' ? (metrics.lt_liab || 0) + (metrics.st_liab || 0) : metrics[key]);
    item.append(name, value);
    return item;
  }));
}

function formattedTableValue(value, label) {
  if (typeof value !== 'number') return value ?? '';
  if (/кпн|корпоративн.{0,30}подоходн.{0,20}налог|налог.{0,15}прибыл|corporate income tax|income tax/i.test(label)) {
    return numberFormat.format(value);
  }
  if (/%|маржа|margin|рентабельность|темп/i.test(label)) {
    const percentage = Math.abs(value) <= 1 ? value * 100 : value;
    return `${ratioFormat.format(percentage)}%`;
  }
  return numberFormat.format(value);
}

function makeAnalysisCard(label, value, note = '') {
  const card = document.createElement('article');
  card.className = 'forecast-card';
  const name = document.createElement('span');
  name.textContent = label;
  const amount = document.createElement('strong');
  amount.textContent = value;
  card.append(name, amount);
  if (note) {
    const detail = document.createElement('em');
    detail.textContent = note;
    card.append(detail);
  }
  return card;
}

function periodColumn(frame, periodKey) {
  if (!frame?.columns?.length) return null;
  const year = periodKey.slice(0, 4);
  const suffix = periodKey.slice(4);
  const columns = frame.columns.map((column) => String(column));
  const dates = (text) => {
    const iso = text.match(/(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})/);
    if (iso) return { year: Number(iso[1]), month: Number(iso[2]), day: Number(iso[3]) };
    const local = text.match(/(\d{1,2})[./-](\d{1,2})[./-](\d{4})/);
    return local
      ? { year: Number(local[3]), month: Number(local[2]), day: Number(local[1]) }
      : null;
  };
  const quarterFor = (text, date) => {
    const match = text.match(/(?:\bq\s*([1-4])\b|\bкв(?:артал)?\.?\s*([1-4])\b|\b([1-4])\s*кв(?:артал)?\.?\b)/i);
    if (match) return Number(match[1] || match[2] || match[3]);
    return date && date.day >= 28 && [3, 6, 9, 12].includes(date.month)
      ? date.month / 3
      : null;
  };

  return columns.find((column) => {
    const text = column.toLowerCase();
    if (!text.includes(year)) return false;
    const date = dates(text);
    if (suffix.startsWith('-Q')) {
      return quarterFor(text, date) === Number(suffix.slice(2));
    }
    if (suffix.startsWith('-')) {
      const month = Number(suffix.slice(1));
      if (date && date.year === Number(year)) return date.month === month;
      if (new RegExp(`${year}[-/.]0?${month}(?:\\D|$)`).test(text)) return true;
      if (new RegExp(`\\b0?${month}[-/.]${year}\\b`).test(text)) return true;
      const monthNames = [
        ['jan', 'january', 'янв', 'январ'], ['feb', 'february', 'фев'],
        ['mar', 'march', 'мар'], ['apr', 'april', 'апр'], ['may', 'май'],
        ['jun', 'june', 'июн'], ['jul', 'july', 'июл'], ['aug', 'august', 'авг'],
        ['sep', 'sept', 'september', 'сен'], ['oct', 'october', 'окт'],
        ['nov', 'november', 'ноя'], ['dec', 'december', 'дек'],
      ];
      return monthNames[month - 1].some((name) => text.includes(name));
    }
    if (/\bq\s*[1-4]\b|кв(?:артал)?\.?\s*[1-4]/i.test(text)) return false;
    if (/\d{4}[-/.]\d{1,2}(?:[-/.]\d{1,2})?/.test(text)) return false;
    if (date) {
      if (date.year !== Number(year) || date.month !== 12 || date.day < 28) return false;
      return !columns.some((peer) => {
        const peerText = peer.toLowerCase();
        const peerDate = dates(peerText);
        return peerText.includes(year) && quarterFor(peerText, peerDate) !== null;
      });
    }
    return new RegExp(`^\\s*${year}(?:\\s*г\\.?)?\\s*$`, 'i').test(text);
  }) || null;
}

function calculateCvpData(report, periodKey) {
  const pnl = report?.tables?.pnl;
  const valueColumn = periodColumn(pnl, periodKey);
  if (!pnl || !valueColumn) return { pnl, valueColumn, rows: [], classified: [] };

  const labelColumn = pnl.columns[0];
  const rows = (pnl.rows || []).map((row, index) => {
    const value = Number(row[valueColumn]);
    return { row, index, label: String(row[labelColumn] ?? '').trim(), value };
  }).filter((item) => {
    if (!item.label || !Number.isFinite(item.value) || item.value === 0) return false;
    if (/выручк|доход|прибыл|марж|рентабельн|revenue|income|profit|margin|ebitda|\bebit\b/i.test(item.label)) {
      return false;
    }
    return item.value < 0 || /расход|затрат|себестоим|expense|cost|depreciation/i.test(item.label);
  });
  const classified = rows.filter(({ index }) => cvpClassifications[index]);
  const fixedCosts = classified
    .filter(({ index }) => cvpClassifications[index] === 'fixed')
    .reduce((sum, item) => sum + Math.abs(item.value), 0);
  const variableCosts = classified
    .filter(({ index }) => cvpClassifications[index] === 'variable')
    .reduce((sum, item) => sum + Math.abs(item.value), 0);
  const fixedDepreciation = classified
    .filter(({ index, label }) => cvpClassifications[index] === 'fixed' && /амортизац|depreciation|\bd&a\b/i.test(label))
    .reduce((sum, item) => sum + Math.abs(item.value), 0);
  const cashFixedCosts = Math.max(0, fixedCosts - fixedDepreciation);
  const revenue = report.model?.[periodKey]?.rev;
  const contribution = Number.isFinite(revenue) ? revenue - variableCosts : null;
  const contributionMargin = contribution !== null && revenue ? contribution / revenue : null;
  const breakEven = contributionMargin > 0 ? fixedCosts / contributionMargin : null;
  const cashBreakEven = contributionMargin > 0 ? cashFixedCosts / contributionMargin : null;
  const marginOfSafety = breakEven !== null && revenue ? (revenue - breakEven) / revenue : null;
  const ebit = report.model?.[periodKey]?.ebit;
  const dol = Number.isFinite(ebit) && ebit !== 0 && contribution !== null ? contribution / ebit : null;
  const chartMaxRevenue = Math.max(
    Number.isFinite(revenue) ? Math.max(revenue, 0) : 0,
    Number.isFinite(breakEven) ? breakEven : 0,
    Number.isFinite(cashBreakEven) ? cashBreakEven : 0,
    1,
  ) * 1.15;
  return {
    pnl,
    valueColumn,
    rows,
    classified,
    fixedCosts,
    variableCosts,
    fixedDepreciation,
    cashFixedCosts,
    contribution,
    breakEven,
    cashBreakEven,
    marginOfSafety,
    dol,
    revenue,
    variableCostRatio: Number.isFinite(revenue) && revenue > 0 ? variableCosts / revenue : null,
    chartMaxRevenue,
  };
}

function renderCvpChart(cvp) {
  const chart = document.querySelector('#cvp-chart');
  const available = cvp?.classified?.length
    && Number.isFinite(cvp.variableCostRatio)
    && cvp.variableCostRatio >= 0
    && cvp.variableCostRatio < 1;
  chart.hidden = !available;
  if (!available || !window.Plotly) {
    chart.hidden = true;
    return;
  }

  const x = [0, cvp.chartMaxRevenue];
  const variableCostAtMax = cvp.variableCostRatio * cvp.chartMaxRevenue;
  const traces = [
    { name: 'Выручка', x, y: x, type: 'scatter', mode: 'lines', line: { color: '#173d35', width: 3 } },
    { name: 'Общие затраты (с амортизацией)', x, y: [cvp.fixedCosts, cvp.fixedCosts + variableCostAtMax], type: 'scatter', mode: 'lines', line: { color: '#e8784d', width: 2 } },
    { name: 'Денежные затраты', x, y: [cvp.cashFixedCosts, cvp.cashFixedCosts + variableCostAtMax], type: 'scatter', mode: 'lines', line: { color: '#3987a0', width: 2, dash: 'dash' } },
  ];
  if (Number.isFinite(cvp.breakEven)) {
    traces.push({ name: 'Бухгалтерская точка', x: [cvp.breakEven], y: [cvp.breakEven], type: 'scatter', mode: 'markers', marker: { size: 10, color: '#e8784d' } });
  }
  if (Number.isFinite(cvp.cashBreakEven)) {
    traces.push({ name: 'Денежная точка', x: [cvp.cashBreakEven], y: [cvp.cashBreakEven], type: 'scatter', mode: 'markers', marker: { size: 10, color: '#3987a0' } });
  }
  window.Plotly.react(chart, traces, {
    margin: { t: 18, r: 18, b: 55, l: 68 },
    paper_bgcolor: 'rgba(0,0,0,0)', plot_bgcolor: 'rgba(0,0,0,0)',
    font: { family: 'DM Sans, sans-serif', color: '#66756e', size: 11 },
    xaxis: { title: 'Выручка', rangemode: 'tozero', gridcolor: '#edf0ec', zerolinecolor: '#dce2dc' },
    yaxis: { title: 'Выручка и затраты', rangemode: 'tozero', gridcolor: '#edf0ec', zerolinecolor: '#dce2dc' },
    legend: { orientation: 'h', y: -0.22 },
    hoverlabel: { bgcolor: '#173d35', font: { color: '#fff' } },
  }, { responsive: true, displayModeBar: false });
}

function renderFinancialReconciliation(report) {
  const container = document.querySelector('#financial-reconciliation');
  const periods = report.periods || [];
  const kpiTable = report.tables?.kpi;
  const columns = ['Показатель', ...periods.map((period) => period.label)];
  const rowsByLabel = new Map();
  const metricKey = (label) => {
    const normalized = String(label ?? '').toLocaleLowerCase('ru-RU').replace(/[ё]/g, 'е');
    if (/валовая\s+маржа|gross\s+margin/.test(normalized)) return 'gross_margin';
    if (/маржа\s+ebitda|ebitda\s+margin/.test(normalized)) return 'ebitda_margin';
    if (/чистая\s+маржа|net\s+margin/.test(normalized)) return 'net_margin';
    if (/чист.{0,12}прибыл|net\s+income|net\s+profit/.test(normalized)) return 'net_income';
    if (/валов.{0,12}прибыл|gross\s+profit/.test(normalized)) return 'gross_profit';
    if (/выручк|revenue|sales/.test(normalized)) return 'revenue';
    if (/ebitda/.test(normalized)) return 'ebitda';
    if (/операционн.{0,16}денежн.{0,12}поток|operating\s+cash\s+flow|\bocf\b/.test(normalized)) return 'operating_cash_flow';
    if (/свободн.{0,20}денежн.{0,12}поток|free\s+cash\s+flow|\bfcff\b/.test(normalized)) return 'free_cash_flow';
    if (/денежн.{0,12}средств.{0,12}конц|cash.{0,8}end/.test(normalized)) return 'cash_end';
    if (/всего активы|итого активы|total assets/.test(normalized)) return 'total_assets';
    if (/собственн.{0,12}капитал|total equity/.test(normalized)) return 'total_equity';
    return normalized.replace(/[^a-zа-я0-9]+/g, ' ').trim();
  };
  const getRow = (label) => {
    const key = String(label ?? '').trim();
    const normalizedKey = metricKey(key);
    if (!rowsByLabel.has(normalizedKey)) rowsByLabel.set(normalizedKey, { Показатель: key });
    return rowsByLabel.get(normalizedKey);
  };
  for (const summaryRow of report.summary || []) {
    const label = summaryRow.Показатель ?? summaryRow.Metric;
    const row = getRow(label);
    periods.forEach((period) => {
      const value = summaryRow[period.label];
      if (value !== null && value !== undefined) row[period.label] = value;
    });
  }
  if (kpiTable?.rows?.length) {
    const labelColumn = kpiTable.columns[0];
    kpiTable.rows.forEach((sourceRow) => {
      const row = getRow(sourceRow[labelColumn]);
      periods.forEach((period) => {
        const periodValueColumn = periodColumn(kpiTable, period.key);
        if (periodValueColumn) row[period.label] = sourceRow[periodValueColumn];
      });
    });
  }
  ratioLabels.forEach(([label, key]) => {
    const row = getRow(label);
    periods.forEach((period) => {
      const value = report.financial_ratios?.[period.key]?.[key];
      if (value !== null && value !== undefined) row[period.label] = value;
    });
  });
  const rows = [...rowsByLabel.values()].filter((row) =>
    periods.some((period) => row[period.label] !== null && row[period.label] !== undefined),
  );

  const table = document.createElement('table');
  const head = document.createElement('thead');
  const headRow = document.createElement('tr');
  columns.forEach((column) => {
    const cell = document.createElement('th');
    cell.textContent = column;
    headRow.append(cell);
  });
  head.append(headRow);
  const body = document.createElement('tbody');
  rows.forEach((item) => {
    const row = document.createElement('tr');
    columns.forEach((column) => {
      const cell = document.createElement('td');
      const value = item[column];
      if (typeof value !== 'number') {
        cell.textContent = value ?? '—';
      } else if (/%|рентабельн|маржа|margin/i.test(item.Показатель)
        || ratioLabels.some(([label, , kind]) => label === item.Показатель && kind === 'percent')) {
        const percentage = Math.abs(value) <= 1 ? value * 100 : value;
        cell.textContent = `${ratioFormat.format(percentage)}%`;
      } else if (/коэффициент|ликвидност|индекс|нагрузка|ratio|leverage/i.test(item.Показатель)
        || ratioLabels.some(([label, , kind]) => label === item.Показатель && kind === 'multiple')) {
        cell.textContent = ratioFormat.format(value);
      } else if (ratioLabels.some(([label, , kind]) => label === item.Показатель && kind === 'days')) {
        cell.textContent = `${ratioFormat.format(value)} дн.`;
      } else {
        cell.textContent = currency(value);
      }
      row.append(cell);
    });
    body.append(row);
  });
  table.replaceChildren(head, body);
  container.replaceChildren(table);
  container.hidden = rows.length === 0;
}

function renderFinancialAnalysis() {
  const section = document.querySelector('#financial-analysis');
  const visible = Boolean(currentReport && activeView === 'summary');
  section.hidden = !visible;
  if (!visible) return;

  const periodKey = document.querySelector('#period-select').value;
  renderFinancialReconciliation(currentReport);

  const classification = document.querySelector('#cost-classification');
  const results = document.querySelector('#cvp-results');
  const cvp = calculateCvpData(currentReport, periodKey);
  if (!cvp.pnl || !cvp.valueColumn) {
    classification.textContent = 'Для выбранного периода нет распознанной таблицы ОПиУ.';
    results.replaceChildren(makeAnalysisCard('Расчёт недоступен', 'Нет данных'));
    renderCvpChart(null);
    return;
  }

  classification.replaceChildren(...cvp.rows.map(({ label, index, value }) => {
    const item = document.createElement('label');
    item.className = 'cost-classification-row';
    const name = document.createElement('span');
    name.textContent = label;
    const amount = document.createElement('small');
    amount.textContent = currency(value);
    const select = document.createElement('select');
    select.dataset.costRowIndex = String(index);
    for (const [optionValue, optionLabel] of [
      ['', 'Не учитывать'], ['variable', 'Переменные'], ['fixed', 'Постоянные'],
    ]) {
      const option = document.createElement('option');
      option.value = optionValue;
      option.textContent = optionLabel;
      select.append(option);
    }
    select.value = cvpClassifications[index] || '';
    item.append(name, amount, select);
    return item;
  }));

  if (!cvp.classified.length) {
    results.replaceChildren(makeAnalysisCard('Точка безубыточности', 'Назначьте статьи расходов'));
    renderCvpChart(null);
    return;
  }

  const asPercent = (value) => value === null ? 'Нет данных' : `${ratioFormat.format(value * 100)}%`;
  results.replaceChildren(
    makeAnalysisCard('Постоянные расходы', currency(cvp.fixedCosts)),
    makeAnalysisCard('Переменные расходы', currency(cvp.variableCosts)),
    makeAnalysisCard('Маржинальный доход', cvp.contribution === null ? 'Нет данных' : currency(cvp.contribution)),
    makeAnalysisCard('Бухгалтерская точка безубыточности (EBIT = 0)', cvp.breakEven === null ? 'Нет данных' : currency(cvp.breakEven), 'Включает амортизацию в постоянных расходах.'),
    makeAnalysisCard('Денежная точка безубыточности (Cash BEP)', cvp.cashBreakEven === null ? 'Нет данных' : currency(cvp.cashBreakEven), `Из постоянных расходов вычтена амортизация: ${currency(cvp.fixedDepreciation)}.`),
    makeAnalysisCard('Запас прочности', asPercent(cvp.marginOfSafety)),
    makeAnalysisCard('Операционный рычаг', cvp.dol === null ? 'Нет данных' : ratioFormat.format(cvp.dol)),
  );
  renderCvpChart(cvp);
}

function tableData(config) {
  if (config.table === 'summary') {
    return { columns: [], rows: [] };
  }
  return currentReport.tables[config.table] || { columns: [], rows: [] };
}

function renderTable(config) {
  const data = tableData(config);
  const table = document.querySelector('#report-table');
  table.classList.toggle('summary-table', config.table === 'summary');
  document.querySelector('#table-section').hidden = (data.rows || []).length === 0;
  const head = document.createElement('thead');
  const headerRow = document.createElement('tr');
  for (const column of data.columns || []) {
    const cell = document.createElement('th');
    cell.textContent = column;
    headerRow.append(cell);
  }
  head.append(headerRow);
  const body = document.createElement('tbody');
  for (const row of data.rows || []) {
    const tableRow = document.createElement('tr');
    for (const column of data.columns || []) {
      const cell = document.createElement('td');
      const value = row[column];
      cell.textContent = formattedTableValue(value, row[data.columns[0]] || '');
      tableRow.append(cell);
    }
    body.append(tableRow);
  }
  table.replaceChildren(head, body);
  document.querySelector('#row-count').textContent = `${(data.rows || []).length} СТРОК`;
  document.querySelector('#table-title').textContent = data.title || currentReport.tables[config.table]?.title || config.tableTitle;
}

function appendPrintTable(container, title, columns, rows) {
  if (!rows?.length) return;
  const section = document.createElement('section');
  section.className = 'print-section';
  const heading = document.createElement('h2');
  heading.textContent = title;
  const table = document.createElement('table');
  table.className = 'print-table';
  const head = document.createElement('thead');
  const headerRow = document.createElement('tr');
  for (const column of columns) {
    const cell = document.createElement('th');
    cell.textContent = column;
    headerRow.append(cell);
  }
  head.append(headerRow);
  const body = document.createElement('tbody');
  for (const row of rows) {
    const tableRow = document.createElement('tr');
    for (const column of columns) {
      const cell = document.createElement('td');
      const value = row[column];
      cell.textContent = formattedTableValue(value, row[columns[0]] || '');
      tableRow.append(cell);
    }
    body.append(tableRow);
  }
  table.append(head, body);
  section.append(heading, table);
  container.append(section);
}

function appendPrintAnswer(container, text) {
  const maxBlockLength = 160;
  const section = document.createElement('section');
  section.className = 'print-section';
  const title = document.createElement('h2');
  title.textContent = 'Анализ Gemini';
  section.append(title);

  const sentences = text
    .replace(/\r\n?/g, '\n')
    .replace(/\s+---\s+(?=#{1,6}\s)/g, '\n\n')
    .replace(/\s+(?=#{1,6}\s)/g, '\n')
    .split(/(?<=[.!?])\s+|\n+/u)
    .map((part) => part.trim())
    .filter(Boolean);

  let block = '';
  const appendBlock = () => {
    if (!block) return;
    const paragraph = document.createElement('p');
    paragraph.className = 'print-answer-block';
    paragraph.textContent = block;
    section.append(paragraph);
    block = '';
  };

  for (const sentence of sentences) {
    let remaining = sentence;
    while (remaining.length > maxBlockLength) {
      let splitAt = remaining.lastIndexOf(' ', maxBlockLength);
      if (splitAt < 1) splitAt = maxBlockLength;
      const part = remaining.slice(0, splitAt).trim();
      if (block && `${block} ${part}`.length > maxBlockLength) appendBlock();
      block = block ? `${block} ${part}` : part;
      appendBlock();
      remaining = remaining.slice(splitAt).trim();
    }

    if (block && `${block} ${remaining}`.length > maxBlockLength) appendBlock();
    block = block ? `${block} ${remaining}` : remaining;
  }
  appendBlock();
  container.append(section);
}

function preparePrintReport() {
  const container = document.querySelector('#print-report');
  container.replaceChildren();
  const heading = document.createElement('h1');
  const companyName = findCompanyName(currentReport);
  heading.textContent = companyName
    ? `Финансовый отчёт — ${companyName}`
    : 'Финансовый отчёт';
  if (companyName) {
    heading.dataset.companyName = companyName;
  }
  container.append(heading);
  const metadata = document.createElement('p');
  metadata.className = 'print-meta';
  metadata.textContent = [
    document.querySelector('#report-source').textContent,
    companyName,
    (currentReport.periods || []).map((period) => period.label).join(' · '),
  ].filter(Boolean).join(' | ');
  container.append(metadata);

  if (currentReport.summary?.length) {
    const summaryColumns = ['Показатель', ...(currentReport.periods || []).map((period) => period.label)];
    appendPrintTable(container, 'Сводные показатели', summaryColumns, currentReport.summary);
  }

  for (const [tableName, table] of Object.entries(currentReport.tables || {})) {
    appendPrintTable(container, table.title || tableName, table.columns || [], table.rows || []);
  }

  const aiAnswer = document.querySelector('#ai-answer');
  if (!aiAnswer.hidden && aiAnswer.textContent.trim()) {
    appendPrintAnswer(container, aiAnswer.textContent);
  }
}

async function downloadPdf(moduleName = activeModule, button = document.querySelector('#print-trigger')) {
  if (moduleName === 'reporting' && !currentReport) {
    showNotice('Сначала загрузите отчёт для экспорта в PDF.', true);
    return;
  }
  const language = await chooseExportLanguage();
  if (!language) return;
  const originalLabel = button.textContent;
  const sourceName = moduleSourceName(moduleName);
  const exportedTitle = language === 'en' ? moduleTitlesEn[moduleName] : moduleTitles[moduleName];
  const filename = `${sourceName}-${exportedTitle}.pdf`.replace(/[^\p{L}\p{N}_.-]+/gu, '-');
  button.disabled = true;
  button.textContent = 'Готовлю PDF…';

  try {
    recalculateModule(moduleName);
    const reportAnswer = document.querySelector('#ai-answer');
    const moduleAnswer = document.querySelector(`[data-ai-answer="${moduleName}"]`);
    const aiText = moduleName === 'reporting'
      ? (!reportAnswer.hidden ? reportAnswer.textContent : '')
      : (moduleAnswer && !moduleAnswer.hidden ? moduleAnswer.textContent : '');
    const moduleData = moduleName === 'reporting' ? {} : moduleResults[moduleName];
    const response = await fetch('/api/pdf/', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        report: moduleName === 'reporting' ? currentReport : {},
        module: moduleName,
        language,
        module_title: moduleTitles[moduleName],
        module_data: moduleData,
        ai_answer: aiText,
        source_name: sourceName,
      }),
    });
    if (!response.ok) {
      const body = await response.json();
      throw new Error(body.detail || 'Не удалось создать PDF.');
    }
    const blob = await response.blob();
    if (!blob.size) throw new Error('PDF-файл пуст.');
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = filename;
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    showNotice(`PDF сохранён: ${filename}`);
  } catch (error) {
    showNotice(error.message || 'Не удалось создать PDF. Попробуйте ещё раз или воспользуйтесь печатью браузера.', true);
  } finally {
    button.disabled = false;
    button.textContent = originalLabel;
  }
}

async function choosePresentationModules() {
  const dialog = document.querySelector('#presentation-dialog');
  dialog.querySelectorAll('[data-presentation-module]').forEach((checkbox) => {
    checkbox.checked = checkbox.value === activeModule;
    checkbox.disabled = checkbox.value === 'reporting' && !currentReport;
  });
  dialog.showModal();
  return new Promise((resolve) => {
    dialog.addEventListener('close', () => {
      if (dialog.returnValue !== 'confirm') {
        resolve(null);
        return;
      }
      resolve({
        modules: [...dialog.querySelectorAll('[data-presentation-module]:checked')].map((checkbox) => checkbox.value),
        language: document.querySelector('#presentation-language-select').value,
      });
    }, { once: true });
  });
}

async function downloadPresentation(button = document.querySelector('#presentation-trigger')) {
  const selection = await choosePresentationModules();
  if (!selection) return;
  if (!selection.modules.length) {
    showNotice('Выберите хотя бы один модуль для презентации.', true);
    return;
  }

  const originalLabel = button.textContent;
  button.disabled = true;
  button.textContent = 'Готовлю презентацию…';
  try {
    const moduleData = {};
    for (const moduleName of selection.modules) {
      recalculateModule(moduleName);
      if (moduleName === 'reporting' && currentReport) {
        const cvp = calculateCvpData(currentReport, document.querySelector('#period-select').value);
        const metricLabels = {
          rev: 'Выручка', cogs: 'Себестоимость', gross: 'Валовая прибыль', ebitda: 'EBITDA',
          da: 'Амортизация', ebit: 'Операционная прибыль (EBIT)', net_inc: 'Чистая прибыль',
          ocf: 'Операционный денежный поток (OCF)', icf: 'Инвестиционный денежный поток (ICF)',
          fcf: 'Финансовый денежный поток', net_cf: 'Чистое изменение денежных средств',
          fcff: 'Свободный денежный поток (FCFF)', cash_end: 'Денежные средства на конец периода',
          cur_assets: 'Оборотные активы', lt_assets: 'Внеоборотные активы', tot_assets: 'Итого активы',
          equity: 'Собственный капитал', lt_liab: 'Долгосрочные обязательства',
          st_liab: 'Краткосрочные обязательства', tot_passives: 'Итого капитал и обязательства',
        };
        const reportingMetrics = Object.fromEntries(Object.entries(currentMetrics()).map(([key, value]) => [
          metricLabels[key] || key,
          value,
        ]));
        const reportingTables = currentReport.summary?.length
          ? [{ title: 'Показатели отчётности', columns: ['Показатель', ...activePeriods().map((period) => period.label)], rows: currentReport.summary }]
          : [];
        if (cvp.classified.length) {
          reportingMetrics['Бухгалтерская точка безубыточности (EBIT = 0)'] = cvp.breakEven;
          reportingMetrics['Денежная точка безубыточности'] = cvp.cashBreakEven;
          reportingTables.push({
            title: 'Точки безубыточности (CVP)',
            columns: ['Показатель', 'Описание', 'Выручка безубыточности'],
            rows: [
              {
                Показатель: 'Бухгалтерская (операционная) точка безубыточности (по ОПиУ)',
                Описание: 'Учитывает все постоянные расходы, включая амортизацию; порог операционной прибыли EBIT = 0.',
                'Выручка безубыточности': cvp.breakEven,
              },
              {
                Показатель: 'Денежная точка безубыточности',
                Описание: 'Из постоянных расходов вычитается включенная в них амортизация, так как она не требует денежных выплат. Показывает минимальную выручку для покрытия денежных расходов и снижения риска кассового разрыва.',
                'Выручка безубыточности': cvp.cashBreakEven,
              },
            ],
          });
        }
        moduleData.reporting = {
          metrics: reportingMetrics,
          assessment: document.querySelector('#ai-answer').hidden
            ? 'Финансовая отчётность загружена и доступна в отчёте.'
            : document.querySelector('#ai-answer').textContent,
          tables: reportingTables,
          ...(cvp.classified.length && cvp.variableCostRatio !== null ? {
            cvp_chart: {
              max_revenue: cvp.chartMaxRevenue,
              variable_cost_ratio: cvp.variableCostRatio,
              fixed_costs: cvp.fixedCosts,
              cash_fixed_costs: cvp.cashFixedCosts,
            },
          } : {}),
        };
      } else if (moduleName !== 'reporting') {
        moduleData[moduleName] = moduleResults[moduleName] || {};
      }
    }

    const sourceName = currentFile?.name.replace(/\.[^.]+$/, '') || 'financial-presentation';
    const response = await fetch('/api/presentation/', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        report: currentReport || {},
        selected_modules: selection.modules,
        module_data: moduleData,
        language: selection.language,
        source_name: sourceName,
      }),
    });
    if (!response.ok) {
      const body = await response.json();
      throw new Error(body.detail || 'Не удалось сформировать презентацию.');
    }
    const blob = await response.blob();
    if (!blob.size) throw new Error('PDF-презентация пуста.');
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `${sourceName}-presentation.pdf`;
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    showNotice('Презентация сохранена в PDF.');
  } catch (error) {
    showNotice(error.message || 'Не удалось сформировать презентацию.', true);
  } finally {
    button.disabled = false;
    button.textContent = originalLabel;
  }
}

async function downloadExcel(moduleName = activeModule, button = document.querySelector('#excel-trigger')) {
  if (moduleName === 'reporting' && !currentReport) {
    showNotice('Сначала загрузите отчёт для экспорта в Excel.', true);
    return;
  }
  const language = await chooseExportLanguage();
  if (!language) return;
  const originalLabel = button.textContent;
  const sourceName = moduleSourceName(moduleName);
  const exportedTitle = language === 'en' ? moduleTitlesEn[moduleName] : moduleTitles[moduleName];
  const filename = `${sourceName}-${exportedTitle}.xlsx`.replace(/[^\p{L}\p{N}_.-]+/gu, '-');
  button.disabled = true;
  button.textContent = 'Готовлю Excel…';

  try {
    recalculateModule(moduleName);
    const reportAnswer = document.querySelector('#ai-answer');
    const moduleAnswer = document.querySelector(`[data-ai-answer="${moduleName}"]`);
    const aiText = moduleName === 'reporting'
      ? (!reportAnswer.hidden ? reportAnswer.textContent : '')
      : (moduleAnswer && !moduleAnswer.hidden ? moduleAnswer.textContent : '');
    const response = await fetch('/api/excel/', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        report: moduleName === 'reporting' ? currentReport : {},
        module: moduleName,
        language,
        module_title: moduleTitles[moduleName],
        module_data: moduleName === 'reporting' ? {} : moduleResults[moduleName],
        ai_answer: aiText,
        source_name: sourceName,
      }),
    });
    if (!response.ok) {
      const body = await response.json();
      throw new Error(body.detail || 'Не удалось создать Excel-файл.');
    }
    const blob = await response.blob();
    if (!blob.size) throw new Error('Excel-файл пуст.');
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = filename;
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    showNotice(`Excel сохранён: ${filename}`);
  } catch (error) {
    showNotice(error.message || 'Не удалось создать Excel-файл.', true);
  } finally {
    button.disabled = false;
    button.textContent = originalLabel;
  }
}

function chooseExportLanguage() {
  const dialog = document.querySelector('#export-language-dialog');
  dialog.showModal();
  return new Promise((resolve) => {
    dialog.addEventListener('close', () => {
      resolve(dialog.returnValue === 'confirm'
        ? document.querySelector('#export-language-select').value
        : null);
    }, { once: true });
  });
}

function chartValues(key) {
  return activePeriods().map((period) => {
    const metrics = metricsForPeriod(period.key);
    if (key === 'liabilities') return (metrics.lt_liab || 0) + (metrics.st_liab || 0);
    return metrics[key] || 0;
  });
}

function renderChart(config) {
  document.querySelector('#chart-title').textContent = config.chartTitle;
  const chartSection = document.querySelector('#chart-section');
  const hasMetrics = activePeriods().some((period) => Object.keys(metricsForPeriod(period.key)).length);
  chartSection.hidden = !config.traces.length || !hasMetrics;
  if (chartSection.hidden || !window.Plotly) return;
  const traces = config.traces.map(([name, key, color]) => ({
    name,
    x: activePeriods().map((period) => period.label),
    y: chartValues(key),
    type: 'bar',
    marker: { color },
    hovertemplate: `${name}<br>%{x}: %{y:,.0f} ед. книги<extra></extra>`,
  }));
  window.Plotly.react('chart', traces, {
    barmode: 'group',
    margin: { t: 12, r: 12, b: 42, l: 56 },
    paper_bgcolor: 'rgba(0,0,0,0)',
    plot_bgcolor: 'rgba(0,0,0,0)',
    font: { family: 'DM Sans, sans-serif', color: '#66756e', size: 11 },
    legend: { orientation: 'h', y: -0.22 },
    xaxis: { type: 'category', fixedrange: true, showgrid: false },
    yaxis: { fixedrange: true, gridcolor: '#edf0ec', zerolinecolor: '#dce2dc', tickformat: ',.0f' },
    hoverlabel: { bgcolor: '#173d35', font: { color: '#fff' } },
  }, { responsive: true, displayModeBar: false });
}

function renderView() {
  if (!currentReport) return;
  const baseConfig = viewConfig[activeView] || dynamicViews[activeView];
  if (!baseConfig) return;
  const hasSummaryData = currentReport.summary?.length || currentReport.tables?.kpi?.rows?.length;
  const config = activeView === 'summary'
    ? { ...baseConfig, metrics: [], ...(!hasSummaryData ? { traces: [], chartTitle: '' } : {}) }
    : baseConfig;
  document.querySelector('#view-kicker').textContent = config.kicker;
  document.querySelector('#view-title').textContent = config.title;
  document.querySelector('#ai-section').hidden = activeView !== 'summary';
  renderMetrics(config);
  renderFinancialAnalysis();
  renderChart(config);
  renderTable(config);
}

async function loadFromDatabase() {
  try {
    const response = await fetch('/api/report/');
    const report = await responseJson(response);
    setConnection(true, 'Neon подключён');
    displayReport(report, 'NEON DATABASE');
  } catch (error) {
    setConnection(false, 'Ожидает загрузки');
    showNotice(error.message, false);
  }
}

async function chooseLineMapping(file, mappings = lineMappings) {
  const form = new FormData();
  form.append('file', file);
  form.append('mapping', '{}');
  const initialReport = await responseJson(await fetch('/api/analyze/', { method: 'POST', body: form }));
  const candidates = new Map();
  for (const tableName of ['pnl', 'balance', 'cashflow']) {
    const table = initialReport.tables?.[tableName];
    if (!table) continue;
    for (const row of table.rows || []) {
      const label = String(row[table.columns[0]] ?? '').trim();
      if (label) candidates.set(label, tableName);
    }
  }

  const dialog = document.querySelector('#line-mapping-dialog');
  const list = document.querySelector('#line-mapping-list');
  list.replaceChildren();
  const options = [
    ['', 'Не сопоставлять'], ['revenue', 'Выручка'], ['cogs', 'Себестоимость'],
    ['gross_profit', 'Валовая прибыль'], ['ebitda', 'EBITDA'], ['depreciation', 'Амортизация'],
    ['ebit', 'Операционная прибыль (EBIT)'], ['net_income', 'Чистая прибыль'],
    ['cash', 'Деньги'], ['receivables', 'Дебиторская задолженность'], ['inventory', 'Запасы'],
    ['payables', 'Кредиторская задолженность'], ['equity', 'Собственный капитал'],
    ['total_assets', 'Итого активы'], ['interest_expense', 'Процентные расходы'],
  ];
  for (const [label, tableName] of candidates) {
    const row = document.createElement('label');
    row.className = 'line-mapping-row';
    const name = document.createElement('span');
    name.textContent = `${tableName.toUpperCase()} · ${label}`;
    const select = document.createElement('select');
    select.dataset.sourceLabel = label;
    for (const [value, text] of options) {
      const option = document.createElement('option');
      option.value = value;
      option.textContent = text;
      select.append(option);
    }
    if (mappings[label]) select.value = mappings[label];
    row.append(name, select);
    list.append(row);
  }

  dialog.showModal();
  return new Promise((resolve) => {
    dialog.addEventListener('close', () => {
      if (dialog.returnValue === 'confirm') {
        list.querySelectorAll('select[data-source-label]').forEach((select) => {
          if (select.value) mappings[select.dataset.sourceLabel] = select.value;
          else delete mappings[select.dataset.sourceLabel];
        });
      }
      resolve(dialog.returnValue === 'confirm');
    }, { once: true });
  });
}

async function analyzeFile(file) {
  if (!file) return;
  const targetModule = uploadTargetModule;
  if (targetModule === 'reporting') {
    cvpClassifications = {};
    lineMappings = {};
  } else if (targetModule === 'model') {
    modelLineMappings = {};
  }
  const mappings = targetModule === 'model' ? modelLineMappings : lineMappings;
  showNotice('Читаю книгу Excel…');
  const form = new FormData();
  form.append('file', file);
  try {
    if (['reporting', 'model'].includes(targetModule) && Object.keys(mappings).length === 0) {
      await chooseLineMapping(file, mappings);
    }
    form.append('mapping', JSON.stringify(['reporting', 'model'].includes(targetModule) ? mappings : {}));
    const report = await responseJson(await fetch('/api/analyze/', { method: 'POST', body: form }));
    if (targetModule === 'reporting') {
      currentFile = file;
      displayReport(report, file.name);
    } else if (targetModule === 'model') {
      currentModelFile = file;
      currentModelReport = report;
      document.querySelector('#model-base-source').value = 'excel';
      document.querySelector('#model-source-label').textContent = `База модели: ${file.name}`;
      setActiveModule('model');
      runFinancialModel();
      showNotice(`Файл ${file.name} загружен отдельно в финансовую модель.`);
    } else if (targetModule === 'treasury') {
      const importedEntries = extractTreasuryEntries(report);
      if (!importedEntries.length) {
        throw new Error('В книге не найдены движения с датой, суммой и направлением. Проверьте заголовки столбцов.');
      }
      treasuryEntries = [
        ...treasuryEntries.filter((entry) => entry.source !== 'excel'),
        ...importedEntries.map((entry) => ({ ...entry, source: 'excel' })),
      ];
      treasuryFileName = file.name;
      document.querySelector('#treasury-source-label').textContent = `${file.name}: загружено движений ${importedEntries.length}`;
      persistTreasury();
      runTreasury();
      setActiveModule('treasury');
      showNotice(`В казначейство загружено движений: ${importedEntries.length}.`);
    } else if (targetModule === 'budget') {
      const importedPlan = extractBudgetPlan(report);
      const budgetInputs = {
        revenue: '#budget-plan-revenue',
        ebitda: '#budget-plan-ebitda',
        net_income: '#budget-plan-net-income',
        fcff: '#budget-plan-fcff',
      };
      const importedMetrics = Object.entries(importedPlan);
      if (!importedMetrics.length) {
        throw new Error('В файле не найдены показатели плана: выручка, EBITDA, чистая прибыль или FCFF.');
      }
      importedMetrics.forEach(([metric, value]) => {
        document.querySelector(budgetInputs[metric]).value = Math.round(value);
      });
      currentBudgetPlanFileName = file.name;
      document.querySelector('#budget-source-label').textContent = `План загружен из файла ${file.name}.`;
      setActiveModule('budget');
      runBudget();
      showNotice(`Из файла бюджета загружено показателей: ${importedMetrics.length}.`);
    }
    if (targetModule !== 'reporting') {
      setConnection(true, 'Файл обработан');
      return;
    }
    const validation = report.validation || {};
    const coverageLines = (validation.period_coverage || [])
      .filter((item) => item.missing?.length)
      .map((item) => {
        const label = currentReport.periods?.find((period) => period.key === item.period)?.label || item.period;
        return `${label}: проверено ${item.checked} из ${item.expected}; не хватает статей для связей: ${item.missing.join('; ')}`;
      });
    if (validation.issues?.length) {
      const formulaIssues = validation.issues.filter((issue) => issue.relation === 'Формулы Excel без сохраненного результата');
      const issueHeader = formulaIssues.length === validation.issues.length
        ? 'Обнаружены формулы без сохранённых результатов. Пересчитайте их и сохраните книгу:'
        : `Найдены несоответствия (${validation.issues.length}). Проверьте указанные статьи:`;
      const notice = [
        issueHeader,
        ...validation.issues.map((issue) => `• ${issue.message}`),
      ];
      if (coverageLines.length) notice.push('', 'Некоторые связи не удалось проверить:', ...coverageLines);
      showNotice(notice.join('\n'), true);
    } else if (validation.status === 'incomplete' || validation.status === 'partial') {
      showNotice([
        'Проверка неполная. Отчёт обработан, но перечисленные связи не удалось проверить:',
        ...coverageLines,
      ].join('\n'));
    } else {
      showNotice(`Отчёт обработан. Несоответствий не найдено. Проверено связей по периодам: ${validation.period_checks}. Данные не сохраняются в браузере после закрытия страницы.`);
    }
    setConnection(true, 'Файл обработан');
  } catch (error) {
    showNotice(error.message, true);
  }
}

function extractTreasuryEntries(report) {
  const entries = [];
  const normalize = (value) => String(value ?? '').toLocaleLowerCase('ru-RU').replace(/[ё]/g, 'е').trim();
  const numberValue = (value) => {
    if (typeof value === 'number') return Number.isFinite(value) ? value : null;
    const parsed = Number(String(value ?? '').replace(/\s/g, '').replace(',', '.').replace(/[^\d.-]/g, ''));
    return Number.isFinite(parsed) ? parsed : null;
  };
  const dateValue = (value) => {
    // Excel stores dates as day counts from 1899-12-30. Treasury registers
    // often expose these as numbers when the source cell has General format.
    if (typeof value === 'number' && Number.isFinite(value)) {
      const date = new Date(Date.UTC(1899, 11, 30) + Math.floor(value) * 86400000);
      return `${date.getUTCFullYear()}-${String(date.getUTCMonth() + 1).padStart(2, '0')}-${String(date.getUTCDate()).padStart(2, '0')}`;
    }
    const text = String(value ?? '').trim();
    const isoDate = text.match(/^(\d{4})-(\d{2})-(\d{2})/);
    if (isoDate) return `${isoDate[1]}-${isoDate[2]}-${isoDate[3]}`;
    const match = text.match(/^(\d{1,2})[./-](\d{1,2})[./-](\d{4})/);
    if (match) return `${match[3]}-${match[2].padStart(2, '0')}-${match[1].padStart(2, '0')}`;
    const date = new Date(text);
    return Number.isNaN(date.getTime()) ? '' : `${date.getUTCFullYear()}-${String(date.getUTCMonth() + 1).padStart(2, '0')}-${String(date.getUTCDate()).padStart(2, '0')}`;
  };
  for (const table of Object.values(report.tables || {})) {
    const columns = table.columns || [];
    const findColumn = (pattern) => columns.find((column) => pattern.test(normalize(column)));
    const dateColumn = findColumn(/дата|date/);
    const nameColumn = findColumn(/назнач|контрагент|описан|платеж|получател|поставщик|наименован|purpose|counterparty|description/);
    const typeColumn = findColumn(/тип|вид|операц|направлен|type|direction/);
    const amountColumn = findColumn(/сумм|amount|сумма платежа/);
    const inflowColumn = findColumn(/поступлен|приход|зачислен|кредит|inflow|income|receipt/);
    const outflowColumn = findColumn(/выплат|расход|списан|дебет|outflow|expense|payment/);
    if (!dateColumn || (!amountColumn && !inflowColumn && !outflowColumn)) continue;

    for (const row of table.rows || []) {
      const date = dateValue(row[dateColumn]);
      if (!date) continue;
      const name = String((nameColumn && row[nameColumn]) || 'Движение из Excel').trim();
      const typeText = normalize(typeColumn && row[typeColumn]);
      const statusText = normalize(row[findColumn(/статус|status/) || '']);
      const status = /выполн|оплачен|исполн|paid|complete/.test(statusText)
        ? 'paid'
        : /подтверж|согласован|confirmed/.test(statusText) ? 'confirmed' : 'planned';
      const addEntry = (amount, type) => {
        if (amount === null || amount === 0) return;
        entries.push({ date, name, amount: Math.abs(amount), type, status });
      };
      const inflow = inflowColumn ? numberValue(row[inflowColumn]) : null;
      const outflow = outflowColumn ? numberValue(row[outflowColumn]) : null;
      if (inflowColumn || outflowColumn) {
        addEntry(inflow, 'inflow');
        addEntry(outflow, 'outflow');
      } else {
        const amount = numberValue(row[amountColumn]);
        if (amount !== null) {
          const direction = /выплат|расход|списан|outflow|expense|payment/.test(typeText)
            || amount < 0 ? 'outflow' : 'inflow';
          addEntry(amount, direction);
        }
      }
    }
  }
  return entries;
}

function extractBudgetPlan(report) {
  const plan = {};
  const metrics = [
    ['revenue', 'rev', /выручк|revenue|sales/],
    ['ebitda', 'ebitda', /ebitda/],
    ['net_income', 'net_inc', /чист.{0,12}прибыл|net income|net profit/],
    ['fcff', 'fcff', /fcff|свободн.{0,20}денежн.{0,12}поток|free cash flow to firm/],
  ];
  const numberValue = (value) => {
    if (value === null || value === undefined || value === '') return null;
    if (typeof value === 'number') return Number.isFinite(value) ? value : null;
    const parsed = Number(String(value).replace(/\s/g, '').replace(',', '.').replace(/[^\d.-]/g, ''));
    return Number.isFinite(parsed) ? parsed : null;
  };
  const modelPeriods = Object.values(report.model || {});
  const latestModel = modelPeriods.at(-1) || {};
  for (const [planKey, modelKey] of metrics) {
    const value = numberValue(latestModel[modelKey]);
    if (value !== null) plan[planKey] = value;
  }

  for (const table of Object.values(report.tables || {})) {
    const columns = table.columns || [];
    if (columns.length < 2) continue;
    const labelColumn = columns[0];
    const valueColumns = columns.slice(1).reverse();
    for (const row of table.rows || []) {
      const label = String(row[labelColumn] ?? '').toLocaleLowerCase('ru-RU').replace(/[ё]/g, 'е');
      for (const [planKey, , pattern] of metrics) {
        if (plan[planKey] !== undefined || !pattern.test(label)) continue;
        for (const column of valueColumns) {
          const value = numberValue(row[column]);
          if (value !== null) {
            plan[planKey] = value;
            break;
          }
        }
      }
    }
  }
  return plan;
}

function moduleContext(moduleName) {
  if (moduleName === 'reporting') {
    return {
      view: activeView,
      view_title: document.querySelector('#view-title').textContent,
      selected_period: document.querySelector('#period-select').selectedOptions[0]?.textContent || '',
      metrics: currentMetrics(),
      visible_table: tableData(viewConfig[activeView] || dynamicViews[activeView] || {}).rows?.slice(0, 80) || [],
    };
  }
  return moduleResults[moduleName] || {};
}

async function askAi(question = '', moduleName = 'reporting', button = null) {
  if (moduleName === 'reporting' && !currentReport) {
    showNotice('Загрузите финансовый отчёт, чтобы получить AI-анализ.', true);
    return;
  }
  recalculateModule(moduleName);
  const activeButton = button || (question ? document.querySelector('#ask-button') : document.querySelector('#audit-button'));
  const answer = moduleName === 'reporting'
    ? document.querySelector('#ai-answer')
    : document.querySelector(`[data-ai-answer="${moduleName}"]`);
  if (!answer || !activeButton) return;
  activeButton.disabled = true;
  answer.hidden = false;
  answer.textContent = 'Анализирую данные…';
  try {
    const result = await responseJson(await fetch('/api/ai/', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        module: moduleName,
        report: (moduleName === 'model' ? currentModelReport || currentReport : currentReport) || {},
        module_context: moduleContext(moduleName),
        question,
      }),
    }));
    answer.textContent = result.answer;
  } catch (error) {
    answer.textContent = error.message;
  } finally {
    activeButton.disabled = false;
  }
}

async function saveToDatabase() {
  if (!currentFile) {
    showNotice('Для сохранения загрузите Excel-файл.', true);
    return;
  }
  const password = document.querySelector('#admin-password').value;
  if (!password) {
    showNotice('Введите пароль администратора.', true);
    return;
  }
  const form = new FormData();
  form.append('file', currentFile);
  form.append('mapping', JSON.stringify(lineMappings));
  form.append('admin_password', password);
  form.append('mode', document.querySelector('#save-mode').value);
  const button = document.querySelector('#save-button');
  button.disabled = true;
  try {
    const result = await responseJson(await fetch('/api/save/', { method: 'POST', body: form }));
    showNotice(result.mode === 'replace' ? 'Отчёт сохранён в Neon с заменой прежних данных.' : 'Строки отчёта добавлены в Neon.');
  } catch (error) {
    showNotice(error.message, true);
  } finally {
    button.disabled = false;
  }
}

document.querySelector('#upload-trigger').addEventListener('click', () => {
  uploadTargetModule = ['reporting', 'model', 'treasury', 'budget'].includes(activeModule) ? activeModule : 'reporting';
  elements.fileInput.click();
});
document.querySelector('#empty-upload').addEventListener('click', () => {
  uploadTargetModule = 'reporting';
  elements.fileInput.click();
});
document.querySelector('#model-import').addEventListener('click', () => {
  uploadTargetModule = 'model';
  elements.fileInput.click();
});
document.querySelector('#treasury-import-file').addEventListener('click', () => {
  uploadTargetModule = 'treasury';
  elements.fileInput.click();
});
document.querySelector('#budget-import-file').addEventListener('click', () => {
  uploadTargetModule = 'budget';
  elements.fileInput.click();
});
elements.fileInput.addEventListener('change', (event) => {
  const file = event.target.files[0];
  analyzeFile(file);
  event.target.value = '';
});
document.querySelector('#period-select').addEventListener('change', renderView);
document.querySelector('#cost-classification').addEventListener('change', (event) => {
  const select = event.target.closest('select[data-cost-row-index]');
  if (!select) return;
  const index = select.dataset.costRowIndex;
  if (select.value) cvpClassifications[index] = select.value;
  else delete cvpClassifications[index];
  renderFinancialAnalysis();
});
document.querySelector('#frequency-control').addEventListener('click', (event) => {
  const button = event.target.closest('button[data-frequency]');
  if (!button || button.hidden) return;
  activeFrequency = button.dataset.frequency;
  document.querySelectorAll('#frequency-control button').forEach((item) => {
    item.classList.toggle('is-active', item === button);
  });
  updatePeriodSelect(activePeriods());
  renderView();
});
document.querySelector('.navigation').addEventListener('click', (event) => {
  const button = event.target.closest('.nav-item');
  if (!button || button.hidden) return;
  activeView = button.dataset.view;
  document.querySelectorAll('.nav-item').forEach((item) => item.classList.toggle('is-active', item === button));
  renderView();
});
document.querySelector('#audit-button').addEventListener('click', (event) => askAi('', 'reporting', event.currentTarget));
document.querySelector('#ask-button').addEventListener('click', () => {
  const input = document.querySelector('#question-input');
  if (input.value.trim()) askAi(input.value.trim(), 'reporting', document.querySelector('#ask-button'));
});
document.querySelector('#question-input').addEventListener('keydown', (event) => {
  if (event.key === 'Enter') document.querySelector('#ask-button').click();
});
document.querySelector('#save-button').addEventListener('click', saveToDatabase);
document.querySelector('#presentation-trigger').addEventListener('click', (event) => downloadPresentation(event.currentTarget));
document.querySelector('#print-trigger').addEventListener('click', (event) => downloadPdf(activeModule, event.currentTarget));
document.querySelector('#excel-trigger').addEventListener('click', (event) => downloadExcel(activeModule, event.currentTarget));

document.querySelectorAll('[data-ai-generate]').forEach((button) => {
  button.addEventListener('click', () => askAi('', button.dataset.aiGenerate, button));
});
document.querySelectorAll('[data-ai-ask]').forEach((button) => {
  button.addEventListener('click', () => {
    const moduleName = button.dataset.aiAsk;
    const input = document.querySelector(`[data-ai-question="${moduleName}"]`);
    askAi(input.value.trim(), moduleName, button);
  });
});
document.querySelectorAll('[data-ai-question]').forEach((input) => {
  input.addEventListener('keydown', (event) => {
    if (event.key === 'Enter') {
      const moduleName = input.dataset.aiQuestion;
      document.querySelector(`[data-ai-ask="${moduleName}"]`).click();
    }
  });
});
let activeModule = 'reporting';

function setActiveModule(moduleName) {
  activeModule = moduleName;
  document.querySelectorAll('.module-nav-item').forEach((item) => {
    item.classList.toggle('is-active', item.dataset.module === moduleName);
  });
  document.querySelector('#report-subnavigation').hidden = moduleName !== 'reporting';
  document.querySelector('#empty-state').hidden = moduleName !== 'reporting' || !!currentReport;
  document.querySelector('#dashboard').hidden = moduleName !== 'reporting' || !currentReport;
  document.querySelector('#model-module').hidden = moduleName !== 'model';
  document.querySelector('#valuation-module').hidden = moduleName !== 'valuation';
  document.querySelector('#investment-module').hidden = moduleName !== 'investment';
  document.querySelector('#budget-module').hidden = moduleName !== 'budget';
  document.querySelector('#treasury-module').hidden = moduleName !== 'treasury';
  document.querySelector('.page-heading').hidden = moduleName !== 'reporting';
  const canExport = moduleName !== 'reporting' || !!currentReport;
  const presentationButton = document.querySelector('#presentation-trigger');
  const pdfButton = document.querySelector('#print-trigger');
  const excelButton = document.querySelector('#excel-trigger');
  const uploadButton = document.querySelector('#upload-trigger');
  const uploadLabels = {
    reporting: 'Загрузить отчётность',
    model: 'Загрузить файл модели',
    treasury: 'Загрузить движение денег',
    budget: 'Загрузить бюджетный файл',
  };
  uploadButton.hidden = !uploadLabels[moduleName];
  uploadButton.textContent = uploadLabels[moduleName] || 'Загрузить Excel';
  presentationButton.hidden = false;
  pdfButton.hidden = false;
  excelButton.hidden = false;
  presentationButton.disabled = !canExport;
  pdfButton.disabled = !canExport;
  excelButton.disabled = !canExport;
  pdfButton.setAttribute('aria-label', `Скачать ${moduleExportLabels[moduleName]} в PDF`);
  pdfButton.title = `Скачать ${moduleExportLabels[moduleName]} в PDF`;
  excelButton.setAttribute('aria-label', `Скачать ${moduleExportLabels[moduleName]} в Excel`);
  excelButton.title = `Скачать ${moduleExportLabels[moduleName]} в Excel`;

  const headings = {
    reporting: ['ФИНАНСОВЫЙ ОБЗОР', 'Отчётность'],
    model: ['ФИНАНСОВОЕ ПРОЕКТИРОВАНИЕ', 'Финансовая модель'],
    valuation: ['ОЦЕНКА СТОИМОСТИ БИЗНЕСА', 'Оценка стоимости компании'],
    investment: ['ИНВЕСТИЦИОННЫЙ АНАЛИЗ', 'Оценка инвестиций'],
    budget: ['УПРАВЛЕНИЕ БЮДЖЕТОМ', 'Бюджетирование'],
    treasury: ['УПРАВЛЕНИЕ ЛИКВИДНОСТЬЮ', 'Казначейство'],
  };
  document.querySelector('#view-kicker').textContent = headings[moduleName][0];
  document.querySelector('#view-title').textContent = headings[moduleName][1];
  if (moduleName === 'model') runFinancialModel();
  if (moduleName === 'valuation') runValuation();
  if (moduleName === 'investment') runInvestment();
  if (moduleName === 'budget') runBudget();
}

function recalculateModule(moduleName) {
  if (moduleName === 'model') runFinancialModel();
  if (moduleName === 'valuation') runValuation();
  if (moduleName === 'investment') runInvestment();
  if (moduleName === 'budget') runBudget();
  if (moduleName === 'treasury') runTreasury();
}

document.querySelector('.module-navigation').addEventListener('click', (event) => {
  const button = event.target.closest('.module-nav-item');
  if (button) setActiveModule(button.dataset.module);
});
document.querySelector('.brand').addEventListener('click', (event) => {
  event.preventDefault();
  activeView = 'pnl';
  setActiveModule('reporting');
  renderView();
  window.scrollTo(0, 0);
});

function sourceBaseValue(key, fallback, report = currentReport) {
  if (!report?.model) return fallback;
  const values = Object.values(report.model);
  const value = Number(values.at(-1)?.[key]);
  return Number.isFinite(value) ? value : fallback;
}

function makeForecastCard(container, label, value, note = '') {
  const card = document.createElement('article');
  card.className = 'forecast-card';
  const name = document.createElement('span');
  name.textContent = label;
  const amount = document.createElement('strong');
  amount.textContent = value;
  card.append(name, amount);
  if (note) {
    const detail = document.createElement('em');
    detail.textContent = note;
    card.append(detail);
  }
  container.append(card);
}

function renderModuleChart(elementId, names, series, colors) {
  if (!window.Plotly) return;
  const x = series[0].map((_, index) => `Год ${index + 1}`);
  window.Plotly.react(elementId, series.map((values, index) => ({
    name: names[index], x, y: values, type: 'bar', marker: { color: colors[index] },
  })), {
    barmode: 'group', margin: { t: 12, r: 12, b: 42, l: 56 },
    paper_bgcolor: 'rgba(0,0,0,0)', plot_bgcolor: 'rgba(0,0,0,0)',
    font: { family: 'DM Sans, sans-serif', color: '#66756e', size: 11 },
  }, { responsive: true, displayModeBar: false });
}

let chartResizeFrame = null;
window.addEventListener('resize', () => {
  cancelAnimationFrame(chartResizeFrame);
  chartResizeFrame = requestAnimationFrame(() => {
    if (!window.Plotly) return;
    document.querySelectorAll('.chart').forEach((chart) => {
      if (!chart.closest('[hidden]')) window.Plotly.Plots.resize(chart);
    });
  });
});

function runFinancialModel() {
  const modelReport = currentModelReport || currentReport;
  const baseSource = document.querySelector('#model-base-source').value;
  const useExcelBase = baseSource === 'excel' && Boolean(modelReport?.model);
  document.querySelector('#model-manual-base').hidden = useExcelBase;
  const horizonValue = Number(document.querySelector('#model-horizon').value);
  const horizon = Math.min(10, Math.max(1, Number.isFinite(horizonValue) ? Math.trunc(horizonValue) : 1));
  const horizonUnit = horizon === 1 ? 'год' : horizon < 5 ? 'года' : 'лет';
  document.querySelector('#model-horizon').value = horizon;
  const growthInput = Number(document.querySelector('#model-growth').value) / 100;
  const marginInput = Number(document.querySelector('#model-ebitda-margin').value) / 100;
  const taxInput = Number(document.querySelector('#model-tax-rate').value) / 100;
  const capexInput = Number(document.querySelector('#model-capex').value) / 100;
  const nwcInput = Number(document.querySelector('#model-nwc').value) / 100;
  const loanRate = Number(document.querySelector('#model-loan-rate').value) / 100;
  const depreciationRate = Number(document.querySelector('#model-depreciation').value) / 100;
  const dividendRate = Number(document.querySelector('#model-dividends').value) / 100;
  const scenario = document.querySelector('#model-scenario').value;
  const scenarioFactor = scenario === 'optimistic' ? 1.12 : scenario === 'pessimistic' ? 0.88 : 1;
  const manualRevenue = Number(document.querySelector('#model-base-revenue').value);
  const manualPpe = Number(document.querySelector('#model-base-ppe').value);
  const manualDebt = Number(document.querySelector('#model-base-debt').value);
  const baseRevenue = useExcelBase
    ? sourceBaseValue('rev', 1000000, modelReport)
    : Number.isFinite(manualRevenue) ? manualRevenue : 0;
  const basePpe = useExcelBase
    ? sourceBaseValue('ppe', 0, modelReport)
    : Number.isFinite(manualPpe) ? manualPpe : 0;
  const debtBase = useExcelBase
    ? sourceBaseValue('lt_liab', 0, modelReport) + sourceBaseValue('st_liab', 0, modelReport)
    : Number.isFinite(manualDebt) ? manualDebt : 0;
  let revenue = baseRevenue;
  let ppeBookValue = basePpe;
  let previousNwc = baseRevenue * nwcInput;
  const margin = marginInput * scenarioFactor;
  const growth = growthInput * (scenario === 'optimistic' ? 1.15 : scenario === 'pessimistic' ? 0.75 : 1);
  const forecasts = [];

  for (let index = 1; index <= horizon; index += 1) {
    revenue *= 1 + growth;
    const ebitda = revenue * margin;
    const depreciation = Math.max(ppeBookValue, 0) * depreciationRate;
    const ebit = ebitda - depreciation;
    const interestExpense = debtBase * loanRate;
    const pretaxIncome = ebit - interestExpense;
    const netIncome = pretaxIncome - Math.max(pretaxIncome, 0) * taxInput;
    const capex = revenue * capexInput;
    const endingPpe = ppeBookValue + capex - depreciation;
    const nwc = revenue * nwcInput;
    const changeNwc = nwc - previousNwc;
    const dividends = Math.max(netIncome, 0) * dividendRate;
    const fcff = ebit - Math.max(ebit, 0) * taxInput + depreciation - capex - changeNwc;
    forecasts.push({
      year: index,
      revenue,
      ebitda,
      depreciation,
      ppe_book_value: ppeBookValue,
      ending_ppe: endingPpe,
      ebit,
      interest_expense: interestExpense,
      net_income: netIncome,
      capex,
      nwc,
      change_nwc: changeNwc,
      dividends,
      fcff,
    });
    ppeBookValue = endingPpe;
    previousNwc = nwc;
  }

  const container = document.querySelector('#model-results');
  container.replaceChildren();
  forecasts.forEach((forecast) => {
    makeForecastCard(container, `${forecast.year}-й прогнозный год`, currency(forecast.revenue), `Чистая прибыль ${currency(forecast.net_income)} · FCFF ${currency(forecast.fcff)}`);
  });
  renderModuleChart('model-chart', ['Выручка', 'EBITDA', 'FCFF'], [
    forecasts.map((item) => item.revenue),
    forecasts.map((item) => item.ebitda),
    forecasts.map((item) => item.fcff),
  ], ['#173d35', '#3987a0', '#e8784d']);

  const scenarioName = { base: 'базовом', optimistic: 'оптимистичном', pessimistic: 'пессимистичном' }[scenario];
  const finalForecast = forecasts.at(-1);
  const sourceDescription = useExcelBase
    ? `База взята из последнего периода ${currentModelReport ? 'файла финансовой модели' : 'загруженной отчётности'}.`
    : baseSource === 'manual'
      ? 'Используется введённая вручную база; данные Excel не применяются.'
      : 'Excel не загружен; используется ручная базовая выручка и обязательства.';
  const assessment = `${sourceDescription} В ${scenarioName} сценарии выручка растёт на ${(growth * 100).toFixed(1)}% в год при марже EBITDA ${(margin * 100).toFixed(1)}%; горизонт — ${horizon} ${horizonUnit}. В ${horizon}-й год выручка составляет ${currency(finalForecast.revenue)}, чистая прибыль — ${currency(finalForecast.net_income)}, FCFF — ${currency(finalForecast.fcff)}. Амортизация составляет ${(depreciationRate * 100).toFixed(1)}% от балансовой стоимости основных средств на начало года (база ${currency(basePpe)}); CAPEX увеличивает их стоимость. Чистый оборотный капитал задан как ${(nwcInput * 100).toFixed(1)}% выручки; проценты рассчитаны по ставке ${(loanRate * 100).toFixed(1)}% на исходные обязательства ${currency(debtBase)}. Дивиденды рассчитаны как ${(dividendRate * 100).toFixed(1)}% положительной чистой прибыли.`;
  document.querySelector('#model-assessment').textContent = assessment;
  document.querySelector('#model-source-label').textContent = useExcelBase
    ? `База модели: ${currentModelFile?.name || currentFile?.name || 'загруженный отчёт'}`
    : baseSource === 'manual'
      ? 'Ручная база; данные Excel не используются.'
      : 'Excel не загружен; задействована ручная база.';
  moduleResults.model = {
    assumptions: {
      'Источник базы': useExcelBase ? 'Excel' : 'Вручную',
      'Горизонт прогноза, лет': horizon,
      'Рост выручки, %': growth * 100,
      'Маржа EBITDA, %': margin * 100,
      'Налоговая ставка, %': taxInput * 100,
      'CAPEX, % выручки': capexInput * 100,
      'Чистый оборотный капитал, % выручки': nwcInput * 100,
      'Ставка по кредиту, %': loanRate * 100,
      'Амортизация, % балансовой стоимости основных средств': depreciationRate * 100,
      'Доля дивидендов, % чистой прибыли': dividendRate * 100,
      Сценарий: scenarioName,
    },
    metrics: {
      'Выручка, база': baseRevenue,
      'Балансовая стоимость основных средств, база': basePpe,
      'Обязательства для расчёта процентов': debtBase,
      [`Выручка, ${horizon}-й год`]: finalForecast.revenue,
      [`EBITDA, ${horizon}-й год`]: finalForecast.ebitda,
      [`Чистая прибыль, ${horizon}-й год`]: finalForecast.net_income,
      [`FCFF, ${horizon}-й год`]: finalForecast.fcff,
    },
    assessment,
    forecasts,
    tables: [{
      title: `Прогноз на ${horizon} ${horizonUnit}`,
      columns: ['Год', 'Выручка', 'EBITDA', 'Балансовая стоимость основных средств на начало года', 'Амортизация', 'Балансовая стоимость основных средств на конец года', 'EBIT', 'Проценты по кредиту', 'Чистая прибыль', 'CAPEX', 'Чистый оборотный капитал', 'Изменение оборотного капитала', 'Дивиденды', 'FCFF'],
      rows: forecasts.map((item) => ({
        Год: item.year,
        Выручка: item.revenue,
        EBITDA: item.ebitda,
        'Балансовая стоимость основных средств на начало года': item.ppe_book_value,
        Амортизация: item.depreciation,
        'Балансовая стоимость основных средств на конец года': item.ending_ppe,
        EBIT: item.ebit,
        'Проценты по кредиту': item.interest_expense,
        'Чистая прибыль': item.net_income,
        CAPEX: item.capex,
        'Чистый оборотный капитал': item.nwc,
        'Изменение оборотного капитала': item.change_nwc,
        Дивиденды: item.dividends,
        FCFF: item.fcff,
      })),
    }],
  };
}

function calculateNPV(rate, flows) {
  if (!Number.isFinite(rate) || rate <= -1) return Number.NaN;
  return flows.reduce((sum, flow, index) => sum + flow / ((1 + rate) ** index), 0);
}

function calculateIRR(flows) {
  if (!flows.some((flow) => flow < 0) || !flows.some((flow) => flow > 0)) return Number.NaN;
  let rate = 0.1;
  for (let iteration = 0; iteration < 100; iteration += 1) {
    let npv = 0;
    let derivative = 0;
    flows.forEach((flow, index) => {
      npv += flow / ((1 + rate) ** index);
      if (index > 0) derivative -= index * flow / ((1 + rate) ** (index + 1));
    });
    if (Math.abs(npv) < 0.0001) break;
    if (!Number.isFinite(derivative) || Math.abs(derivative) < 1e-12) break;
    rate -= npv / derivative;
  }
  return Number.isFinite(rate) && rate > -1 ? rate : Number.NaN;
}

function runValuation() {
  const wacc = Number(document.querySelector('#valuation-wacc').value) / 100;
  const terminalGrowth = Number(document.querySelector('#valuation-terminal-growth').value) / 100;
  const netDebt = Number(document.querySelector('#valuation-net-debt').value);
  const revenueGrowth = Number(document.querySelector('#valuation-revenue-growth').value) / 100;
  const lastRevenue = sourceBaseValue('rev', 1000000);
  const reportedEbitda = sourceBaseValue('ebitda', null);
  const margin = reportedEbitda === null
    ? Number(document.querySelector('#model-ebitda-margin').value) / 100
    : reportedEbitda / lastRevenue;
  const tax = Number(document.querySelector('#model-tax-rate').value) / 100;
  const capexRate = Number(document.querySelector('#model-capex').value) / 100;
  const nwcRate = Number(document.querySelector('#model-nwc').value) / 100;
  let previousRevenue = lastRevenue;
  const forecasts = [1, 2, 3].map((year) => {
    const revenue = lastRevenue * ((1 + revenueGrowth) ** year);
    const ebitda = revenue * margin;
    const changeNwc = (revenue - previousRevenue) * nwcRate;
    previousRevenue = revenue;
    return { year, revenue, fcff: ebitda * (1 - tax) - revenue * capexRate - changeNwc };
  });
  const cashFlows = forecasts.map((item) => item.fcff);
  const validDcf = Number.isFinite(wacc) && Number.isFinite(terminalGrowth)
    && wacc > terminalGrowth && wacc > -1 && terminalGrowth > -1;
  const enterpriseValue = validDcf
    ? cashFlows.reduce((sum, flow, index) => sum + flow / ((1 + wacc) ** (index + 1)), 0)
      + (cashFlows[2] * (1 + terminalGrowth) / (wacc - terminalGrowth)) / ((1 + wacc) ** 3)
    : Number.NaN;
  const equityValue = enterpriseValue - netDebt;

  const cards = document.querySelector('#valuation-cards');
  cards.replaceChildren();
  makeForecastCard(cards, 'Стоимость предприятия', currency(enterpriseValue), 'FCFF и терминальная стоимость');
  makeForecastCard(cards, 'Чистый долг', currency(netDebt), 'Из допущения');
  makeForecastCard(cards, 'Стоимость собственного капитала', currency(equityValue), 'Предварительная оценка');

  const waccValues = [wacc - 0.02, wacc - 0.01, wacc, wacc + 0.01, wacc + 0.02];
  const growthValues = [terminalGrowth - 0.01, terminalGrowth, terminalGrowth + 0.01];
  const table = document.createElement('table');
  table.className = 'sensitivity-grid';
  const head = document.createElement('thead');
  const headRow = document.createElement('tr');
  headRow.append(Object.assign(document.createElement('th'), { textContent: 'WACC / рост' }));
  growthValues.forEach((growth) => {
    headRow.append(Object.assign(document.createElement('th'), { textContent: `${(growth * 100).toFixed(1)}%` }));
  });
  head.append(headRow);
  const body = document.createElement('tbody');
  waccValues.forEach((waccValue) => {
    if (waccValue <= terminalGrowth) return;
    const row = document.createElement('tr');
    row.append(Object.assign(document.createElement('th'), { textContent: `${(waccValue * 100).toFixed(1)}%` }));
    growthValues.forEach((growthValue) => {
      const cell = document.createElement('td');
      if (growthValue >= waccValue || waccValue <= -1) {
        cell.textContent = '—';
      } else {
        const value = cashFlows.reduce((sum, flow, index) => sum + flow / ((1 + waccValue) ** (index + 1)), 0)
          + (cashFlows[2] * (1 + growthValue) / (waccValue - growthValue)) / ((1 + waccValue) ** 3);
        cell.textContent = currency(value - netDebt);
      }
      row.append(cell);
    });
    body.append(row);
  });
  table.append(head, body);
  document.querySelector('#sensitivity-table').replaceChildren(table);

  const terminalValue = validDcf ? cashFlows[2] * (1 + terminalGrowth) / (wacc - terminalGrowth) : Number.NaN;
  const terminalValuePresentValue = validDcf ? terminalValue / ((1 + wacc) ** 3) : Number.NaN;
  const terminalShare = validDcf && enterpriseValue > 0 ? terminalValuePresentValue / enterpriseValue * 100 : Number.NaN;
  const assessment = validDcf
    ? `При WACC ${(wacc * 100).toFixed(1)}% и долгосрочном росте ${(terminalGrowth * 100).toFixed(1)}% предварительная стоимость собственного капитала составляет ${currency(equityValue)} после вычета чистого долга ${currency(netDebt)}. Терминальная стоимость формирует ${Number.isFinite(terminalShare) ? `${terminalShare.toFixed(1)}%` : 'неопределённую долю'} стоимости предприятия. Прогноз использует рост выручки ${(revenueGrowth * 100).toFixed(1)}% и упрощённый FCFF из EBITDA после налога за вычетом CAPEX и изменения чистого оборотного капитала (${(nwcRate * 100).toFixed(1)}% выручки). Проверьте согласованность ставки, валюты, инфляции, долга и горизонта; это предварительная оценка, не рекомендация.`
    : 'Расчёт DCF невозможен: WACC должна быть выше долгосрочного темпа роста и обе ставки должны быть выше −100%. Исправьте допущения.';
  document.querySelector('#valuation-assessment').textContent = assessment;
  moduleResults.valuation = {
    assumptions: {
      'WACC, %': wacc * 100,
      'Долгосрочный темп роста, %': terminalGrowth * 100,
      'Рост выручки, %': revenueGrowth * 100,
      'Маржа EBITDA, %': margin * 100,
      'Налоговая ставка, %': tax * 100,
      'CAPEX, % выручки': capexRate * 100,
      'Чистый оборотный капитал, % выручки': nwcRate * 100,
      'Чистый долг': netDebt,
    },
    metrics: {
      'Стоимость предприятия': enterpriseValue,
      'Стоимость собственного капитала': equityValue,
      'Доля приведённой terminal value, %': terminalShare,
    },
    assessment,
    forecasts,
    tables: [{
      title: 'DCF-прогноз денежных потоков',
      columns: ['Год', 'Выручка', 'FCFF'],
      rows: forecasts.map((item) => ({ Год: item.year, Выручка: item.revenue, FCFF: item.fcff })),
    }],
  };
}

function runInvestment() {
  const projectName = document.querySelector('#investment-name').value.trim() || 'Новый проект';
  const projectDescription = document.querySelector('#investment-description').value.trim();
  const initial = Number(document.querySelector('#investment-initial').value);
  const discountRate = Number(document.querySelector('#investment-rate').value) / 100;
  const flows = document.querySelector('#investment-flows').value
    .split(/\n|,/).map((value) => Number(value.trim())).filter((value) => Number.isFinite(value));
  const allFlows = [-Math.abs(initial), ...flows];
  const npv = calculateNPV(discountRate, allFlows);
  const irr = calculateIRR(allFlows);
  const validRate = Number.isFinite(discountRate) && discountRate > -1;
  let cumulative = -Math.abs(initial);
  let payback = null;
  for (let index = 0; index < flows.length; index += 1) {
    cumulative += flows[index];
    if (payback === null && cumulative >= 0) payback = index + 1;
  }

  const cards = document.querySelector('#investment-cards');
  cards.replaceChildren();
  makeForecastCard(cards, 'NPV', currency(npv), 'Приведённая стоимость');
  makeForecastCard(cards, 'IRR', Number.isFinite(irr) ? `${(irr * 100).toFixed(2)}%` : 'Не определена', 'Внутренняя доходность');
  makeForecastCard(cards, 'Срок окупаемости', payback ? `${payback} лет` : 'Не достигнут', 'Без дисконтирования');
  renderModuleChart('investment-chart', ['Денежный поток'], [allFlows], ['#3987a0']);

  const assessment = !validRate
    ? 'Ставка дисконтирования должна быть выше −100%. Исправьте допущение, чтобы рассчитать NPV.'
    : !Number.isFinite(irr)
    ? `Внутреннюю доходность нельзя надёжно определить: денежные потоки должны включать как минимум один отрицательный и один положительный поток. NPV при ставке ${(discountRate * 100).toFixed(1)}% составляет ${currency(npv)}. Проверьте знак и периодичность введённых потоков.`
    : npv > 0 && irr > discountRate
      ? `При ставке дисконтирования ${(discountRate * 100).toFixed(1)}% проект создаёт положительную приведённую стоимость ${currency(npv)}. IRR ${(irr * 100).toFixed(2)}% выше ставки на ${((irr - discountRate) * 100).toFixed(2)} п.п.; простая окупаемость — ${payback ? `${payback} лет` : 'не достигается в заданном горизонте'}. Проверьте полноту потоков, налоги, остаточную стоимость и риск проекта.`
      : `При ставке дисконтирования ${(discountRate * 100).toFixed(1)}% проект не проходит базовый финансовый порог: NPV ${currency(npv)}, IRR ${(irr * 100).toFixed(2)}%. Простая окупаемость: ${payback ? `${payback} лет` : 'не достигается в заданном горизонте'}. Проверьте денежные потоки, горизонт и ставку; результат не учитывает дополнительные риски и финансирование.`;
  const projectContext = `Проект: ${projectName}.${projectDescription ? ` Описание: ${projectDescription}` : ''}`;
  document.querySelector('#investment-assessment').textContent = `${projectContext}\n${assessment}`;
  moduleResults.investment = {
    assumptions: {
      'Название инвестпроекта': projectName,
      'Описание инвестпроекта': projectDescription || 'Не указано',
      'Первоначальная инвестиция': Math.abs(initial),
      'Ставка дисконтирования, %': discountRate * 100,
      'Денежные потоки по годам': flows,
    },
    metrics: {
      NPV: npv,
      'IRR, %': Number.isFinite(irr) ? irr * 100 : 'Не определена',
      'Простой срок окупаемости, лет': payback || 'Не достигается',
    },
    assessment: `${projectContext}\n${assessment}`,
    forecasts: allFlows,
    tables: [{
      title: 'Денежные потоки проекта',
      columns: ['Период', 'Денежный поток'],
      rows: allFlows.map((flow, index) => ({ Период: index === 0 ? 'Инвестиция' : `Год ${index}`, 'Денежный поток': flow })),
    }],
  };
}

function importBudgetPlanFromModel() {
  runFinancialModel();
  const forecast = moduleResults.model.forecasts?.[0];
  if (!forecast) {
    document.querySelector('#budget-source-label').textContent = 'Финмодель не рассчитала плановый год.';
    return;
  }
  document.querySelector('#budget-plan-revenue').value = Math.round(forecast.revenue);
  document.querySelector('#budget-plan-ebitda').value = Math.round(forecast.ebitda);
  document.querySelector('#budget-plan-net-income').value = Math.round(forecast.net_income);
  document.querySelector('#budget-plan-fcff').value = Math.round(forecast.fcff);
  currentBudgetPlanFileName = '';
  document.querySelector('#budget-source-label').textContent = 'План подставлен из первого прогнозного года финансовой модели.';
}

function calculatePlanFactRows() {
  const factModel = currentReport?.model || {};
  const factEntries = Object.entries(factModel);
  const factEntry = factEntries.at(-1);
  const fact = factEntry ? factEntry[1] : null;
  const factPeriod = factEntry ? factEntry[0] : null;
  const plan = {
    revenue: Number(document.querySelector('#budget-plan-revenue').value),
    ebitda: Number(document.querySelector('#budget-plan-ebitda').value),
    net_income: Number(document.querySelector('#budget-plan-net-income').value),
    fcff: Number(document.querySelector('#budget-plan-fcff').value),
  };
  const metrics = [
    ['Выручка', 'revenue', 'rev'],
    ['EBITDA', 'ebitda', 'ebitda'],
    ['Чистая прибыль', 'net_income', 'net_inc'],
    ['FCFF', 'fcff', 'fcff'],
  ];
  return { fact, factPeriod, plan, metrics: metrics.map(([label, planKey, factKey]) => {
    const factValue = fact ? Number(fact[factKey]) : null;
    const planValue = Number.isFinite(plan[planKey]) ? plan[planKey] : null;
    const absolute = factValue !== null && planValue !== null ? factValue - planValue : null;
    const percent = absolute !== null && planValue
      ? absolute / Math.abs(planValue)
      : null;
    return { label, fact: factValue, plan: planValue, absolute, percent };
  }) };
}

function runBudget() {
  const data = calculatePlanFactRows();
  document.querySelector('#budget-fact-source').textContent = data.factPeriod
    ? `Отчётность: ${data.factPeriod}`
    : 'Отчёт не загружен';
  document.querySelector('#budget-plan-source').textContent = currentBudgetPlanFileName
    ? `Файл: ${currentBudgetPlanFileName}`
    : moduleResults.model.forecasts?.length
    ? 'Финмодель: 1-й прогнозный год'
    : 'План введён вручную';

  const table = document.createElement('table');
  const thead = document.createElement('thead');
  const headRow = document.createElement('tr');
  ['Показатель', 'План', 'Факт', 'Отклонение', 'Отклонение, %', 'Статус'].forEach((label) => {
    const th = document.createElement('th');
    th.textContent = label;
    headRow.append(th);
  });
  thead.append(headRow);
  const tbody = document.createElement('tbody');
  data.metrics.forEach((item) => {
    const row = document.createElement('tr');
    const status = item.absolute === null
      ? 'Недостаточно данных'
      : item.absolute >= 0 ? 'План выполнен' : 'Отклонение ниже плана';
    const values = [
      item.label,
      item.plan === null ? '—' : currency(item.plan),
      item.fact === null ? '—' : currency(item.fact),
      item.absolute === null ? '—' : currency(item.absolute),
      item.percent === null ? '—' : `${ratioFormat.format(item.percent * 100)}%`,
      status,
    ];
    values.forEach((value, index) => {
      const td = document.createElement('td');
      td.textContent = value;
      if (index === 5) td.className = item.absolute !== null && item.absolute >= 0
        ? 'budget-status-good'
        : 'budget-status-bad';
      row.append(td);
    });
    tbody.append(row);
  });
  table.append(thead, tbody);
  document.querySelector('#budget-table').replaceChildren(table);

  const available = data.metrics.filter((item) => item.absolute !== null);
  const underPlan = available.filter((item) => item.absolute < 0);
  const assessment = !currentReport
    ? 'Фактические показатели недоступны: загрузите отчётность.'
    : underPlan.length
      ? `Ниже плана оказались: ${underPlan.map((item) => `${item.label} (${currency(item.absolute)}; ${ratioFormat.format(item.percent * 100)}%)`).join('; ')}.`
      : 'Все доступные показатели соответствуют плану или превышают его.';
  document.querySelector('#budget-assessment').textContent = assessment;

  moduleResults.budget = {
    assumptions: {
      'Выручка, план': data.plan.revenue,
      'EBITDA, план': data.plan.ebitda,
      'Чистая прибыль, план': data.plan.net_income,
      'FCFF, план': data.plan.fcff,
    },
    metrics: Object.fromEntries(data.metrics.map((item) => [item.label, {
      план: item.plan,
      факт: item.fact,
      отклонение: item.absolute,
      отклонение_процент: item.percent,
    }])),
    assessment,
    tables: [{
      title: 'План-факт',
      columns: ['Показатель', 'План', 'Факт', 'Отклонение', 'Отклонение, %', 'Статус'],
      rows: data.metrics.map((item) => {
        const status = item.absolute === null
          ? 'Недостаточно данных'
          : item.absolute >= 0 ? 'План выполнен' : 'Отклонение ниже плана';
        return {
          Показатель: item.label,
          План: item.plan,
          Факт: item.fact,
          Отклонение: item.absolute,
          'Отклонение, %': item.percent === null ? null : item.percent * 100,
          Статус: status,
        };
      }),
    }],
  };
}

function runTreasury() {
  const openingCash = Number(document.querySelector('#treasury-opening-cash').value) || 0;
  const minimumCash = Number(document.querySelector('#treasury-min-cash').value) || 0;
  const startDateInput = document.querySelector('#treasury-start-date').value;
  const startDate = startDateInput
    ? new Date(`${startDateInput}T00:00:00`)
    : new Date();
  if (Number.isNaN(startDate.getTime())) return;

  const dailyRows = [];
  let balance = openingCash;
  let minimumBalance = openingCash;
  let minimumDate = startDate;
  let gapCount = 0;

  for (let day = 0; day < 30; day += 1) {
    const date = new Date(startDate);
    date.setDate(startDate.getDate() + day);
    const dateKey = `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`;
    const movements = treasuryEntries.filter((entry) => entry.date === dateKey);
    const inflows = movements
      .filter((entry) => entry.type === 'inflow')
      .reduce((sum, entry) => sum + entry.amount, 0);
    const outflows = movements
      .filter((entry) => entry.type === 'outflow')
      .reduce((sum, entry) => sum + entry.amount, 0);
    const net = inflows - outflows;
    balance += net;
    if (balance < minimumBalance) {
      minimumBalance = balance;
      minimumDate = date;
    }
    if (balance < minimumCash) gapCount += 1;
    dailyRows.push({
      date: dateKey,
      label: date.toLocaleDateString('ru-RU'),
      inflows,
      outflows,
      net,
      balance,
    });
  }

  const cards = document.querySelector('#treasury-cards');
  cards.replaceChildren();
  makeForecastCard(cards, 'Начальный остаток', currency(openingCash), 'На начало горизонта');
  makeForecastCard(cards, 'Минимальный остаток', currency(minimumBalance), minimumDate.toLocaleDateString('ru-RU'));
  makeForecastCard(cards, 'Остаток в конце периода', currency(balance), gapCount ? `Разрыв: ${gapCount} дн.` : 'Без кассового разрыва');
  if (window.Plotly) {
    window.Plotly.react('treasury-chart', [{
      name: 'Прогнозный остаток',
      x: dailyRows.map((row) => row.date),
      y: dailyRows.map((row) => row.balance),
      type: 'scatter',
      mode: 'lines+markers',
      line: { color: '#3987a0', width: 2 },
      marker: { size: 5, color: '#3987a0' },
      hovertemplate: '%{x}<br>Остаток: %{y:,.0f}<extra></extra>',
    }], {
      margin: { t: 12, r: 12, b: 42, l: 56 },
      paper_bgcolor: 'rgba(0,0,0,0)',
      plot_bgcolor: 'rgba(0,0,0,0)',
      font: { family: 'DM Sans, sans-serif', color: '#66756e', size: 11 },
      xaxis: { type: 'date', fixedrange: true, showgrid: false },
      yaxis: { fixedrange: true, gridcolor: '#edf0ec', zerolinecolor: '#dce2dc', tickformat: ',.0f' },
      hoverlabel: { bgcolor: '#173d35', font: { color: '#fff' } },
    }, { responsive: true, displayModeBar: false });
  }

  const table = document.createElement('table');
  const thead = document.createElement('thead');
  const headRow = document.createElement('tr');
  ['Дата', 'Поступления', 'Выплаты', 'Чистый поток', 'Прогноз остатка'].forEach((label) => {
    const th = document.createElement('th');
    th.textContent = label;
    headRow.append(th);
  });
  thead.append(headRow);
  const tbody = document.createElement('tbody');
  dailyRows.forEach((row) => {
    const tr = document.createElement('tr');
    [row.label, currency(row.inflows), currency(row.outflows), currency(row.net), currency(row.balance)].forEach((value, index) => {
      const td = document.createElement('td');
      td.textContent = value;
      if (index === 4) td.className = row.balance < minimumCash ? 'treasury-gap' : 'treasury-safe';
      tr.append(td);
    });
    tbody.append(tr);
  });
  table.append(thead, tbody);
  const registryHeading = document.createElement('h3');
  registryHeading.textContent = 'Реестр зарегистрированных движений';
  registryHeading.className = 'treasury-registry-heading';
  const registryTable = document.createElement('table');
  const registryThead = document.createElement('thead');
  const registryHeadRow = document.createElement('tr');
  ['Дата', 'Назначение', 'Сумма', 'Тип', 'Статус', 'Действие'].forEach((label) => {
    const th = document.createElement('th');
    th.textContent = label;
    registryHeadRow.append(th);
  });
  registryThead.append(registryHeadRow);
  const registryTbody = document.createElement('tbody');
  treasuryEntries.forEach((entry, entryIndex) => {
    const tr = document.createElement('tr');
    [entry.date, entry.name, currency(entry.amount), entry.type === 'inflow' ? 'Поступление' : 'Выплата', entry.status === 'paid' ? 'Выполненная' : entry.status === 'confirmed' ? 'Подтверждённая' : 'Плановая'].forEach((value) => {
      const td = document.createElement('td');
      td.textContent = value;
      tr.append(td);
    });
    const actionCell = document.createElement('td');
    const removeButton = document.createElement('button');
    removeButton.type = 'button';
    removeButton.className = 'treasury-remove-button';
    removeButton.textContent = 'Удалить';
    removeButton.addEventListener('click', () => {
      treasuryEntries.splice(entryIndex, 1);
      persistTreasury();
      runTreasury();
    });
    actionCell.append(removeButton);
    tr.append(actionCell);
    registryTbody.append(tr);
  });
  registryTable.append(registryThead, registryTbody);
  document.querySelector('#treasury-table').replaceChildren(table, registryHeading, registryTable);

  const firstGap = dailyRows.find((row) => row.balance < minimumCash);
  const assessment = gapCount
    ? `Кассовый разрыв возможен с ${firstGap.label}: остаток опускается ниже контрольного уровня ${currency(minimumCash)}. Минимальный остаток ${currency(minimumBalance)} ожидается ${minimumDate.toLocaleDateString('ru-RU')}. Проверьте приоритеты, отсрочку подтверждённых выплат и ускорение поступлений.`
    : `В 30-дневном горизонте остаток не опускается ниже контрольного уровня ${currency(minimumCash)}. Минимальный остаток ${currency(minimumBalance)} ожидается ${minimumDate.toLocaleDateString('ru-RU')}.`;
  document.querySelector('#treasury-assessment').textContent = assessment;

  const entriesRows = treasuryEntries.map((entry) => ({
    Дата: entry.date,
    Назначение: entry.name,
    Сумма: entry.amount,
    Тип: entry.type === 'inflow' ? 'Поступление' : 'Выплата',
    Статус: entry.status === 'paid' ? 'Выполненная' : entry.status === 'confirmed' ? 'Подтверждённая' : 'Плановая',
  }));
  moduleResults.treasury = {
    assumptions: {
      'Начальный остаток': openingCash,
      'Контрольный остаток': minimumCash,
      'Начало прогноза': startDateInput,
      'Горизонт, дней': 30,
    },
    metrics: {
      'Начальный остаток': openingCash,
      'Минимальный остаток': minimumBalance,
      'Остаток в конце периода': balance,
      'Дней с кассовым разрывом': gapCount,
    },
    assessment,
    entries: entriesRows,
    forecasts: dailyRows,
    tables: [
      {
        title: 'Прогноз остатка на 30 дней',
        columns: ['Дата', 'Поступления', 'Выплаты', 'Чистый поток', 'Прогнозный остаток'],
        rows: dailyRows.map((row) => ({
          Дата: row.label,
          Поступления: row.inflows,
          Выплаты: row.outflows,
          'Чистый поток': row.net,
          'Прогнозный остаток': row.balance,
        })),
      },
      {
        title: 'Реестр движений',
        columns: ['Дата', 'Назначение', 'Сумма', 'Тип', 'Статус'],
        rows: entriesRows,
      },
    ],
  };
  persistTreasury();
}

function persistTreasury() {
  try {
    localStorage.setItem('finplatform_treasury_entries', JSON.stringify(treasuryEntries));
    localStorage.setItem('finplatform_treasury_opening_cash', document.querySelector('#treasury-opening-cash').value);
    localStorage.setItem('finplatform_treasury_minimum_cash', document.querySelector('#treasury-min-cash').value);
    localStorage.setItem('finplatform_treasury_start_date', document.querySelector('#treasury-start-date').value);
  } catch (_) {
    // Local storage can be unavailable in restricted browser modes.
  }
}

function loadTreasury() {
  try {
    const savedEntries = JSON.parse(localStorage.getItem('finplatform_treasury_entries') || '[]');
    if (Array.isArray(savedEntries)) treasuryEntries = savedEntries;
    document.querySelector('#treasury-opening-cash').value = localStorage.getItem('finplatform_treasury_opening_cash') || '0';
    document.querySelector('#treasury-min-cash').value = localStorage.getItem('finplatform_treasury_minimum_cash') || '0';
    document.querySelector('#treasury-start-date').value = localStorage.getItem('finplatform_treasury_start_date') || '';
  } catch (_) {
    treasuryEntries = [];
  }
}

document.querySelector('#model-run').addEventListener('click', runFinancialModel);
document.querySelector('#model-base-source').addEventListener('change', runFinancialModel);
document.querySelector('#model-scenario').addEventListener('change', runFinancialModel);
document.querySelector('#valuation-run').addEventListener('click', runValuation);
document.querySelector('#investment-run').addEventListener('click', runInvestment);
document.querySelector('#budget-run').addEventListener('click', runBudget);
document.querySelector('#treasury-import-cash').addEventListener('click', () => {
  const cash = sourceBaseValue('cash_end', null);
  if (cash === null) {
    document.querySelector('#treasury-opening-cash').value = 0;
    showNotice('В отчётности не найден остаток денежных средств.', true);
  } else {
    document.querySelector('#treasury-opening-cash').value = Math.round(cash);
  }
  runTreasury();
});

document.querySelector('#treasury-add-entry').addEventListener('click', () => {
  const date = document.querySelector('#treasury-entry-date').value;
  const name = document.querySelector('#treasury-entry-name').value.trim();
  const amount = Number(document.querySelector('#treasury-entry-amount').value);
  if (!date || !name || !Number.isFinite(amount) || amount <= 0) {
    showNotice('Укажите дату, назначение и положительную сумму движения.', true);
    return;
  }
  treasuryEntries.push({
    date,
    name,
    amount,
    type: document.querySelector('#treasury-entry-type').value,
    status: document.querySelector('#treasury-entry-status').value,
  });
  persistTreasury();
  document.querySelector('#treasury-entry-name').value = '';
  document.querySelector('#treasury-entry-amount').value = 0;
  runTreasury();
});

document.querySelector('#treasury-run').addEventListener('click', runTreasury);
function initializeTreasuryDates() {
  if (!document.querySelector('#treasury-start-date').value) {
    const today = new Date();
    const dateKey = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, '0')}-${String(today.getDate()).padStart(2, '0')}`;
    document.querySelector('#treasury-start-date').value = dateKey;
  }
  if (!document.querySelector('#treasury-entry-date').value) {
    document.querySelector('#treasury-entry-date').value = document.querySelector('#treasury-start-date').value;
  }
}
loadTreasury();
initializeTreasuryDates();
runTreasury();
document.querySelector('#budget-import-model').addEventListener('click', () => {
  importBudgetPlanFromModel();
  runBudget();
});

setActiveModule('reporting');
loadFromDatabase();
