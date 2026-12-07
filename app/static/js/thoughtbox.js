const diary = document.getElementById('thoughtbox-body');
if (diary?.value === '\u2022 ') diary.setSelectionRange(2, 2);
function changePoints(mode) {
  const start = diary.selectionStart, end = diary.selectionEnd;
  const first = diary.value.lastIndexOf('\n', start - 1) + 1;
  let last = diary.value.indexOf('\n', end);
  if (last < 0) last = diary.value.length;
  const lines = diary.value.slice(first, last).split('\n');
  const changed = lines.map(line => {
    const match = line.match(/^( *)(?:[\u2022\u25e6\u25aa-] )?(.*)$/);
    const level = mode === 'outdent' ? Math.max(0, Math.floor(match[1].length / 4) - 1) : Math.floor(match[1].length / 4) + 1;
    return '    '.repeat(level) + ['\u2022', '\u25e6', '\u25aa'][Math.min(level, 2)] + ' ' + match[2];
  }).join('\n');
  diary.setRangeText(changed, first, last, 'select');
  if (start === end) diary.setSelectionRange(first + changed.length, first + changed.length);
  diary.focus();
}
diary?.addEventListener('keydown', event => {
  if (event.key === 'Tab') {
    event.preventDefault();
    changePoints(event.shiftKey ? 'outdent' : 'indent');
  } else if (event.key === 'Enter') {
    const pos = diary.selectionStart;
    const first = diary.value.lastIndexOf('\n', pos - 1) + 1;
    const match = diary.value.slice(first, pos).match(/^( *)([\u2022\u25e6\u25aa-]) (.*)$/);
    if (!match) return;
    event.preventDefault();
    if (!match[3].trim()) diary.setRangeText('', first, pos, 'end');
    else diary.setRangeText('\n' + match[1] + match[2] + ' ', pos, diary.selectionEnd, 'end');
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
