import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { createGateway } from '../gateway.js';
import { createMemoryAdapter } from '../memory-adapter.js';
import { createScreen } from '../screen.js';

const CONVERSATION = 'conv-demo-1';
const ALEX = { id: 'owner-a', name: 'Alex', recipientId: 'owner-b', otherName: 'Riley' };
const RILEY = { id: 'owner-b', name: 'Riley', recipientId: 'owner-a', otherName: 'Alex' };

function clock() {
  let now = 0;
  const timers = [];
  return {
    now: () => now,
    setTimeout(fn, ms) {
      const handle = { at: now + ms, fn, on: true };
      timers.push(handle);
      return handle;
    },
    clearTimeout(handle) {
      if (handle) handle.on = false;
    },
    advance(ms) {
      now += ms;
      for (const handle of [...timers]) {
        if (handle.on && handle.at <= now) {
          handle.on = false;
          handle.fn();
        }
      }
    },
  };
}

function later() {
  return new Promise((resolve) => {
    setTimeout(resolve, 0);
  });
}

function pair(store = createMemoryAdapter()) {
  const time = clock();
  const alex = createScreen({
    ownerId: ALEX.id,
    displayName: ALEX.name,
    otherName: ALEX.otherName,
    recipientId: ALEX.recipientId,
    conversationId: CONVERSATION,
    gateway: createGateway(store),
    clock: time,
  });
  const riley = createScreen({
    ownerId: RILEY.id,
    displayName: RILEY.name,
    otherName: RILEY.otherName,
    recipientId: RILEY.recipientId,
    conversationId: CONVERSATION,
    gateway: createGateway(store),
    clock: time,
  });
  return { store, time, alex, riley };
}

test('empty text and a 1,001-character text never insert a row', async () => {
  const store = createMemoryAdapter();
  const gateway = createGateway(store);
  let calls = 0;
  const send = gateway.send.bind(gateway);
  gateway.send = async (input) => {
    calls += 1;
    return send(input);
  };
  const alex = createScreen({
    ownerId: ALEX.id,
    displayName: ALEX.name,
    otherName: ALEX.otherName,
    recipientId: ALEX.recipientId,
    conversationId: CONVERSATION,
    gateway,
    clock: clock(),
  });

  const empty = await alex.send('   ');
  const long = await alex.send('a'.repeat(1001));

  assert.equal(empty.ok, false);
  assert.equal(long.ok, false);
  assert.equal(calls, 0);
  assert.deepEqual(await store.load(CONVERSATION), []);
});

test('a normal send is stored only after the insert is accepted', async () => {
  let release;
  const held = {
    async insert(row) {
      await new Promise((resolve) => {
        release = resolve;
      });
      return {
        id: 'row-1',
        conversationId: row.conversationId,
        senderId: row.senderId,
        recipientId: row.recipientId,
        text: row.text,
        time: '2026-12-07T15:00:00.000Z',
        status: 'stored',
      };
    },
    async load() {
      return [];
    },
    listen() {
      return () => {};
    },
    async updateStatus() {
      throw new Error('not used');
    },
  };
  const time = clock();
  const alex = createScreen({
    ownerId: ALEX.id,
    displayName: ALEX.name,
    otherName: ALEX.otherName,
    recipientId: ALEX.recipientId,
    conversationId: CONVERSATION,
    gateway: createGateway(held),
    clock: time,
  });

  const pending = alex.send('hello');
  assert.equal(alex.snapshot().messages.length, 0);

  release();
  const result = await pending;

  assert.equal(result.ok, true);
  assert.equal(result.status, 'stored');
  assert.equal(alex.snapshot().messages.length, 1);
  assert.equal(alex.snapshot().messages[0].status, 'stored');
  assert.equal(alex.snapshot().messages[0].text, 'hello');
  assert.notEqual(alex.snapshot().messages[0].time, undefined);
});

