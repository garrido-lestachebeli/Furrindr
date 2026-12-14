export function createMemoryAdapter() {
  const rows = [];
  let nextId = 1;
  const listeners = new Set();

  function publish(row) {
    const copy = { ...row };
    setTimeout(() => {
      for (const listener of [...listeners]) {
        listener({ ...copy });
      }
    }, 0);
  }

  return {
    async insert(fields) {
      const row = {
        id: `row-${nextId}`,
        conversationId: fields.conversationId,
        senderId: fields.senderId,
        recipientId: fields.recipientId,
        text: fields.text,
        time: new Date().toISOString(),
        status: 'stored',
      };
      nextId += 1;
      rows.push(row);
      publish(row);
      return { ...row };
    },

    async updateStatus(id, status) {
      if (status !== 'delivered') {
        throw new Error('status');
      }
      const row = rows.find((item) => item.id === id);
      if (!row || row.status !== 'stored') {
        throw new Error('status');
      }
      row.status = 'delivered';
      publish(row);
      return { ...row };
    },

    async load(conversationId) {
      return rows
        .filter((row) => row.conversationId === conversationId)
        .map((row) => ({ ...row }));
    },

    listen(conversationId, onRow) {
      const listener = (row) => {
        if (row.conversationId === conversationId) onRow(row);
      };
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
  };
}
