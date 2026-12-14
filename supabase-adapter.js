import { createClient } from 'https://esm.sh/@supabase/supabase-js@2';

function fromRow(row) {
  return {
    id: row.id,
    conversationId: row.conversation_id,
    senderId: row.sender_id,
    recipientId: row.recipient_id,
    text: row.text,
    time: row.created_at,
    status: row.status,
  };
}

export function createSupabaseAdapter(config) {
  const client = createClient(config.url, config.anonKey);

  return {
    async insert(fields) {
      const { data, error } = await client
        .from('messages')
        .insert({
          conversation_id: fields.conversationId,
          sender_id: fields.senderId,
          recipient_id: fields.recipientId,
          text: fields.text,
          status: 'stored',
        })
        .select()
        .single();
      if (error) throw error;
      return fromRow(data);
    },

    async updateStatus(id, status) {
      if (status !== 'delivered') throw new Error('status');
      const { data, error } = await client
        .from('messages')
        .update({ status })
        .eq('id', id)
        .select()
        .single();
      if (error) throw error;
      return fromRow(data);
    },

    async load(conversationId) {
      const { data, error } = await client
        .from('messages')
        .select('*')
        .eq('conversation_id', conversationId)
        .order('created_at', { ascending: true });
      if (error) throw error;
      return data.map(fromRow);
    },

    listen(conversationId, onRow) {
      const channel = client
        .channel(`messages-${conversationId}-${Math.random().toString(36).slice(2)}`)
        .on(
          'postgres_changes',
          {
            event: '*',
            schema: 'public',
            table: 'messages',
            filter: `conversation_id=eq.${conversationId}`,
          },
          (payload) => {
            if (payload.new) onRow(fromRow(payload.new));
          },
        )
        .subscribe();
      return () => {
        client.removeChannel(channel);
      };
    },
  };
}
