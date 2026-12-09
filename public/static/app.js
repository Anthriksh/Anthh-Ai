const csrfToken = document.querySelector('meta[name="csrf-token"]')?.content || '';
const toast = document.getElementById('toast');
let toastTimer;

function showToast(message) {
  if (!toast) return;
  toast.textContent = message;
  toast.classList.add('visible');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => toast.classList.remove('visible'), 2800);
}

async function postJSON(url, data = {}) {
  const response = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken },
    body: JSON.stringify(data),
  });
  const result = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(result.error || 'Something went wrong. Please try again.');
  return result;
}

const input = document.getElementById('message-input');
const form = document.getElementById('chat-form');
const content = document.getElementById('chat-content');
const scroll = document.getElementById('chat-scroll');
let conversationId = content?.dataset.conversationId || null;

function appendMessage(role, text, pending = false) {
  document.getElementById('welcome')?.remove();
  const row = document.createElement('article');
  row.className = `message-row ${role === 'user' ? 'user-row' : 'assistant-row'} ${pending ? 'pending-row' : ''}`;
  const avatar = document.createElement('div');
  avatar.className = `message-avatar ${role === 'user' ? 'user-avatar' : 'ai-avatar'}`;
  avatar.textContent = role === 'user' ? 'You' : 'A';
  const body = document.createElement('div');
  body.className = 'message-body';
  const name = document.createElement('div');
  name.className = 'message-name';
  name.textContent = role === 'user' ? 'You' : 'Anthh AI';
  const message = document.createElement('div');
  message.className = 'message-text';
  message.textContent = text;
  if (pending) message.innerHTML = '<span class="typing-dots"><i></i><i></i><i></i></span><span class="typing-label">' + (document.body.dataset.cloudMode === 'true' ? 'Thinking…' : 'Thinking on your Mac…') + '</span>';
  body.append(name, message);
  row.append(avatar, body);
  content.append(row);
  scroll.scrollTop = scroll.scrollHeight;
  return row;
}

if (form) {
  input.addEventListener('input', () => {
    input.style.height = 'auto';
    input.style.height = `${Math.min(input.scrollHeight, 160)}px`;
  });
  input.addEventListener('keydown', (event) => {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      form.requestSubmit();
    }
  });
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const message = input.value.trim();
    if (!message) return;
    input.value = '';
    input.style.height = 'auto';
    input.disabled = true;
    document.getElementById('send-button').disabled = true;
    appendMessage('user', message);
    const pending = appendMessage('assistant', '', true);
    try {
      const response = await fetch('/api/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken },
        body: JSON.stringify({ message, conversation_id: conversationId }),
      });
      if (!response.ok) {
        const result = await response.json().catch(() => ({}));
        throw new Error(result.error || 'Something went wrong. Please try again.');
      }
      if (!response.body) throw new Error('This browser could not open the live reply stream.');

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';
      let answer = '';
      let done = false;
      let shouldRefreshSidebar = false;

      while (true) {
        const { value, done: ended } = await reader.read();
        if (ended) break;
        buffer += decoder.decode(value, { stream: true });
        const events = buffer.split('\n\n');
        buffer = events.pop() || '';
        for (const event of events) {
          const line = event.split('\n').find((part) => part.startsWith('data: '));
          if (!line) continue;
          const payload = JSON.parse(line.slice(6));
          if (payload.type === 'start') {
            conversationId = payload.conversation_id;
            content.dataset.conversationId = conversationId;
            if (location.search !== `?c=${conversationId}`) history.replaceState({}, '', payload.conversation_url);
            shouldRefreshSidebar = !document.querySelector(`.conversation-link[href="${CSS.escape(payload.conversation_url)}"]`);
          } else if (payload.type === 'token') {
            answer += payload.text;
            const messageText = pending.querySelector('.message-text');
            messageText.textContent = answer;
            pending.classList.remove('pending-row');
            scroll.scrollTop = scroll.scrollHeight;
          } else if (payload.type === 'error') {
            pending.querySelector('.message-text').textContent = payload.error;
            pending.classList.remove('pending-row');
            done = true;
          } else if (payload.type === 'done') {
            done = true;
          }
        }
      }
      if (!answer && !done) pending.querySelector('.message-text').textContent = 'The reply stream ended before an answer arrived. Try again.';
      if (shouldRefreshSidebar) setTimeout(() => location.reload(), 450);
    } catch (error) {
      pending.remove();
      appendMessage('assistant', `I couldn’t finish that reply. ${error.message}`);
    } finally {
      input.disabled = false;
      document.getElementById('send-button').disabled = false;
      input.focus();
    }
  });
}

document.getElementById('new-chat')?.addEventListener('click', async () => {
  try {
    const result = await postJSON('/api/conversations');
    location.href = result.url;
  } catch (error) { showToast(error.message); }
});

document.querySelectorAll('.prompt-card').forEach((card) => card.addEventListener('click', () => {
  if (!input) return;
  input.value = card.dataset.prompt;
  input.focus();
  input.dispatchEvent(new Event('input'));
}));

document.querySelector('.delete-chat')?.addEventListener('click', async (event) => {
  if (!confirm('Delete this conversation and its messages?')) return;
  try {
    await postJSON(`/api/conversations/${event.currentTarget.dataset.id}/delete`);
    location.href = '/';
  } catch (error) { showToast(error.message); }
});

document.getElementById('memory-form')?.addEventListener('submit', async (event) => {
  event.preventDefault();
  const field = document.getElementById('memory-input');
  try {
    const result = await postJSON('/api/memories', { content: field.value.trim() });
    document.getElementById('memory-empty')?.remove();
    const item = document.createElement('div');
    item.className = 'memory-item';
    item.dataset.id = result.id;
    const bullet = document.createElement('span'); bullet.className = 'memory-bullet'; bullet.textContent = '✳';
    const text = document.createElement('span'); text.textContent = result.content;
    const remove = document.createElement('button'); remove.className = 'icon-button remove-memory'; remove.title = 'Remove memory'; remove.setAttribute('aria-label', 'Remove memory'); remove.textContent = '×';
    item.append(bullet, text, remove);
    document.getElementById('memory-list').prepend(item);
    field.value = '';
    showToast('Memory saved.');
  } catch (error) { showToast(error.message); }
});

document.getElementById('memory-list')?.addEventListener('click', async (event) => {
  const button = event.target.closest('.remove-memory');
  if (!button) return;
  const item = button.closest('.memory-item');
  try {
    await postJSON(`/api/memories/${item.dataset.id}/delete`);
    item.remove();
    showToast('Memory removed.');
  } catch (error) { showToast(error.message); }
});

document.getElementById('menu-toggle')?.addEventListener('click', () => document.getElementById('sidebar').classList.toggle('open'));

if (scroll) scroll.scrollTop = scroll.scrollHeight;
