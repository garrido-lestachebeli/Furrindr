const TEXT_LIMIT = 1000;
const REFUSED = ['email', 'location', 'phone', 'phoneNumber', 'file', 'photo', 'address'];

function refused(input) {
  return REFUSED.some((key) => Object.prototype.hasOwnProperty.call(input, key));
}

export function createGateway(adapter) {
  return {
    async send(input) {
      if (refused(input)) {
        throw new Error('not text');
      }
      const text = typeof input.text === 'string' ? input.text : '';
      if (text.trim() === '') {
        throw new Error('empty');
      }
      if (text.length > TEXT_LIMIT) {
        throw new Error('too long');
      }
      return adapter.insert({
        conversationId: input.conversationId,
        senderId: input.senderId,
        recipientId: input.recipientId,
        text,
      });
    },

    listen(conversationId, ownerId, onRow) {
      return adapter.listen(conversationId, async (row) => {
        await onRow(row);
        if (row.recipientId === ownerId && row.status === 'stored') {
          await adapter.updateStatus(row.id, 'delivered');
        }
      });
    },

    load(conversationId) {
      return adapter.load(conversationId);
    },

    stop(unlisten) {
      if (typeof unlisten === 'function') unlisten();
    },
  };
}
