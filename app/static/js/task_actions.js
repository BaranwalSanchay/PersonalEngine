document.addEventListener('change', async (event) => {
  const checkbox = event.target.closest('[data-task-completion]');
  if (!checkbox) return;
  const requested = checkbox.checked;
  checkbox.disabled = true;
  try {
    const response = await fetch(`/api/tasks/${checkbox.dataset.taskCompletion}/completion`, {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({completed: requested}),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.detail || 'Could not update task.');
    checkbox.checked = result.completed;
    const card = checkbox.closest('.list-task-card, .individual-task-card, .task-row');
    card?.classList.toggle('is-completed', result.completed);
    const status = card?.querySelector('.status');
    if (status) { status.textContent = result.completed ? 'completed' : 'planned'; status.className = `status status-${result.completed ? 'completed' : 'planned'}`; }
    const message = document.getElementById('task-action-message');
    if (message) message.textContent = result.completed ? 'Task completed.' : 'Task reopened.';
  } catch (error) {
    checkbox.checked = !requested;
    const message = document.getElementById('task-action-message');
    if (message) message.textContent = error.message;
  } finally {
    checkbox.disabled = false;
  }
});

document.addEventListener('change', async (event) => {
  const checkbox = event.target.closest('[data-reminder-completion]');
  if (!checkbox) return;
  checkbox.disabled = true;
  try {
    const response = await fetch(`/api/reminders/${checkbox.dataset.reminderCompletion}/complete`, {method: 'POST'});
    const result = await response.json();
    if (!response.ok) throw new Error(result.detail || 'Could not complete reminder.');
    checkbox.checked = true;
    checkbox.closest('.reminder-row')?.classList.add('is-completed');
    const status = checkbox.closest('.reminder-row')?.querySelector('[data-reminder-status]');
    if (status) {
      status.textContent = result.status;
      status.className = `status status-${result.status}`;
    }
    const message = document.getElementById('reminder-action-message');
    if (message) message.textContent = 'Reminder completed.';
  } catch (error) {
    checkbox.checked = false;
    checkbox.disabled = false;
    const message = document.getElementById('reminder-action-message');
    if (message) message.textContent = error.message;
  }
});
