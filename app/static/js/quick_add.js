document.addEventListener('keydown', (event) => {
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
    event.preventDefault();
    if (location.pathname === '/quick-add') document.getElementById('capture-text').focus();
    else location.assign('/quick-add');
  }
});

const form = document.getElementById('capture-form');
if (form) {
  let preview;
  let saveRequestId;
  let captureSource = 'web';
  const error = document.getElementById('capture-error');
  const panel = document.getElementById('capture-preview');
  const result = document.getElementById('capture-result');
  const fields = document.getElementById('capture-fields');
  const queuePanel = document.getElementById('capture-queue');
  const queueList = document.getElementById('capture-queue-list');
  const existingProjects = JSON.parse(panel.dataset.projects || '[]');
  const fieldSpecs = [
    ['kind', 'Type', 'select', ['task', 'event', 'reminder']],
    ['title', 'Title', 'text'],
    ['deadline', 'Task deadline', 'datetime-local'],
    ['scheduled_start', 'Event start', 'datetime-local'],
    ['reminder_at', 'Reminder time', 'datetime-local'],
    ['priority', 'Priority', 'select', ['critical', 'high', 'medium', 'low', 'someday']],
    ['estimated_minutes', 'Duration in minutes', 'number'],
    ['tags', 'Tags, comma separated', 'text'],
    ['project', 'Existing project', 'select'],
    ['context', 'Context', 'text'],
    ['recurrence', 'Repeat', 'select', ['', 'day', 'weekday', 'monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday', 'month', 'year']],
  ];
  async function post(url, body) {
    const response = await fetch(url, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
    let data = {};
    try { data = await response.json(); } catch { /* Non-JSON server failures can be retried. */ }
    if (!response.ok) {
      const error = new Error(typeof data.detail === 'string' ? data.detail : 'Capture failed');
      error.status = response.status;
      throw error;
    }
    return data;
  }
  function retryable(error) { return error instanceof TypeError || error.status >= 500; }
  function showQueued() {
    panel.hidden = true; result.hidden = false;
    result.textContent = 'Saved on this device. It will sync when the app reconnects.';
  }
  async function renderQueue() {
    try {
      const items = await window.OfflineCapture.list();
      queuePanel.hidden = items.length === 0;
      queueList.replaceChildren();
      for (const item of items) {
        const row = document.createElement('li'); row.className = 'quick-queue-item';
        const title = document.createElement('strong'); title.textContent = item.display;
        row.append(title);
        if (item.error) {
          const issue = document.createElement('p'); issue.textContent = item.error;
          row.append(issue);
        }
        const edit = document.createElement('button'); edit.type = 'button'; edit.textContent = 'Copy to editor';
        edit.addEventListener('click', () => {
          document.getElementById('capture-text').value = item.display;
          document.getElementById('capture-text').focus();
        });
        const remove = document.createElement('button'); remove.type = 'button'; remove.textContent = 'Remove';
        remove.addEventListener('click', () => window.OfflineCapture.remove(item.request_id));
        row.append(edit, remove); queueList.append(row);
      }
    } catch (e) { error.textContent = `Offline storage unavailable: ${e.message}`; error.hidden = false; }
  }
  window.addEventListener('capture-queue-change', renderQueue);
  document.getElementById('capture-retry').addEventListener('click', () => window.OfflineCapture.flush());
  renderQueue();
  const shared = new URLSearchParams(location.search);
  const sharedText = [shared.get('title'), shared.get('text'), shared.get('url')].filter(Boolean).join(' ');
  if (sharedText) document.getElementById('capture-text').value = sharedText;
  function localDate(value) {
    if (!value) return '';
    const date = new Date(value);
    const local = new Date(date.getTime() - date.getTimezoneOffset() * 60000);
    return local.toISOString().slice(0, 16);
  }
  function draw(p) {
    fields.replaceChildren();
    for (const [key, label, type, choices] of fieldSpecs) {
      const wrapper = document.createElement('div');
      const labelNode = document.createElement('label'); labelNode.htmlFor = `capture-${key}`; labelNode.textContent = label;
      const input = document.createElement(type === 'select' ? 'select' : 'input');
      input.id = `capture-${key}`;
      if (type === 'select') {
        const options = key === 'project' ? ['', ...existingProjects] : choices;
        for (const choice of options) {
          const option = document.createElement('option'); option.value = choice; option.textContent = choice || (key === 'project' ? 'No project' : 'None'); input.append(option);
        }
      } else input.type = type;
      input.value = type === 'datetime-local' ? localDate(p[key])
        : key === 'project' ? existingProjects.find((name) => name.toLowerCase() === String(p[key] || '').toLowerCase()) || ''
        : Array.isArray(p[key]) ? p[key].join(', ') : p[key] ?? '';
      if (key === 'title') input.required = true;
      if (key === 'estimated_minutes') input.min = '1';
      wrapper.append(labelNode, input); fields.append(wrapper);
    }
    document.getElementById('capture-ambiguities').textContent = p.ambiguities.length ? `Check these details: ${p.ambiguities.join('; ')}` : 'Check the fields before saving.';
  }
  window.showCapturePreview = (data, source = 'voice') => {
    preview = data.preview;
    captureSource = source;
    saveRequestId = crypto.randomUUID();
    document.getElementById('capture-text').value = data.transcript || preview.raw_text;
    draw(preview);
    panel.hidden = false;
    result.hidden = true;
    error.hidden = true;
  };
  function reviewedPreview() {
    const edited = {...preview, ambiguities: []};
    for (const [key, , type] of fieldSpecs) {
      const value = document.getElementById(`capture-${key}`).value.trim();
      edited[key] = type === 'datetime-local' ? value ? new Date(value).toISOString() : null
        : key === 'tags' ? value.split(',').map(tag => tag.trim()).filter(Boolean)
        : key === 'estimated_minutes' ? value ? Number(value) : null
        : value || (key === 'title' || key === 'kind' || key === 'priority' ? value : null);
    }
    return edited;
  }
  function showSaved(saved) {
    panel.hidden = true; result.hidden = false;
    result.replaceChildren(document.createTextNode(saved.fallback ? 'Saved original text in Inbox. ' : `Saved ${saved.kind}. `));
    const undo = document.createElement('button'); undo.type = 'button'; undo.textContent = 'Undo';
    undo.addEventListener('click', async () => {
      try { await post(`/api/capture/${saved.undo_token}/undo`, {}); result.textContent = 'Capture undone.'; }
      catch (e) { error.textContent = e.message; error.hidden = false; }
    });
    result.append(undo);
  }
  form.addEventListener('submit', async (event) => {
    event.preventDefault(); error.hidden = true; result.hidden = true;
    const rawText = document.getElementById('capture-text').value;
    const offlineBody = {
      raw_text: rawText, source: 'offline', auto_create: true,
      request_id: crypto.randomUUID(), captured_at: new Date().toISOString()
    };
    if (!navigator.onLine) {
      try { await window.OfflineCapture.enqueue('/api/capture', offlineBody, rawText); showQueued(); }
      catch (e) { error.textContent = e.message; error.hidden = false; }
      return;
    }
    try {
      const data = await post('/api/capture', {raw_text: rawText, source: captureSource});
      preview = data.preview; saveRequestId = crypto.randomUUID(); draw(preview); panel.hidden = false;
    } catch (e) {
      if (retryable(e)) {
        try { await window.OfflineCapture.enqueue('/api/capture', offlineBody, rawText); showQueued(); }
        catch (storageError) { error.textContent = storageError.message; error.hidden = false; }
      } else { error.textContent = e.message; error.hidden = false; }
    }
  });
  document.getElementById('capture-save').addEventListener('click', async () => {
    error.hidden = true;
    const body = {preview: reviewedPreview(), reviewed: true, source: captureSource, request_id: saveRequestId};
    try { showSaved(await post('/api/capture/save', body)); }
    catch (e) {
      if (retryable(e)) {
        try { await window.OfflineCapture.enqueue('/api/capture/save', body, preview.raw_text); showQueued(); }
        catch (storageError) { error.textContent = storageError.message; error.hidden = false; }
      } else { error.textContent = e.message; error.hidden = false; }
    }
  });
  document.getElementById('capture-inbox').addEventListener('click', async () => {
    error.hidden = true;
    const body = {preview, inbox_fallback: true, source: captureSource, request_id: saveRequestId};
    try { showSaved(await post('/api/capture/save', body)); }
    catch (e) {
      if (retryable(e)) {
        try { await window.OfflineCapture.enqueue('/api/capture/save', body, preview.raw_text); showQueued(); }
        catch (storageError) { error.textContent = storageError.message; error.hidden = false; }
      } else { error.textContent = e.message; error.hidden = false; }
    }
  });
}
