import { createGateway } from './gateway.js';
import { createMemoryAdapter } from './memory-adapter.js';
import { createScreen } from './screen.js';

const CONVERSATION = 'conv-demo-1';
const OWNERS = [
  { id: 'owner-a', name: 'Alex', otherName: 'Riley', recipientId: 'owner-b', column: 'column-a' },
  { id: 'owner-b', name: 'Riley', otherName: 'Alex', recipientId: 'owner-a', column: 'column-b' },
];

const browserClock = {
  now: () => Date.now(),
  setTimeout(fn, ms) {
    return setTimeout(fn, ms);
  },
  clearTimeout(id) {
    clearTimeout(id);
  },
};

function shortTime(value) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '';
  return date.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
}

function render(root, screen) {
  const view = screen.snapshot();
  const thread = root.querySelector('.thread');
  thread.replaceChildren();
  for (const message of view.messages) {
    const item = document.createElement('p');
    const mine = message.senderId === screen.ownerId;
    item.className = mine ? 'mine' : 'theirs';
    const who = document.createElement('span');
    who.className = 'who';
    who.textContent = mine ? screen.displayName : screen.otherName;
    const body = document.createElement('span');
    body.className = 'body';
    body.textContent = message.text;
    const status = document.createElement('span');
    status.className = 'status';
    status.textContent = `${message.status} ${shortTime(message.time)}`.trim();
    item.append(who, body, status);
    thread.append(item);
  }
  for (const missed of view.notDelivered) {
    const item = document.createElement('p');
    item.className = 'missed';
    const body = document.createElement('span');
    body.className = 'body';
    body.textContent = missed.text;
    const status = document.createElement('span');
    status.className = 'status';
    status.textContent = missed.status;
    item.append(body, status);
    thread.append(item);
  }
  thread.scrollTop = thread.scrollHeight;
}

function bind(root, screen) {
  const form = root.querySelector('form');
  const field = root.querySelector('textarea');
  const note = root.querySelector('.note');
  screen.onChange(() => render(root, screen));
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const result = await screen.send(field.value);
    if (result.ok) {
      field.value = '';
      note.textContent = '';
    } else if (result.reason === 'empty') {
      note.textContent = 'Enter a message.';
    } else if (result.reason === 'too long') {
      note.textContent = 'Keep it to 1,000 characters.';
    } else if (result.reason === 'not text') {
      note.textContent = 'Text only.';
    } else {
      note.textContent = '';
    }
    render(root, screen);
  });
}

async function openAdapter() {
  try {
    const config = await import('./config.js');
    if (config.url && config.anonKey) {
      return { remote: config };
    }
  } catch {
    // No copied config file. One shared stand-in is enough for this page.
  }
  return { remote: null, memory: createMemoryAdapter() };
}

const opened = await openAdapter();

for (const owner of OWNERS) {
  let adapter = opened.memory;
  if (opened.remote) {
    const remote = await import('./supabase-adapter.js');
    adapter = remote.createSupabaseAdapter(opened.remote);
  }
  const screen = createScreen({
    ownerId: owner.id,
    displayName: owner.name,
    otherName: owner.otherName,
    recipientId: owner.recipientId,
    conversationId: CONVERSATION,
    gateway: createGateway(adapter),
    clock: browserClock,
  });
  const root = document.getElementById(owner.column);
  bind(root, screen);
  await screen.start();
  render(root, screen);
}
