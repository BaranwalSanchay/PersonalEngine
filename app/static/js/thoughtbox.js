const diary = document.getElementById('thoughtbox-body');
diary?.addEventListener('keydown', (event) => {
  if (event.key !== 'Tab') return;
  event.preventDefault();
  const start = diary.selectionStart;
  const end = diary.selectionEnd;
  const lineStart = diary.value.lastIndexOf('\n', start - 1) + 1;
  if (event.shiftKey) {
    const match = diary.value.slice(lineStart).match(/^( {1,4}|\t)/);
    if (!match) return;
    diary.setRangeText('', lineStart, lineStart + match[0].length, 'preserve');
    diary.setSelectionRange(Math.max(lineStart, start - match[0].length), Math.max(lineStart, end - match[0].length));
  } else {
    diary.setRangeText('    ', lineStart, lineStart, 'preserve');
    diary.setSelectionRange(start + 4, end + 4);
  }
});
document.getElementById('thoughtbox-history-toggle')?.addEventListener('click', (event) => {
  const history = document.getElementById('thoughtbox-history');
  history.classList.toggle('is-open');
  const isOpen = history.classList.contains('is-open');
  event.currentTarget.setAttribute('aria-expanded', isOpen);
  if (isOpen) history.scrollIntoView({behavior: 'smooth', block: 'start'});
});
document.getElementById('thoughtbox-date-form')?.addEventListener('submit', (event) => {
  event.preventDefault();
  const value = document.getElementById('thoughtbox-date').value;
  if (value) window.location.href = `/thoughtbox/${value}`;
});
