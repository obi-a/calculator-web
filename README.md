# Calculator Web

A web-based calculator powered by FastAPI with PostgreSQL-backed calculation history, browser sessions, user profiles, email confirmation, and password recovery. Accounts and saved calculations use UUIDs.

- [GitHub repository](https://github.com/obi-a/calculator-web)
- [Docker Hub repository](https://hub.docker.com/r/decodeinvesting/calculator-web/)
- [Reflection](REFLECTION.md)

## New features and improvements
- **User profiles:** Update your username, email, first name, and last name.
- **Password changes:** Change your password by confirming your current password.
- **Email confirmation:** Verify your email address and request a new confirmation link when needed.
- **Email changes:** Keep your current email active until the new address is confirmed.
- **Password recovery:** Reset a forgotten password using an expiring, single-use email link.
- **Account notifications:** Receive email alerts about password and email changes.
- **Browser sessions:** Automatic sign-in after registration, with sessions stored in HttpOnly cookies.
- **Session protection:** Password changes, password resets, and confirmed email changes invalidate existing sessions.
- **Verified account access:** Email confirmation is required to create and manage saved calculations.
- **Security improvements:** Argon2 password hashing, CSRF protection, request throttling, and stronger input validation.
- **Database migrations:** Alembic manages schema upgrades while preserving existing accounts and calculations.
- **Local email testing:** Mailpit captures confirmation, recovery, and notification emails during development.
- **Expanded test coverage:** Unit and integration tests, plus end-to-end tests in Chromium, Firefox, and WebKit.

## Run with Docker Compose

Install Docker with Compose. Python 3.12 is needed for the host development/test workflow.

```bash
cp .env.example .env
python3 -c 'import secrets; print(secrets.token_urlsafe(32))'
```

Paste the generated value into `JWT_SECRET_KEY` in `.env`. Keep that file private:
it is excluded from Git and the Docker image. Keep the same key across restarts.
The application rejects missing signing keys and keys shorter than 32 bytes.

For a **new database**:

```bash
docker compose up --build -d web
```

Compose starts PostgreSQL and Mailpit, applies Alembic migrations through a one-shot
service, then starts the web application. If you already have data from the earlier
version, follow **Upgrade an existing database** before starting the new web service.

Open:

| Address | Purpose |
| --- | --- |
| http://localhost:8000/ | Home |
| http://localhost:8000/register | Create account |
| http://localhost:8000/login | Sign in with username or email |
| http://localhost:8000/dashboard | Saved calculations |
| http://localhost:8000/profile | Account details and password changes |
| http://localhost:8000/forgot-password | Request password recovery |
| http://localhost:8025/ | Captured development emails |
| http://localhost:8000/docs | Interactive API documentation |
| http://localhost:8000/redoc | API reference |

Use `localhost` consistently. Browser mutation requests must match `APP_ORIGIN`.
If you change the hostname or port, update that setting too.

```bash
docker compose logs web migrate mailpit
docker compose stop
```

Stopping preserves database volumes. The optional pgAdmin service is available with
`docker compose --profile admin up -d pgadmin` at http://localhost:5050/.
Set `PGADMIN_PASSWORD` before using it.

## Account workflows

1. Register with a unique username, email, and a 15–128-character password.
   Spaces and Unicode are allowed; first and last names are optional.
2. Registration signs you in and opens the dashboard immediately. Before email
   confirmation, the dashboard provides profile, email-correction, and resend
   controls; saved calculations remain locked.
3. Open Mailpit, select **Confirm your email**, follow the link, and press
   **Confirm email**. Opening a link alone does not consume it.
4. Use the calculator to create, browse, view, edit, and delete your records.
   Other users' records are inaccessible.
5. Open **Profile** to update names or username. Username and email changes
   require the current password.
6. An email change stays pending until confirmed at the new address. The current
   address remains the login/recovery address meanwhile. Confirmation signs out
   all sessions. To cancel a pending change, save the current email again with
   the current password.
7. Change a password from the profile using the current password. All sessions
   and outstanding account links are invalidated; sign in with the new password.
8. If the password is forgotten, use **Forgot password**, open the reset email,
   and choose a new password. Recovery also confirms that email, cancels pending
   account changes, and invalidates sessions and outstanding links. Sign in normally.

Confirmation links last 24 hours; password-reset links last 30 minutes. Each link
can be used once, and a resend replaces the previous link for that action.
Expired, replaced, and invalid links provide a way to request another.
Confirmation resends show a cooldown countdown when the per-address minute/hour
limit is reached. Already confirmed accounts display their current status and
unlock the dashboard instead of promising another email.

## Local email and SMTP configuration

Development uses [Mailpit](https://mailpit.axllent.org/docs/install/docker/).
It captures mail locally for inspection, rather than delivering it to real inboxes.
SMTP is `mailpit:1025` inside Compose, or `localhost:1025` from host Python.
The inbox and REST API are at http://localhost:8025/.

Email is composed with Python's `EmailMessage` and sent with `smtplib`. Production
uses the same module with real email provider's SMTP settings:

| Setting | Development default / purpose |
| --- | --- |
| `APP_ENV` | `development`; use `production` for deployed environments |
| `APP_ORIGIN` | `http://localhost:8000`; canonical origin for CSRF checks and email links |
| `SESSION_COOKIE_SECURE` | `false` locally; must be `true` in production |
| `JWT_SECRET_KEY` | Required, private signing secret of at least 32 random bytes |
| `DATABASE_URL` | Host PostgreSQL URL; Compose uses its internal `db` service |
| `SMTP_HOST`, `SMTP_PORT` | SMTP server; Compose defaults to Mailpit on 1025 |
| `SMTP_SECURITY` | `none` locally; `starttls` or `ssl` in production |
| `SMTP_USERNAME`, `SMTP_PASSWORD` | Provider credentials |
| `SMTP_TIMEOUT` | 5 seconds by default |
| `MAIL_FROM` | Sender address; use a verified sender with your production provider |
| `RATE_LIMIT_STORAGE_URL` | `memory://` for the default single application worker |
| `AUTH_RATE_LIMIT` | `5/minute` per IP for authentication mutations |
| `EMAIL_MINUTE_LIMIT`, `EMAIL_HOUR_LIMIT` | `1/minute` and `5/hour` per recipient |


Email tasks run after the database transaction commits. SMTP failures are logged
without recipients, credentials, or tokens. Delivery is best effort: email tasks run inside the FastAPI process. A persistent queue RQ + Redis is a possible next extension. There is no automatic forwarding or relaying configured in Mailpit.

## Development

Create `.env` and set the signing key as described above. Start the supporting services:

```bash
docker compose up -d db mailpit
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
export SMTP_HOST=localhost
export DATABASE_URL=postgresql://postgres:postgres@localhost:5432/fastapi_db
alembic upgrade head
uvicorn main:app --reload
```

For an existing database, use the steps below.

## Migrations

Schema changes are explicit. Web startup does not create or alter tables.

### Upgrade an existing database
From an older version of the calculator-Web database with the `users` and `calculations` tables:

```bash
docker compose build migrate
docker compose run --rm migrate python -m app.check_legacy_schema
docker compose run --rm migrate alembic stamp 0001_baseline # one time setup
docker compose run --rm migrate alembic upgrade head
docker compose up --build -d web
```

The read-only schema check validates columns, types, nullability, primary keys,
uniqueness, and the calculation ownership foreign key/index. If it fails, inspect
and reconcile the schema before stamping. **Stamping records a revision; it does
not apply the baseline migration.** Only stamp after the check succeeds.

When running python locally, run the same module and Alembic commands with `DATABASE_URL`
pointing at the intended database. An already versioned database only needs
`alembic upgrade head`.

The additive migration preserves UUIDs, password hashes, records, and verification
flags. Existing bcrypt passwords work and are upgraded after successful sign-in.
Older JWTs lack a credential version and require a new sign-in. Existing unverified
accounts receive the confirmation prompt; a valid recovery reset also verifies
ownership of their current address.

### Inspect or create migrations

```bash
alembic current
alembic upgrade head
alembic check
alembic revision --autogenerate -m "describe the schema change"
```

Review generated migrations before applying them. Downgrading to
`0001_baseline` removes pending email, credential-version, and action-token state;
it preserves original accounts/calculations. Downgrading to `base` drops the
original tables and is intended only for disposable databases.

## Run tests locally
With the virtual environment activated and PostgreSQL/Mailpit running:

```bash
python -m playwright install --with-deps chromium
# Run once; skip if this dedicated database already exists.
docker compose exec db createdb -U postgres fastapi_test_db

export DATABASE_URL=postgresql://postgres:postgres@localhost:5432/fastapi_test_db
export APP_ORIGIN=http://testserver
export SMTP_HOST=localhost
pytest --run-slow --junitxml=test-results/all.xml
```

Fixtures migrate the test database, isolate records between tests, and start a
temporary web server with its own origin for Playwright. Test email recipients are
unique, and browser tests retrieve captured messages through the Mailpit API.
Normal test runs raise throttling limits; dedicated tests exercise the real rules.

```bash
pytest tests/unit --junitxml=test-results/unit.xml
pytest tests/integration --run-slow --junitxml=test-results/integration.xml
pytest tests/e2e --junitxml=test-results/e2e.xml
```

To run the browser suite in Firefox or WebKit, install those browsers and select
the engine explicitly:

```bash
python -m playwright install --with-deps firefox webkit
pytest tests/e2e --browser-engine firefox --junitxml=test-results/e2e-firefox.xml
pytest tests/e2e --browser-engine webkit --junitxml=test-results/e2e-webkit.xml
```

Coverage reports appear in the terminal and `htmlcov/`; browser evidence and JUnit
reports appear in `test-results/`. Migration tests use a temporary schema in the
test database to verify that populated legacy data survives upgrade/downgrade.

## API and security contracts

Browser `POST /register` and `POST /login` accept JSON and return `UserRead`, setting
an HttpOnly cookie. They no longer return a JWT in JSON. Browser writes include
`X-CSRF-Protection: 1` and must originate from `APP_ORIGIN`.

API clients use `POST /users/register` (201, user response) and
`POST /users/login` (200, `{access_token, token_type, user}`). Login accepts
`{username, password}`; the identifier can be username or email. API registration
also sends confirmation. Supply `Authorization: Bearer <access_token>` for protected
requests. An explicit invalid Authorization header never falls back to cookies.

| Method and endpoint | Body / success |
| --- | --- |
| `GET /users/me` | 200, account without secrets |
| `PATCH /users/me` | Changed profile fields; `current_password` for username/email changes; 200 |
| `POST /users/me/password` | `{current_password, new_password}`; 204 |
| `POST /users/me/verification` | 202 with account status and cooldown when queued; 200 if already confirmed; 429 with `Retry-After` when throttled |
| `POST /users/verify-email` | `{token}`; 204 |
| `POST /users/confirm-email-change` | `{token}`; 204, sessions invalidated |
| `POST /users/forgot-password` | `{email}`; generic 202 whether the account exists or is throttled per address |
| `POST /users/reset-password` | `{token, new_password}`; 204, sessions invalidated |
| `POST /logout` | 204, clear browser cookie |

Email domains are normalized; local parts and usernames keep their case-sensitive
comparison policy across registration, login, updates, and recovery.
An email-like username cannot overlap another account's email login, including
equivalent domain spellings. These checks also apply to profile and email changes.

`UserRead` adds `pending_email`. Passwords, hashes, and credential versions never
appear in account responses. HTTP 204 responses have no JSON body.

JWTs expire after 30 minutes and include a credential version checked against the
database. Password changes, resets, and confirmed email changes invalidate all
existing sessions immediately. Ordinary logout clears the browser cookie; a
copied bearer JWT remains valid until expiry or a credential-version change.

Confirmation, recovery, and email-change tokens have separate purposes, hashed
storage, expiration, and transactional single-use consumption. They appear in
link fragments and are removed from the address bar before submission. They do
not appear in server access-log URLs. Email content is plain text; user-controlled
UI text uses safe text rendering.

Errors use `{"error": "message"}`: 400 for invalid input/current passwords/action
links, 401 for invalid authentication, 403 for CSRF or unverified access, 404 for
missing/foreign calculations, and 429 for IP throttling with `Retry-After`.
Validation messages omit submitted values. The OpenAPI schemas reflect these
contracts.

### Saved calculations

All persistent calculation endpoints require an active, verified account.

| Method and endpoint | Success |
| --- | --- |
| `GET /calculations` | 200, current account's records |
| `GET /calculations/{id}` | 200, owned record |
| `POST /calculations` | 201, created record |
| `PUT /calculations/{id}` | 200, replaced editable fields |
| `DELETE /calculations/{id}` | 204 |

POST/PUT require a complete body:

```json
{"a": 10, "b": 2, "type": "add", "user_id": "YOUR_USER_UUID"}
```

Supported operations are `add`, `subtract`, `multiply`, and `divide`. Responses add
`id` and computed `result`. Ownership mismatches return 403; foreign records
return 404. Finite numbers/results and division-by-zero checks run on both client
and server. Public arithmetic endpoints are available without an account.

## CI and Docker Hub

GitHub Actions runs unit, integration, and Playwright suites against PostgreSQL
and Mailpit. Unit and integration tests run once; the full browser suite runs in
separate Chromium, Firefox, and WebKit jobs, each with its own supporting services
and test artifacts. Image building, smoke testing, and Trivy scanning wait for all
test jobs to pass. Migrations are checked before the unit and integration tests.
Only successful pushes to `main` can publish `latest` and commit-SHA tags to
[Docker Hub](https://hub.docker.com/r/decodeinvesting/calculator-web/).

Configure repository secrets `DOCKERHUB_USERNAME` and `DOCKERHUB_TOKEN` and any
required approvals on the `production` GitHub environment. CI uses a test-only
signing secret, never a deployment secret.

To use a published image, provide production environment settings, run
`alembic upgrade head` from the image as a deployment step, then run its default
Uvicorn command. Adopt an existing unversioned schema before upgrading it.

## Troubleshooting

- **Missing/short signing secret:** set `JWT_SECRET_KEY` in the environment or private `.env`.
- **CSRF rejection:** use the exact configured hostname/port and reload the page.
  Older tabs may still have the previous JavaScript loaded; on macOS, use
  Command-Shift-R to reload it. Server logs report the received/expected origin
  and whether the `X-CSRF-Protection` header was valid, without logging credentials.
- **Dashboard/login loop after an upgrade:** reload once to load the current page.
  Scripts and their imports share a versioned asset path, so old cached modules
  cannot mix with the current login flow. `/sw.js` replaces and unregisters a
  leftover service worker without clearing stored data or reloading open tabs.
- **No email:** inspect Mailpit and `docker compose logs web mailpit`; wait for the
  resend cooldown. Host Python uses `SMTP_HOST=localhost`, Compose uses `mailpit`.
- **Expired/reused link:** request another. Resending invalidates the earlier link.
- **Database tables already exist during migration:** follow the legacy adoption
  procedure; do not delete application data to bypass it.
- **Port conflict:** stop the conflicting service without deleting its volumes,
  or update Compose ports and `APP_ORIGIN` together.
- **401 after an upgrade:** sign in again; pre-upgrade JWTs are intentionally rejected.
