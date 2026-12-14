# Furrindr messaging demo

Two owners, one conversation. Each column is one phone. The screen talks only to its gateway.

## Tests

From this folder:

```text
node --test
```

The tests use the in-memory stand-in and a clock you can move forward. They cover an empty send, a send over 1,000 characters, a row that becomes stored only after the insert is accepted, a row that becomes delivered after the other screen draws it, a blocked send that shows not delivered at 10 seconds, and a send that tries to carry an email or a location.

## Open the page

Serve this folder over HTTP so the modules load. From this folder:

```text
npx --yes serve .
```

Alex is the left column. Riley is the right column. A message typed on one side shows on the other. With no `config.js`, both columns share an in-memory stand-in, so a second browser window has its own empty store.

## Supabase

1. Create a free project and run `schema.sql` in the SQL editor.
2. Copy `config.example.js` to `config.js`.
3. Set `url` to the project URL and `anonKey` to the anon key.

`config.js` is gitignored. There is no field for a service role key. Do not put one in the page.

With those two values set, each column opens its own client. Two browser windows of this page are the two phones, and a reload still shows the stored rows. The policy in `schema.sql` is a demo. It lets the anon key read and write every message. It is too wide for real owners.

Wake the project before a timing run. The free project pauses after a week idle.

## The 2-second count

`node --test` does not call the network. When the project is awake, send 20 short texts from one window and count how many are drawn on the other window within 2 seconds. 19 of 20 is the target. Count a separate 20 by reloading and reading the thread, and keep that count apart from the live one. To see not delivered, point `url` at a host that will not answer and send once. The sender should show not delivered within 10 seconds. Do not pause the project to cause that failure.
