(() => {
  const root = document.getElementById('calendar');
  const filters = document.getElementById('calendar-filters');
  const error = document.getElementById('calendar-error');
  const dialog = document.getElementById('calendar-create');
  const form = document.getElementById('calendar-create-form');
  const editDialog = document.getElementById('calendar-edit');
  const editForm = document.getElementById('calendar-edit-form');
  const editError = document.getElementById('calendar-edit-error');
  const editOpen = document.getElementById('calendar-edit-open');
  let editItem = null;

  function showError(message, node = error) {
    node.textContent = message;
    node.hidden = false;
  }
  function filterParams() {
    const params = new URLSearchParams();
    for (const input of filters.querySelectorAll('input, select')) {
      if (input.type === 'checkbox' || input.value) {
        params.set(input.name, input.type === 'checkbox' ? String(input.checked) : input.value);
      }
    }
    return params;
  }
  async function request(url, body) {
    const response = await fetch(url, {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(body)
    });
    if (!response.ok) {
      const result = await response.json().catch(() => ({}));
      throw new Error(typeof result.detail === 'string' ? result.detail : 'Could not save calendar change.');
    }
    return response.json();
  }
  async function loadItem(kind, itemId) {
    const response = await fetch(`/api/calendar/items/${kind}/${itemId}`);
    const result = await response.json();
    if (!response.ok) throw new Error(result.detail || 'Could not load calendar item.');
    return result;
  }
  function appLocalDate(value) {
    if (!value) return '';
    const parts = new Intl.DateTimeFormat('en-CA', {
      timeZone: root.dataset.timezone,
      year: 'numeric', month: '2-digit', day: '2-digit',
      hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
    }).formatToParts(new Date(value));
    const part = (name) => parts.find((item) => item.type === name).value;
    return `${part('year')}-${part('month')}-${part('day')}T${part('hour')}:${part('minute')}`;
  }
  function showEditField(name, visible) {
    editForm.querySelector(`[data-edit-field="${name}"]`).hidden = !visible;
  }
  async function openItemEditor(kind, itemId) {
    editError.hidden = true;
    try {
      editItem = await loadItem(kind, itemId);
      editForm.elements.title.value = editItem.title;
      editForm.elements.start.value = appLocalDate(editItem.start);
      editForm.elements.end.value = appLocalDate(editItem.end);
      editForm.elements.deadline.value = appLocalDate(editItem.deadline);
      editForm.elements.project_id.value = editItem.project_id || '';
      editForm.elements.accent_color.value = editItem.accent_color || '#455bd1';
      const deadline = kind === 'deadline';
      document.getElementById('calendar-start-label').textContent =
        deadline ? 'Deadline' : kind === 'reminder' ? 'Reminder time' : 'Start';
      showEditField('start', true);
      showEditField('end', kind === 'event' || (kind === 'task' && !deadline));
      showEditField('deadline', kind === 'task' && !deadline);
      showEditField('project', kind === 'task' || kind === 'deadline' || kind === 'event');
      showEditField('color', kind !== 'reminder');
      editOpen.href = editItem.url;
      editOpen.hidden = !editItem.url;
      for (const input of editForm.querySelectorAll('input, select')) {
        input.disabled = !editItem.editable;
      }
      for (const button of editForm.querySelectorAll('#calendar-edit-save, #calendar-edit-duplicate, #calendar-edit-delete')) {
        button.hidden = !editItem.editable;
      }
      editDialog.showModal();
    } catch (problem) {
      showError(problem.message);
    }
  }
  const calendar = new FullCalendar.Calendar(root, {
    initialView: 'timeGridWeek',
    themeSystem: 'classic',
    timeZone: root.dataset.timezone,
    height: 'auto',
    nowIndicator: true,
    selectable: true,
    selectMirror: true,
    editable: true,
    droppable: true,
    eventDurationEditable: true,
    headerToolbar: {left: 'prev,next today', center: 'title', right: 'timeGridDay,timeGridWeek,dayGridMonth,listWeek'},
    buttonText: {timeGridDay: 'Day', timeGridWeek: 'Week', dayGridMonth: 'Month', listWeek: 'Agenda'},
    events: async (info, success, failure) => {
      const params = filterParams();
      params.set('start', info.startStr);
      params.set('end', info.endStr);
      try {
        const response = await fetch(`/api/calendar/events?${params}`);
        if (!response.ok) throw new Error('Could not load calendar items.');
        const items = await response.json();
        success(items.map(item => {
          // FullCalendar 7 uses color; older API responses use backgroundColor.
          const color = item.color || item.backgroundColor || '#455bd1';
          const rgb = /^#[0-9a-f]{6}$/i.test(color)
            ? color.slice(1).match(/../g).map(part => parseInt(part, 16)) : [69, 91, 209];
          const contrast = rgb[0] * .299 + rgb[1] * .587 + rgb[2] * .114 > 160 ? '#19243a' : '#fff';
          return {...item, color, contrastColor: contrast,
            extendedProps: {...item.extendedProps, solidColor: color, solidContrast: contrast}};
        }));
        error.hidden = true;
      } catch (problem) {
        showError(problem.message);
        failure(problem);
      }
    },
    eventClassNames: ({event}) => event.extendedProps.kind === 'task' && event.extendedProps.completed ? ['calendar-completed'] : [],
    eventContent: ({event, timeText}) => {
      const details = document.createElement('div');
      details.className = 'calendar-item-content';
      const minutes = event.end && event.start ? (event.end - event.start) / 60000 : 60;
      if (timeText && minutes >= 45) {
        const time = document.createElement('small');
        time.textContent = timeText;
        details.append(time);
      }
      const title = document.createElement('strong');
      title.textContent = event.title;
      details.append(title);
      return {domNodes: [details]};
    },
    eventDidMount: ({event, el, timeText}) => {
      el.title = `${timeText || ''} ${event.title}`.trim();
      const completed = event.extendedProps.completed;
      const color = completed ? '#737987' : event.extendedProps.solidColor || event.color || '#455bd1';
      const contrast = completed ? '#fff' : event.extendedProps.solidContrast || '#fff';
      el.style.setProperty('--fc-event-color', color);
      el.style.setProperty('--fc-event-contrast-color', contrast);
      el.style.setProperty('background-color', color, 'important');
      el.style.setProperty('border-color', color, 'important');
      el.style.setProperty('color', contrast, 'important');
      el.style.setProperty('opacity', '1');
    },
    eventClick: ({event, jsEvent}) => {
      jsEvent.preventDefault();
      const props = event.extendedProps;
      openItemEditor(props.kind, props.itemId || props.taskId);
    },
    select: (info) => {
      const formatter = new Intl.DateTimeFormat(undefined, {
        dateStyle: 'medium', timeStyle: 'short', timeZone: root.dataset.timezone,
      });
      document.getElementById('selected-slot').textContent =
        `${formatter.format(info.start)} – ${formatter.format(info.end)}`;
      document.getElementById('calendar-create-error').hidden = true;
      form.reset();
      form.elements.start.value = appLocalDate(info.start);
      form.elements.end.value = appLocalDate(info.end);
      form.elements.project_id.value = root.dataset.initialProject || '';
      form.elements.kind.value = root.dataset.initialKind || 'event';
      dialog.showModal();
      form.elements.title.focus();
    },
    eventDrop: saveSchedule,
    eventResize: saveSchedule,
    eventReceive: async ({event}) => {
      const taskId = event.extendedProps.taskId;
      const end = event.end || new Date(event.start.getTime() + 60 * 60 * 1000);
      try {
        await request(`/api/calendar/tasks/${taskId}/schedule`, {
          start: event.start.toISOString(), end: end.toISOString(),
        });
        document.querySelector(`.calendar-backlog-item[data-task-id="${taskId}"]`)?.remove();
        calendar.refetchEvents();
      } catch (problem) {
        event.remove();
        showError(problem.message);
      }
    },
  });
  new FullCalendar.Interaction.Draggable(document.getElementById('calendar-backlog'), {
    itemSelector: '.calendar-backlog-item',
    eventData: (element) => ({
      title: element.dataset.title,
      duration: {minutes: Number(element.dataset.duration) || 60},
      backgroundColor: element.dataset.color,
      color: element.dataset.color,
      borderColor: element.dataset.color,
      extendedProps: {kind: 'task', taskId: Number(element.dataset.taskId),
        url: `/tasks/${element.dataset.taskId}`},
    }),
  });
  async function saveSchedule(info) {
    const event = info.event;
    if (event.extendedProps.kind !== 'task') { info.revert(); return; }
    try {
      await request(`/api/calendar/tasks/${event.extendedProps.taskId}/schedule`, {
        start: event.start.toISOString(), end: event.end ? event.end.toISOString() : null,
      });
      error.hidden = true;
    } catch (problem) {
      info.revert();
      showError(problem.message);
    }
  }
  filters.addEventListener('change', () => calendar.refetchEvents());
  filters.querySelector('input[name="context"]').addEventListener('input', () => calendar.refetchEvents());
  form.addEventListener('submit', async (event) => {
    if (event.submitter?.value === 'cancel') return;
    event.preventDefault();
    const start = form.elements.start.value;
    const end = form.elements.end.value;
    if (!start || !end || end <= start) {
      showError('End must be after start.', document.getElementById('calendar-create-error'));
      return;
    }
    try {
      await request('/api/calendar/create', {
        kind: form.elements.kind.value, title: form.elements.title.value,
        start, end,
        project_id: form.elements.project_id.value ? Number(form.elements.project_id.value) : null,
        accent_color: form.elements.accent_color.value,
      });
      dialog.close();
      calendar.unselect();
      calendar.refetchEvents();
    } catch (problem) {
      showError(problem.message, document.getElementById('calendar-create-error'));
    }
  });
  editForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    if (!editItem) return;
    editError.hidden = true;
    const deadline = editItem.kind === 'deadline';
    const body = {
      title: editForm.elements.title.value,
      start: editForm.elements.start.value || null,
      end: editForm.elements.end.value || null,
      deadline: deadline ? null : editForm.elements.deadline.value || null,
      project_id: editForm.elements.project_id.value ? Number(editForm.elements.project_id.value) : null,
      accent_color: editForm.elements.accent_color.value || null,
    };
    try {
      await request(`/api/calendar/items/${editItem.kind}/${editItem.id}/edit`, body);
      editDialog.close();
      calendar.refetchEvents();
      error.hidden = true;
    } catch (problem) {
      showError(problem.message, editError);
    }
  });
  document.getElementById('calendar-edit-delete').addEventListener('click', async () => {
    if (!editItem || !window.confirm('Delete this calendar item?')) return;
    try {
      await request(`/api/calendar/items/${editItem.kind}/${editItem.id}/delete`, {});
      editDialog.close();
      calendar.refetchEvents();
    } catch (problem) {
      showError(problem.message, editError);
    }
  });
  document.getElementById('calendar-edit-duplicate').addEventListener('click', async () => {
    if (!editItem) return;
    try {
      const result = await request(`/api/calendar/items/${editItem.kind}/${editItem.id}/duplicate`, {});
      editDialog.close();
      calendar.refetchEvents();
    } catch (problem) {
      showError(problem.message, editError);
    }
  });
  calendar.render();
})();
