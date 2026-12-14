# Reflection

As I added user profiles, email confirmation, and password recovery, I found that
the account code needed more structure. The user model was handling database
queries, password hashing, tokens, and login responses. I moved those workflows
into account services and split the routes into smaller files.

I changed browser login to use an HttpOnly cookie so JavaScript would no longer
need to store the login token in local storage. This also meant adding CSRF checks
to browser requests. API clients can still use bearer tokens. I kept basic
arithmetic public because it only returns a result. Saving and managing history
requires a verified account, and users can only access their own records.

I made email confirmation and reset links expire and work only once. Sending a new link replaces the old
one, and changing a password invalidates existing sessions. For email changes,
the current address stays active until the user confirms the new address. This
helps avoid locking someone out because they entered the wrong email.

I use Mailpit to check emails locally. using Mailpit I can open the email and follow the confirmation
and reset links while testing without sending messages to real inboxes. Emails
are sent after the database changes are saved. One limitation is that these tasks
run inside the FastAPI process, so a restart can lose pending emails. Adding a
persistent job queue would be a good next step.

I also moved database changes to Alembic migrations. Existing accounts and saved
calculations needed to survive the update, so recreating the tables was not an
option. I added a check for the old schema and tested the upgrade with existing
records. The tests use a separate database so they do not clear application data.

During browser testing, registration returned a 403 error and the dashboard kept
switching between the dashboard and login pages until I refreshed. The server
logs showed that the browser's origin was correct, but the CSRF header was
missing. Older cached JavaScript reproduced that error. Older dashboard code also
looked for a token in local storage, while the server was already using cookies.
The browser thought I was logged out, but the server thought I was logged in,
which caused the redirect loop.

My first fix only changed the URL of the main JavaScript file. That was not enough
because imported files could still come from the cache. I changed all the scripts
to load from the same versioned folder. Requests for an old service worker also
suggested it could be serving stale files, so I added a replacement that
unregisters it without deleting stored data. I also kept the login and registration
buttons disabled until their form handlers were ready.

The new tests reproduced those problems before the fix and passed afterward.
The browser and account/security test run passed 139 tests, with four additional
checks each in Firefox and WebKit. I also tested slow script loading and checked
that retiring the service worker preserved cached data. Working forms in a fresh
browser were not enough; I needed to test what happened with older browser state
as well.

I updated Docker and CI to include the migrations, email service, tests, and image
checks. The biggest lesson from this work was to test the whole flow: filling out
the form, receiving the email, following the link, and signing in again. API tests
helped, but using the app in the browser exposed problems I would otherwise have
missed.