test('the store assigns the time and ignores a time typed by the owner', async () => {
  const store = createMemoryAdapter();
  const gateway = createGateway(store);
  await gateway.send({
    conversationId: CONVERSATION,
    senderId: ALEX.id,
    recipientId: RILEY.id,
    text: 'hello',
    time: 'typed-by-owner',
  });
  const [row] = await gateway.load(CONVERSATION);
  assert.equal(row.status, 'stored');
  assert.equal(row.text, 'hello');
  assert.notEqual(row.time, 'typed-by-owner');
  assert.equal(typeof row.time, 'string');
});

test('the other screen drawing the text marks the row delivered', async () => {
  const { store, alex, riley } = pair();
  await alex.start();
  await riley.start();

  await alex.send('meet at the park');
  await later();
  await later();

  const [row] = await store.load(CONVERSATION);
  assert.equal(row.status, 'delivered');
  assert.equal(riley.snapshot().messages.length, 1);
  assert.equal(riley.snapshot().messages[0].text, 'meet at the park');
  assert.equal(riley.snapshot().messages[0].status, 'delivered');
});

test('a blocked insert shows not delivered within 10 seconds and writes no row', async () => {
  const store = createMemoryAdapter();
  const blocking = {
    insert() {
      return new Promise(() => {});
    },
    load: () => store.load(CONVERSATION),
    listen() {
      return () => {};
    },
    async updateStatus() {
      throw new Error('no row');
    },
  };
  const time = clock();
  const alex = createScreen({
    ownerId: ALEX.id,
    displayName: ALEX.name,
    otherName: ALEX.otherName,
    recipientId: ALEX.recipientId,
    conversationId: CONVERSATION,
    gateway: createGateway(blocking),
    clock: time,
  });

  const pending = alex.send('are you there');
  time.advance(10000);

  assert.equal(alex.snapshot().messages.length, 0);
  assert.equal(alex.snapshot().notDelivered.length, 1);
  assert.equal(alex.snapshot().notDelivered[0].status, 'not delivered');
  assert.equal(alex.snapshot().notDelivered[0].text, 'are you there');
  assert.deepEqual(await store.load(CONVERSATION), []);
  pending.catch(() => {});
});

test('a send that carries an email or a location never leaves the phone', async () => {
  const { store, alex } = pair();
  const email = await alex.send('hello', { email: 'alex@example.com' });
  const place = await alex.send('hello', { location: '123 Main' });

  assert.equal(email.ok, false);
  assert.equal(place.ok, false);
  assert.deepEqual(await store.load(CONVERSATION), []);
  assert.equal(alex.snapshot().messages.length, 0);
});

test('load returns stored rows and does not return a failed attempt', async () => {
  const { store, alex, riley } = pair();
  await alex.start();
  await riley.start();
  await alex.send('first');
  await later();

  const time = clock();
  const failing = createScreen({
    ownerId: ALEX.id,
    displayName: ALEX.name,
    otherName: ALEX.otherName,
    recipientId: ALEX.recipientId,
    conversationId: CONVERSATION,
    gateway: createGateway({
      insert() {
        return new Promise(() => {});
      },
      load: () => store.load(CONVERSATION),
      listen() {
        return () => {};
      },
      async updateStatus() {
        throw new Error('no row');
      },
    }),
    clock: time,
  });
  const pending = failing.send('second');
  time.advance(10000);

  const rows = await store.load(CONVERSATION);
  assert.equal(rows.length, 1);
  assert.equal(rows[0].text, 'first');
  assert.equal(failing.snapshot().notDelivered.length, 1);
  assert.equal(rows.some((row) => row.status === 'not delivered'), false);
  pending.catch(() => {});
});

test('the sender echo does not draw the row a second time', async () => {
  const { alex, riley } = pair();
  await alex.start();
  await riley.start();

  await alex.send('once');
  await later();
  await later();

  assert.equal(alex.snapshot().messages.length, 1);
  assert.equal(alex.snapshot().messages[0].text, 'once');
});

test('the screen and the page do not mention the external store by name', () => {
  const screen = readFileSync(new URL('../screen.js', import.meta.url), 'utf8');
  const page = readFileSync(new URL('../index.html', import.meta.url), 'utf8');
  assert.doesNotMatch(screen, /supabase/i);
  assert.doesNotMatch(page, /supabase/i);
});
