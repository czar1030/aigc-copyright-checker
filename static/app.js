const state = { file: null, lastResult: null };
const $ = (selector) => document.querySelector(selector);
const imageInput = $('#imageInput');
const dropzone = $('#dropzone');

function applyTheme(theme) {
  document.documentElement.dataset.theme = theme;
  const toggle = $('#themeToggle');
  if (!toggle) return;
  const dark = theme === 'dark';
  toggle.textContent = dark ? '浅色' : '深色';
  toggle.setAttribute('aria-label', dark ? '切换浅色模式' : '切换深色模式');
  toggle.setAttribute('aria-pressed', String(dark));
}

const savedTheme = window.localStorage.getItem('aigc-theme');
const systemTheme = window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
applyTheme(savedTheme === 'dark' || savedTheme === 'light' ? savedTheme : systemTheme);
$('#themeToggle')?.addEventListener('click', () => {
  const nextTheme = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
  window.localStorage.setItem('aigc-theme', nextTheme);
  applyTheme(nextTheme);
});

function setFile(file) {
  if (!file) return;
  if (!/^image\/(png|jpeg)$/.test(file.type) && !/\.(png|jpe?g)$/i.test(file.name)) {
    window.alert('请选择 PNG、JPG 或 JPEG 图片');
    return;
  }
  state.file = file;
  state.lastResult = null;
  $('#fileName').textContent = `${file.name} · ${(file.size / 1024).toFixed(1)} KB`;
  $('#inspectButton').disabled = false;
  $('#writeButton').disabled = false;
  $('#readButton').disabled = false;
  $('#resultState').textContent = '已载入';
  $('#resultState').className = 'result-state';
  $('#resultEmpty').classList.remove('hidden');
  $('#resultBody').classList.add('hidden');
  $('#readResult').innerHTML = '<span>读取结果会显示在这里</span>';
  $('#previewStage').innerHTML = `<img src="${URL.createObjectURL(file)}" alt="待检查作品预览">`;
}

imageInput.addEventListener('change', (event) => setFile(event.target.files[0]));
['dragenter', 'dragover'].forEach((name) => dropzone.addEventListener(name, (event) => {
  event.preventDefault(); dropzone.classList.add('drag');
}));
['dragleave', 'drop'].forEach((name) => dropzone.addEventListener(name, (event) => {
  event.preventDefault(); dropzone.classList.remove('drag');
}));
dropzone.addEventListener('drop', (event) => setFile(event.dataTransfer.files[0]));

document.querySelectorAll('.sample-button').forEach((button) => button.addEventListener('click', async () => {
  const response = await fetch(`/samples/${encodeURIComponent(button.dataset.sample)}`);
  const blob = await response.blob();
  setFile(new File([blob], button.dataset.sample, { type: blob.type || 'image/png' }));
}));

function showMessage(message, tone = 'muted') {
  const node = $('#formMessage');
  node.textContent = message;
  node.className = `form-message ${tone}`;
}

function renderMetadata(metadata) {
  const entries = Object.entries(metadata || {});
  if (!entries.length) return '<span class="metadata-empty">未读取到可展示的文件元数据</span>';
  return entries.slice(0, 8).map(([key, value]) => `<div><span>${escapeHtml(key)}</span><b>${escapeHtml(String(value).slice(0, 160))}</b></div>`).join('');
}

function escapeHtml(value) {
  return value.replace(/[&<>"']/g, (char) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[char]));
}

function renderResult(result) {
  state.lastResult = result;
  $('#resultEmpty').classList.add('hidden');
  $('#resultBody').classList.remove('hidden');
  $('#resultState').textContent = result.status;
  $('#resultState').className = `result-state ${result.level}`;
  $('#statusText').textContent = result.status;
  $('#statusText').className = `status-value ${result.level}`;
  $('#statusConfidence').textContent = `置信度 ${Math.round(result.confidence * 100)}% · OCR ${result.ocr_text ? '已返回文字' : '未返回文字'}`;
  const hasMetadata = result.metadata_hits.length || Object.keys(result.metadata).some((key) => /AIGC|PROVENANCE|COMMENT|EXIF:9286|EXIF:37510|USERCOMMENT/i.test(key));
  $('#metadataText').textContent = hasMetadata ? '已发现隐式标识' : '未发现隐式标识';
  $('#metadataText').className = `status-value ${hasMetadata ? 'confirmed' : 'missing'}`;
  $('#metadataDetail').textContent = hasMetadata ? '可展开查看元数据字段' : '可使用下方表单写入';
  $('#imageInfo').textContent = `${result.format} · ${result.resolution}`;
  $('#checkedAt').textContent = result.checked_at;
  $('#explanation').textContent = result.explanation;
  $('#markerTags').innerHTML = result.marker_hits.length
    ? result.marker_hits.map((item) => `<span class="marker-tag">${escapeHtml(item)}</span>`).join('')
    : '<span class="muted-tag">未命中常见标识词</span>';
  $('#metadataList').innerHTML = renderMetadata(result.metadata);
  $('#reviewTip').textContent = result.level === 'confirmed'
    ? '已命中常见标识词，建议保留原文件、登记来源，并确认发布平台未裁掉标识。'
    : result.level === 'review'
      ? '请放大原图四角和发布页面，确认是否存在小字号或低对比度标识。'
      : '未发现常见标识词不代表作品一定不是 AI 生成，请结合生成记录、素材授权和发布平台要求复核。';
}

$('#inspectButton').addEventListener('click', async () => {
  if (!state.file) return;
  const button = $('#inspectButton');
  button.disabled = true;
  button.innerHTML = '检查中…';
  $('#resultState').textContent = '检查中';
  const body = new FormData();
  body.append('image', state.file);
  try {
    const response = await fetch('/api/inspect', { method: 'POST', body });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || '检查失败');
    renderResult(result);
  } catch (error) {
    window.alert(error.message);
    $('#resultState').textContent = '检查失败';
  } finally {
    button.disabled = false;
    button.innerHTML = '开始检查 <span class="button-icon arrow-icon" aria-hidden="true"></span>';
  }
});

async function metadataRequest(endpoint) {
  if (!state.file) return;
  const body = new FormData();
  body.append('image', state.file);
  if (endpoint === '/api/metadata/write') body.append('payload', $('#metadataPayload').value);
  const response = await fetch(endpoint, { method: 'POST', body });
  if (endpoint.endsWith('/write')) {
    if (!response.ok) {
      const error = await response.json();
      throw new Error(error.error || '写入失败');
    }
    const blob = await response.blob();
    const disposition = response.headers.get('Content-Disposition') || '';
    const match = disposition.match(/filename\*=UTF-8''([^;]+)/i);
    const filename = match ? decodeURIComponent(match[1]) : `aigc-marked-${state.file.name}`;
    const link = document.createElement('a');
    link.href = URL.createObjectURL(blob); link.download = filename; link.click();
    $('#readResult').innerHTML = '<span class="success-text">已生成带隐式标识的新副本，请用“读取当前元数据”核验。</span>';
    return;
  }
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || '读取失败');
  $('#readResult').innerHTML = `<strong>${escapeHtml(result.filename)}</strong>${renderMetadata(result.candidates || result.metadata)}`;
}

