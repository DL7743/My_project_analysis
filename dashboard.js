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
const currency = (value) => value === null || value === undefined || value === ''
  ? '—'
  : numberFormat.format(Number(value) || 0);
let currentReport = null;
let currentFile = null;
let activeView = 'pnl';
let dynamicViews = {};
let activeFrequency = null;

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
  const body = await response.json();
  if (!response.ok) throw new Error(body.detail || 'Запрос не выполнен.');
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
}

function currentMetrics() {
  return currentReport?.model?.[document.querySelector('#period-select').value] || {};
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

function tableData(config) {
  if (config.table === 'summary') {
    return {
      columns: ['Показатель', ...activePeriods().map((period) => period.label)],
      rows: currentReport.summary || [],
    };
  }
  return currentReport.tables[config.table] || { columns: [], rows: [] };
}

function renderTable(config) {
  const data = tableData(config);
  const table = document.querySelector('#report-table');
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
      cell.textContent = typeof value === 'number' ? numberFormat.format(value) : (value ?? '');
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
      cell.textContent = typeof value === 'number' ? numberFormat.format(value) : (value ?? '');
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

async function downloadPdf() {
  if (!currentReport) return;
  const button = document.querySelector('#print-trigger');
  const originalLabel = button.textContent;
  const sourceName = currentFile?.name.replace(/\.[^.]+$/, '') || 'financial-report';
  const filename = `${sourceName}-report.pdf`.replace(/[^\p{L}\p{N}_.-]+/gu, '-');
  button.disabled = true;
  button.textContent = 'Готовлю PDF…';

  try {
    const aiAnswer = document.querySelector('#ai-answer');
    const response = await fetch('/api/pdf/', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        report: currentReport,
        ai_answer: aiAnswer.hidden ? '' : aiAnswer.textContent,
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
    showNotice('Не удалось создать PDF. Попробуйте ещё раз или воспользуйтесь печатью браузера.', true);
  } finally {
    button.disabled = false;
    button.textContent = originalLabel;
  }
}

function chartValues(key) {
  return activePeriods().map((period) => {
    const metrics = currentReport.model?.[period.key] || {};
    if (key === 'liabilities') return (metrics.lt_liab || 0) + (metrics.st_liab || 0);
    return metrics[key] || 0;
  });
}

function renderChart(config) {
  document.querySelector('#chart-title').textContent = config.chartTitle;
  const chartSection = document.querySelector('#chart-section');
  chartSection.hidden = !config.traces.length || !Object.keys(currentReport.model || {}).length;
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
  const config = activeView === 'summary' && !currentReport.summary?.length
    ? { ...baseConfig, metrics: [], traces: [], chartTitle: '' }
    : baseConfig;
  document.querySelector('#view-kicker').textContent = config.kicker;
  document.querySelector('#view-title').textContent = config.title;
  document.querySelector('#ai-section').hidden = activeView !== 'summary';
  renderMetrics(config);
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

async function analyzeFile(file) {
  if (!file) return;
  currentFile = file;
  showNotice('Читаю книгу и пересчитываю финансовую модель…');
  const form = new FormData();
  form.append('file', file);
  try {
    const report = await responseJson(await fetch('/api/analyze/', { method: 'POST', body: form }));
    displayReport(report, file.name);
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
      showNotice(`Отчёт обработан. Проверено связей: ${validation.checked} из ${validation.relationships} (${validation.period_checks} сверок по периодам). Несоответствий не найдено. Данные не сохраняются в браузере после закрытия страницы.`);
    }
    setConnection(true, 'Файл обработан');
  } catch (error) {
    showNotice(error.message, true);
  }
}

async function askAi(question = '') {
  if (!currentReport) return;
  const button = question ? document.querySelector('#ask-button') : document.querySelector('#audit-button');
  const answer = document.querySelector('#ai-answer');
  button.disabled = true;
  answer.hidden = false;
  answer.textContent = 'Анализирую данные…';
  try {
    const result = await responseJson(await fetch('/api/ai/', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ report: currentReport, question }),
    }));
    answer.textContent = result.answer;
  } catch (error) {
    answer.textContent = error.message;
  } finally {
    button.disabled = false;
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

document.querySelector('#upload-trigger').addEventListener('click', () => elements.fileInput.click());
document.querySelector('#empty-upload').addEventListener('click', () => elements.fileInput.click());
elements.fileInput.addEventListener('change', (event) => analyzeFile(event.target.files[0]));
document.querySelector('#period-select').addEventListener('change', renderView);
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
document.querySelector('#audit-button').addEventListener('click', () => askAi());
document.querySelector('#ask-button').addEventListener('click', () => {
  const input = document.querySelector('#question-input');
  if (input.value.trim()) askAi(input.value.trim());
});
document.querySelector('#question-input').addEventListener('keydown', (event) => {
  if (event.key === 'Enter') document.querySelector('#ask-button').click();
});
document.querySelector('#save-button').addEventListener('click', saveToDatabase);
document.querySelector('#print-trigger').addEventListener('click', downloadPdf);

loadFromDatabase();