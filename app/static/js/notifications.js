(() => {
  const toggle = document.getElementById('notification-toggle');
  const panel = document.getElementById('notification-panel');
  const count = document.getElementById('notification-count');
  const list = document.getElementById('notification-list');
  const permissionButton = document.getElementById('browser-permission');
  const permissionMessage = document.getElementById('notification-permission-message');
  let seenIds = [];
  try { seenIds = JSON.parse(sessionStorage.getItem('shown-reminders') || '[]'); }
  catch { seenIds = []; }
  const seen = new Set(Array.isArray(seenIds) ? seenIds : []);

  function permissionState() {
    if (!('Notification' in window)) {
      permissionButton.hidden = true;
      permissionMessage.textContent = 'Browser alerts are unavailable here. In-app notifications still work.';
      permissionMessage.hidden = false;
      return;
    }
    permissionButton.hidden = Notification.permission !== 'default';
    permissionMessage.hidden = Notification.permission !== 'denied';
    if (Notification.permission === 'denied') {
      permissionMessage.textContent = 'Browser alerts are blocked. In-app notifications still work.';
    }
  }
  permissionButton.addEventListener('click', async () => {
    try { await Notification.requestPermission(); }
    catch { permissionMessage.textContent = 'Browser alerts could not be enabled.'; permissionMessage.hidden = false; }
    permissionState();
    refresh();
  });
  toggle.addEventListener('click', () => {
    panel.hidden = !panel.hidden;
    toggle.setAttribute('aria-expanded', String(!panel.hidden));
    if (!panel.hidden) refresh();
  });

  async function acknowledge(id) {
    const response = await fetch(`/api/notifications/${id}/ack`, {method: 'POST'});
    if (response.ok) refresh();
  }
  function render(items) {
    count.textContent = String(items.length);
    count.hidden = items.length === 0;
    list.replaceChildren();
    if (!items.length) {
      const empty = document.createElement('li');
      empty.textContent = 'All caught up.';
      list.append(empty);
    }
    for (const item of items) {
      const row = document.createElement('li');
      const link = document.createElement('a');
      link.href = item.url;
      link.textContent = item.title;
      row.append(link);
      if (item.status === 'sent') {
        const button = document.createElement('button');
        button.type = 'button';
        button.textContent = 'Done';
        button.addEventListener('click', () => acknowledge(item.id));
        row.append(button);
      }
      list.append(row);
      const deliveryKey = `${item.id}:${item.sent_at}`;
      if (item.browser && 'Notification' in window &&
          Notification.permission === 'granted' && !seen.has(deliveryKey)) {
        seen.add(deliveryKey);
        try { sessionStorage.setItem('shown-reminders', JSON.stringify([...seen])); }
        catch { /* Browser storage is optional. */ }
        try {
          const notice = new Notification(item.title, {body: 'Reminder due', tag: `reminder-${item.id}`});
          notice.onclick = () => { window.focus(); window.location.href = item.url; };
        } catch { /* In-app delivery remains available. */ }
      }
    }
  }
  async function refresh() {
    try {
      const response = await fetch('/api/notifications');
      if (!response.ok) return;
      render(await response.json());
    } catch { /* A temporary connection loss leaves the current list visible. */ }
  }
  permissionState();
  refresh();
  setInterval(refresh, 30000);
})();
