const TEXT_LIMIT = 1000;
const REFUSED = ['email', 'location', 'phone', 'phoneNumber', 'file', 'photo', 'address'];

function refused(extras) {
  return REFUSED.some((key) => Object.prototype.hasOwnProperty.call(extras, key));
}

export function validateText(text) {
  if (typeof text !== 'string' || text.trim() === '') {
    return { ok: false, reason: 'empty' };
  }
  if (text.length > TEXT_LIMIT) {
    return { ok: false, reason: 'too long' };
  }
  return { ok: true, text };
}

export function createScreen(options) {
  const messages = [];
  const notDelivered = [];
  let notify = () => {};
  let unlisten = () => {};

  function emit() {
    notify();
  }

  function take(row) {
    const existing = messages.find((message) => message.id === row.id);
    if (existing) {
      existing.status = row.status;
      existing.time = row.time;
      existing.text = row.text;
      return true;
    }
    messages.push({
      id: row.id,
      text: row.text,
      time: row.time,
      status: row.status,
      senderId: row.senderId,
    });
    return false;
  }

  return {
    ownerId: options.ownerId,
    displayName: options.displayName,
    otherName: options.otherName,

    snapshot() {
      return {
        messages: messages.map((message) => ({ ...message })),
        notDelivered: notDelivered.map((message) => ({ ...message })),
      };
    },

    onChange(fn) {
      notify = fn;
    },

    async start() {
      unlisten = options.gateway.listen(options.conversationId, options.ownerId, (row) => {
        take(row);
        emit();
      });
      const rows = await options.gateway.load(options.conversationId);
      for (const row of rows) take(row);
      emit();
    },

    stop() {
      options.gateway.stop(unlisten);
    },

    async send(text, extras) {
      const extra = extras && typeof extras === 'object' ? extras : {};
      if (refused(extra)) {
        return { ok: false, reason: 'not text' };
      }
      const check = validateText(text);
      if (!check.ok) return check;

      let finished = false;
      const attempt = { text: check.text, status: 'not delivered' };
      const handle = options.clock.setTimeout(() => {
        if (finished) return;
        finished = true;
        notDelivered.push(attempt);
        emit();
      }, 10000);

      try {
        const row = await options.gateway.send({
          conversationId: options.conversationId,
          senderId: options.ownerId,
          recipientId: options.recipientId,
          text: check.text,
        });
        if (finished) return { ok: false, reason: 'not delivered' };
        finished = true;
        options.clock.clearTimeout(handle);
        take(row);
        emit();
        return { ok: true, status: 'stored', id: row.id };
      } catch {
        if (!finished) {
          finished = true;
          options.clock.clearTimeout(handle);
          notDelivered.push(attempt);
          emit();
        }
        return { ok: false, reason: 'not delivered' };
      }
    },
  };
}
