See the Clerk test users in /app/memory/test_credentials.md. Tickets/tokens: `bash /tmp/runaz.sh /tmp/tok.py admin` (or officer) writes /tmp/token_admin (bearer JWT, 1 hour) and /tmp/clerk_ticket_admin (single-use sign-in ticket).
In the browser: open /sign-in, wait for window.Clerk.loaded, then
`const si = await window.Clerk.client.signIn.create({strategy:'ticket', ticket}); await window.Clerk.setActive({session: si.createdSessionId})`.
Never print secret keys. Headless sign-up is blocked by bot protection: expected.
