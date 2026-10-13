(() => {
  const DB_NAME = 'personal-manager-offline';
  const STORE = 'captures';
  let flushing = false;

  function database() {
    return new Promise((resolve, reject) => {
      const request = indexedDB.open(DB_NAME, 1);
      request.onupgradeneeded = () => request.result.createObjectStore(STORE, {keyPath: 'request_id'});
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => reject(request.error);
    });
  }
  async function operation(mode, action) {
    const db = await database();
    try {
      return await new Promise((resolve, reject) => {
        const tx = db.transaction(STORE, mode);
        const request = action(tx.objectStore(STORE));
        let result;
        request.onsuccess = () => { result = request.result; };
        request.onerror = () => reject(request.error);
        tx.oncomplete = () => resolve(result);
        tx.onerror = () => reject(tx.error);
      });
    } finally { db.close(); }
  }
  function notify() { window.dispatchEvent(new Event('capture-queue-change')); }
  async function list() {
    const items = await operation('readonly', (store) => store.getAll());
    return items.sort((a, b) => a.queued_at.localeCompare(b.queued_at));
  }
  async function enqueue(url, body, display) {
    if (!body.request_id) body.request_id = crypto.randomUUID();
    const entry = {
      request_id: body.request_id, url, body, display,
      queued_at: new Date().toISOString(), state: 'queued', error: null
    };
    await operation('readwrite', (store) => store.put(entry));
    notify();
    return entry;
  }
  async function remove(requestId) {
    await operation('readwrite', (store) => store.delete(requestId));
    notify();
  }
  async function flush() {
    if (flushing || !navigator.onLine) return;
    flushing = true;
    try {
      for (const item of await list()) {
        if (item.state === 'conflict') continue;
        let response;
        try {
          response = await fetch(item.url, {
            method: 'POST', headers: {'Content-Type': 'application/json'},
            body: JSON.stringify(item.body)
          });
        } catch { break; }
        if (response.ok) {
          await remove(item.request_id);
          continue;
        }
        if (response.status >= 400 && response.status < 500) {
          let detail = 'Review this capture before retrying.';
          try {
            const body = await response.json();
            if (typeof body.detail === 'string') detail = body.detail;
          } catch { /* Keep a useful default message. */ }
          await operation('readwrite', (store) => store.put({...item, state: 'conflict', error: detail}));
          notify();
          continue;
        }
        break;
      }
    } finally {
      flushing = false;
      notify();
    }
  }
  window.OfflineCapture = {enqueue, list, remove, flush};
  window.addEventListener('online', flush);
  window.addEventListener('load', flush);
})();
