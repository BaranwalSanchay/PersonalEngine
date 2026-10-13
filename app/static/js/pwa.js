(() => {
  const indicator = document.getElementById('offline-indicator');
  function updateConnection() {
    if (indicator) indicator.hidden = navigator.onLine;
  }
  window.addEventListener('online', updateConnection);
  window.addEventListener('offline', updateConnection);
  updateConnection();
  if ('serviceWorker' in navigator) {
    window.addEventListener('load', () => {
      navigator.serviceWorker.register('/sw.js').catch(() => {});
    });
  }
})();
