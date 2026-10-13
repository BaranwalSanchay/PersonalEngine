(function () {
  const oldKey = 'personal-manager-theme';
  const saved = localStorage.getItem('engine-theme') || localStorage.getItem(oldKey);
  if (saved) {
    localStorage.setItem('engine-theme', saved);
    localStorage.removeItem(oldKey);
  }
  if (saved === 'dark' || saved === 'light') document.documentElement.dataset.theme = saved;
  const button = document.getElementById('theme-toggle');
  if (button) button.addEventListener('click', function () {
    const next = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
    document.documentElement.dataset.theme = next;
    localStorage.setItem('engine-theme', next);
  });
})();