$('#writeButton').addEventListener('click', async () => {
  try { await metadataRequest('/api/metadata/write'); } catch (error) { window.alert(error.message); }
});
$('#readButton').addEventListener('click', async () => {
  try { await metadataRequest('/api/metadata/read'); } catch (error) { window.alert(error.message); }
});

function loadRecords() {
  fetch('/api/records').then((response) => response.json()).then((records) => {
    $('#recordCount').textContent = `${records.length} 件`;
    $('#recordRows').innerHTML = records.length ? records.map((item) => `<tr><td><strong>${escapeHtml(item.title)}</strong><small>${escapeHtml(item.id)}</small></td><td>${escapeHtml(item.creator)}</td><td><span>${escapeHtml(item.source)}</span><small>${escapeHtml(item.license)}</small></td><td><span class="record-status">${escapeHtml(item.status)}</span></td><td>${escapeHtml(item.created_at)}</td></tr>`).join('') : '<tr><td colspan="5" class="table-empty">还没有登记记录</td></tr>';
  });
}

$('#recordForm').addEventListener('submit', async (event) => {
  event.preventDefault();
  const data = Object.fromEntries(new FormData(event.target).entries());
  data.marker_check = state.lastResult ? state.lastResult.status : '';
  try {
    const response = await fetch('/api/records', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || '保存失败');
    event.target.reset();
    showMessage(`已保存 ${result.id}`, 'success');
    loadRecords();
  } catch (error) { showMessage(error.message, 'error'); }
});

$('#exportButton').addEventListener('click', () => { window.location.href = '/api/records/export'; });

document.querySelectorAll('.nav-item').forEach((button) => button.addEventListener('click', () => {
  document.querySelectorAll('.nav-item').forEach((item) => item.classList.toggle('active', item === button));
  document.querySelectorAll('.tab-panel').forEach((panel) => panel.classList.toggle('hidden', panel.id !== `tab-${button.dataset.tab}`));
  if (button.dataset.tab === 'register') loadRecords();
}));

loadRecords();

// URL demo states make the five-minute walkthrough and screenshot capture repeatable.
const demoState = new URLSearchParams(window.location.search).get('demo');
if (demoState) {
  window.setTimeout(async () => {
    const waitFor = (predicate, timeout = 3000) => new Promise((resolve) => {
      const started = Date.now();
      const check = () => {
        if (predicate() || Date.now() - started >= timeout) return resolve();
        window.setTimeout(check, 50);
      };
      check();
    });
    const clickSampleAndMaybeInspect = async (sampleName, inspect = false, read = false) => {
      const sample = document.querySelector(`[data-sample="${sampleName}"]`);
      if (!sample) return;
      sample.click();
      await waitFor(() => state.file && state.file.name === sampleName);
      if (inspect) {
        $('#inspectButton').click();
        await waitFor(() => state.lastResult, 20000);
      }
      if (read) {
        $('#readButton').click();
        await waitFor(() => $('#readResult').querySelector('strong, .success-text'));
      }
    };
    if (demoState === 'marked') {
      await clickSampleAndMaybeInspect('sample-marked.png', true, false);
      document.querySelector('.sample-strip')?.classList.add('hidden');
      document.querySelector('.inspect-grid')?.classList.add('hidden');
      document.querySelector('.write-section')?.classList.add('hidden');
      window.scrollTo(0, 0);
    }
    if (demoState === 'metadata') {
      await clickSampleAndMaybeInspect('sample-metadata.png', false, true);
      document.querySelector('.sample-strip')?.classList.add('hidden');
      document.querySelector('.inspect-grid')?.classList.add('hidden');
      document.querySelector('.result-section')?.classList.add('hidden');
      window.scrollTo(0, 0);
    }
    if (demoState === 'register') document.querySelector('[data-tab="register"]')?.click();
    if (demoState === 'guide') document.querySelector('[data-tab="guide"]')?.click();
  }, 250);
}
