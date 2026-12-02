# Reflection

The main integration task was connecting account forms to the existing
registration and JWT authentication API. Keeping one registration handler and one
login handler behind both URL patterns preserves validation, password hashing,
and response behavior. Serving the templates and static assets through FastAPI
also keeps browser requests on the same origin.

The frontend has to follow the API's response shape. Login returns the
account inside `user`, and errors use `error`. Reading these fields correctly
lets the page show the signed-in username and useful failure messages. The
frontend stores the access token and checks it against `/users/me` on page load,
so a saved token alone does not establish an authenticated session. Invalid or
expired tokens are cleared, and logout removes the browser's copy.

Password validation required care because bcrypt's limit is measured in UTF-8
bytes rather than characters. A multibyte password can pass a character-length
check and still exceed 72 bytes. The browser therefore uses `TextEncoder` for the
byte limit while retaining the existing six-character minimum and character
requirements. Login checks presence and byte length without imposing registration
strength rules on an incorrect password; the server can then return the expected
401 credential error.

The test design separates browser validation failures from API failures. Invalid
form values should show feedback without sending a registration request, while
duplicate accounts and wrong credentials should display the server's response.
Positive tests verify persistence, bcrypt hashing, token storage, bearer headers,
reload behavior, and logout. Unique account data, fresh browser contexts, database
cleanup, and response-based waits keep the tests independent and avoid fixed
sleep delays.

