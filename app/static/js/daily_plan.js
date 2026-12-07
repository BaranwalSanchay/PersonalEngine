(() => {
  const root = document.getElementById('daily-planner');
  if (!root) return;
  const read = id => JSON.parse(document.getElementById(id).textContent);
  const day = root.dataset.day;
  const list = document.getElementById('plan-items');
  const addForm = document.getElementById('plan-add-form');
  const message = document.getElementById('plan-message');
  const save = document.getElementById('plan-save');
  const rows = [];
  const thoughtEntries = [];
  let selectedThoughtIndex = null;
  let draftSubtasks = [];
  let automaticNotes = '';
  const subtaskEditor = document.getElementById('plan-subtask-editor');
  const eventNotes = addForm.elements.description;
  let dirty = false, dragging = null;
  const local = value => {
    const parts = new Intl.DateTimeFormat('en-CA', {timeZone: root.dataset.timezone, year:'numeric', month:'2-digit', day:'2-digit', hour:'2-digit', minute:'2-digit', hourCycle:'h23'}).formatToParts(new Date(value));
    const get = type => parts.find(p => p.type === type).value;
    return `${get('year')}-${get('month')}-${get('day')}T${get('hour')}:${get('minute')}`;
  };
  const shift = (value, minutes) => {
    // Treat local date-time fields as wall-clock values, independent of the browser timezone.
    return new Date(Date.parse(value + 'Z') + minutes * 60000).toISOString().slice(0,16);
  };
  function markDirty() { dirty = true; message.textContent = 'Changes are ready to add to the calendar.'; }
  function node(tag, text, className) {
    const element = document.createElement(tag); element.textContent = text;
    if (className) element.className = className;
    return element;
  }
  function subtaskList(children) {
    const ul = node('ul', '', 'plan-subtasks');
    children.forEach(child => {
      const li = node('li', child.title);
      if (child.children.length) li.append(subtaskList(child.children));
      ul.append(li);
    });
    return ul;
  }
  function subtaskNotes(children, depth = 0) {
    return children.flatMap(child => [
      `${'    '.repeat(depth)}\u2022 ${child.title}`, ...subtaskNotes(child.children, depth + 1)
    ]);
  }
  function renderSubtaskEditor() {
    subtaskEditor.replaceChildren();
    function renderChildren(children, container) {
      children.forEach((child, index) => {
        const group = node('div', '', 'plan-subtask-draft');
        const line = node('div', '', 'plan-subtask-line');
        const input = document.createElement('input');
        input.type = 'text'; input.value = child.title; input.maxLength = 500; input.required = true;
        input.setAttribute('aria-label', 'Subtask title');
        input.disabled = addForm.elements.kind.value !== 'task';
        input.addEventListener('input', () => {child.title = input.value; dirty = true;});
        const add = node('button', '+', 'mini-action'); add.type = 'button';
        add.setAttribute('aria-label', 'Add nested subtask'); add.title = 'Add nested subtask';
        add.addEventListener('click', () => {child.children.push({title:'', children:[]}); dirty = true; renderSubtaskEditor();});
        const remove = node('button', 'Remove', 'mini-action'); remove.type = 'button';
        remove.setAttribute('aria-label', `Remove subtask ${child.title || index + 1}`);
        remove.addEventListener('click', () => {children.splice(index, 1); dirty = true; renderSubtaskEditor();});
        line.append(input, add, remove); group.append(line);
        if (child.children.length) {
          const nested = node('div', '', 'plan-subtask-nested');
          renderChildren(child.children, nested); group.append(nested);
        }
        container.append(group);
      });
    }
    renderChildren(draftSubtasks, subtaskEditor);
    document.getElementById('plan-subtask-empty').hidden = draftSubtasks.length > 0;
  }
  function updateAddType() {
    const kind = addForm.elements.kind.value;
    document.getElementById('plan-reminder-target').hidden = kind !== 'reminder';
    document.getElementById('plan-task-fields').hidden = kind !== 'task';
    document.getElementById('plan-event-fields').hidden = kind !== 'event';
    subtaskEditor.querySelectorAll('input').forEach(input => {input.disabled = kind !== 'task';});
    eventNotes.disabled = kind !== 'event';
    document.getElementById('plan-duration-field').hidden = kind === 'reminder';
    addForm.elements.duration.disabled = kind === 'reminder';
    addForm.elements.target.disabled = kind !== 'reminder';
    addForm.elements.channel.disabled = kind !== 'reminder';
    document.getElementById('plan-start-label').textContent = kind === 'reminder' ? 'Remind at' : 'Start';
    if (kind === 'event') {
      const generated = subtaskNotes(draftSubtasks).join('\n');
      if (automaticNotes && eventNotes.value.includes(automaticNotes)) {
        eventNotes.value = eventNotes.value.replace(automaticNotes, generated);
      } else if (!eventNotes.value.trim()) eventNotes.value = generated;
      else if (!automaticNotes && generated) eventNotes.value += `\n\n${generated}`;
      automaticNotes = generated;
    }
  }
  document.getElementById('plan-subtask-add').addEventListener('click', () => {
    draftSubtasks.push({title:'', children:[]}); dirty = true; renderSubtaskEditor();
    subtaskEditor.lastElementChild.querySelector('input').focus();
  });
  addForm.addEventListener('input', () => {dirty = true;});
  function move(from, to) {
    if (to < 0 || to >= rows.length || from === to) return;
    const anchor = rows[0].start;
    rows.splice(to, 0, rows.splice(from, 1)[0]);
    let cursor = anchor;
    for (const row of rows) {
      const duration = Math.max(1, (Date.parse(row.end + 'Z') - Date.parse(row.start + 'Z')) / 60000);
      row.start = cursor; row.end = shift(cursor, duration); cursor = row.end;
    }
    markDirty(); render();
  }
  function updateThoughts() {
    const availableRows = [...rows];
    // Match the source first so edited drafts still consume the correct point.
    const used = new Set();
    thoughtEntries.forEach(({index}) => {
      const match = availableRows.findIndex(row => row.thoughtIndex === index);
      if (match !== -1) { used.add(index); availableRows.splice(match, 1); }
    });
    thoughtEntries.forEach(({point, group, index}) => {
      if (!used.has(index)) {
        const match = availableRows.findIndex(row => row.thoughtIndex == null && row.kind === 'task' && row.title.trim() === point.title.slice(0,500).trim());
        if (match !== -1) { used.add(index); availableRows.splice(match, 1); }
      }
      group.hidden = used.has(index);
    });
    const empty = document.getElementById('plan-thought-empty');
    if (empty) empty.hidden = thoughtEntries.some(({group}) => !group.hidden);
  }
  function render() {
    updateThoughts();
    list.replaceChildren();
    document.getElementById('plan-empty').hidden = rows.length > 0;
    save.disabled = rows.length === 0;
    rows.forEach((row, index) => {
      const card = node('article', '', `plan-item plan-kind-${row.kind}`);
      const header = node('div', '', 'plan-item-header');
      const grip = node('button', '::', 'plan-drag'); grip.type = 'button'; grip.draggable = true;
      grip.title = 'Drag to reorder';
      grip.setAttribute('aria-label', `Drag ${row.title}`);
      grip.addEventListener('dragstart', event => {dragging = index; event.dataTransfer.setData('text/plain', String(index)); event.dataTransfer.effectAllowed = 'move';});
      grip.addEventListener('dragend', () => {dragging = null;});
      card.addEventListener('dragover', event => {if (dragging !== null) event.preventDefault();});
      card.addEventListener('drop', event => {event.preventDefault(); if (dragging !== null) move(dragging, index); dragging = null;});
      const content = node('div', '', 'plan-item-content');
      header.append(node('span', row.kind, `kind kind-${row.kind}`));
      [['Up', index-1], ['Down', index+1], ['Remove', null]].forEach(([label, destination]) => {
        const button = node('button', label, 'mini-action'); button.type = 'button';
        button.setAttribute('aria-label', `${label} ${row.title}`);
        button.disabled = destination !== null && (destination < 0 || destination >= rows.length);
        button.addEventListener('click', () => {if (destination === null) {rows.splice(index, 1); markDirty(); render();} else move(index, destination);});
        header.append(button);
      });
      card.append(grip, content); content.append(header);
      const titleLabel = node('label', 'Title', 'field');
      const title = document.createElement('input'); title.value = row.title; title.required = true; title.maxLength = 500;
      title.addEventListener('input', () => {row.title = title.value; markDirty();}); titleLabel.append(title); content.append(titleLabel);
      const children = row.subtasks || row.subtasks_preview;
      if (children?.length) {
        content.append(node('small', 'Subtasks', 'muted'), subtaskList(children));
      }
      if (row.description) {
        content.append(node('p', row.description, 'plan-event-context'));
      }
      const times = node('div', '', 'field-grid');
      ['start','end'].forEach(key => {
        const label = node('label', key === 'start' ? 'Start' : 'End', 'field');
        const input = document.createElement('input'); input.type = 'datetime-local'; input.required = true; input.value = row[key];
        input.addEventListener('change', () => {row[key] = input.value; markDirty();}); label.append(input); times.append(label);
      });
      content.append(times); list.append(card);
    });
  }
  const agenda = read('plan-agenda-data').sort((a,b) => a.start.localeCompare(b.start));
  for (const item of agenda) {
    const kind = item.extendedProps.kind;
    const start = item.allDay ? item.start : local(item.start);
    if (kind === 'deadline' || item.locked || start.slice(0,10) !== day) {
      const link = node('a', `${item.title} · ${item.allDay ? 'All day' : start.replace('T',' ')}`, 'plan-fixed-item');
      link.href = item.extendedProps.url || '/calendar'; document.getElementById('plan-fixed').append(link);
    } else rows.push({kind, id:item.extendedProps.itemId, title: kind === 'reminder' ? item.title.replace(/^Reminder\s*·\s*/, '') : item.title, start, end:local(item.end), subtasks_preview:item.subtasks_preview, description:item.description});
  }
  addForm.elements.kind.addEventListener('change', () => {
    dirty = true; updateAddType();
  });
  addForm.addEventListener('submit', event => {
    event.preventDefault();
    const start = `${day}T${addForm.elements.start.value}`;
    const kind = addForm.elements.kind.value;
    const row = {kind, title:addForm.elements.title.value.trim(), start, end:shift(start, kind === 'reminder' ? 1 : Number(addForm.elements.duration.value))};
    if (selectedThoughtIndex !== null) row.thoughtIndex = selectedThoughtIndex;
    if (row.kind === 'task' && draftSubtasks.length) row.subtasks = structuredClone(draftSubtasks);
    if (row.kind === 'event') row.description = eventNotes.value;
    if (row.kind === 'reminder') {
      row.channel = addForm.elements.channel.value;
      if (addForm.elements.target.value) {
        const [kind,id] = addForm.elements.target.value.split(':'); row.target_kind = kind; row.target_id = Number(id);
      }
    }
    rows.push(row); addForm.elements.title.value = '';
    selectedThoughtIndex = null;
    draftSubtasks = []; automaticNotes = ''; eventNotes.value = '';
    renderSubtaskEditor(); updateAddType();
    markDirty(); render();
  });
  const proposals = read('plan-proposals-data');
  document.querySelectorAll('[data-proposal]').forEach(button => button.addEventListener('click', () => {
    const proposal = proposals[Number(button.dataset.proposal)];
    if (rows.some(row => row.kind === 'task' && row.id === proposal.id)) {message.textContent = 'This task is already in your plan.'; return;}
    rows.push({...proposal, start:local(proposal.start), end:local(proposal.end)}); markDirty(); render();
  }));
  const thoughts = document.getElementById('plan-thought-points');
  if (thoughts) {
    const points = [], stack = [];
    read('plan-thought-data').split('\n').forEach(line => {
      const match = line.replace(/\t/g, '    ').match(/^( *)(?:([\u2022\u25e6\u25aa*-])\s*)?(.*?)\s*$/);
      if (!match || !match[3]) return;
      const indent = match[1].length || (match[2] === '\u25e6' ? 4 : match[2] === '\u25aa' ? 8 : 0);
      const point = {title: match[3], children: []};
      while (stack.length && stack[stack.length - 1].indent >= indent) stack.pop();
      if (stack.length) stack[stack.length - 1].point.children.push(point);
      else points.push(point);
      stack.push({indent, point});
    });
    points.forEach((point, index) => {
      const group = node('div', '', 'plan-thought-group');
      const button = node('button', `+ ${point.title}`, 'plan-thought-point'); button.type = 'button';
      button.setAttribute('aria-label', `Add ${point.title} to plan`);
      button.addEventListener('click', () => {
        selectedThoughtIndex = index;
        addForm.elements.title.value = point.title.slice(0,500);
        addForm.elements.kind.value = 'task';
        draftSubtasks = structuredClone(point.children);
        automaticNotes = ''; eventNotes.value = '';
        const start = rows.reduce((latest, row) => row.end > latest ? row.end : latest, `${day}T${addForm.elements.start.value || '09:00'}`);
        if (start.slice(0,10) === day) addForm.elements.start.value = start.slice(11,16);
        dirty = true; renderSubtaskEditor(); updateAddType();
        addForm.scrollIntoView({behavior:'smooth', block:'center'});
        addForm.elements.title.focus({preventScroll:true});
      });
      group.append(button);
      if (point.children.length) group.append(subtaskList(point.children));
      thoughts.append(group);
      thoughtEntries.push({point, group, index});
    });
  }
  document.getElementById('plan-items-form').addEventListener('submit', async event => {
    event.preventDefault(); save.disabled = true;
    try {
      const response = await fetch('/api/plan/apply', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({day, items:rows})});
      const result = await response.json();
      if (!response.ok) throw new Error(typeof result.detail === 'string' ? result.detail : 'Check each title and time.');
      dirty = false;
      window.location.href = `/plan?day=${day}&saved=1`;
    } catch (error) {message.textContent = error.message; save.disabled = false;}
  });
  window.addEventListener('beforeunload', event => {if (dirty) {event.preventDefault(); event.returnValue = '';}});
  render();
  renderSubtaskEditor(); updateAddType();
  if (new URLSearchParams(window.location.search).has('saved')) message.textContent = 'Plan added to calendar.';
})();
