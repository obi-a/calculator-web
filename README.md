# Calculator Web
- [GitHub repository](https://github.com/obi-a/calculator-web)
- [Docker Hub repository](https://hub.docker.com/r/decodeinvesting/calculator-web/)
- [Development and deployment reflection](REFLECTION.md)

## Run the application

Use Python 3.12 and Docker Compose. From this project root, in Bash:

```bash
export JWT_SECRET_KEY="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
docker compose up --build -d web
```

Keep the same `JWT_SECRET_KEY` across restarts to preserve token validity. Tokens
expire after 30 minutes. The Compose stack uses container names
`fastapi_calculator`, `postgres_db`, and `pgadmin`, and ports 8000, 5432, and 5050.
If an earlier checkout's stack is running, stop its conflicting services from
that checkout before starting this one. Preserve its database volumes.

Open:

- <http://localhost:8000/> — home page with login and registration links.
- <http://localhost:8000/register> — registration form.
- <http://localhost:8000/login> — login form.
- <http://localhost:8000/dashboard> — saved calculations; sign in first.
- <http://localhost:8000/docs> — interactive OpenAPI documentation.
- <http://localhost:8000/redoc> — API documentation.

To stop this stack while retaining its data:

```bash
docker compose stop
```

## Use saved calculations

1. Register with a username, email, and password such as `SecurePass123`, plus
   matching confirmation. Names are optional. Log in with the username or email.
2. Follow **My calculations** in the account navigation or **Manage saved
   calculations** on the login page. The dashboard shows only your saved records.
3. Choose an operation, enter two numbers, and select **Save calculation**. The
   history displays the operands, operation, and result. Reload to check persistence.
4. Choose **View** for full details, including the calculation ID. Choose **Edit**
   to change either operand or the operation, then **Save changes**. Reload or
   follow **View saved calculation** to see the stored update.
5. Select **Delete** in the history or **Delete calculation** on its detail page.
   Confirm to permanently delete that record; cancel to keep it. Other records
   remain intact.
6. Choose **Log out** to remove the browser token and return to login.

Both forms validate complete finite numbers, operation types, division by zero,
and finite results before submission. Decimal, negative, and scientific notation
inputs are accepted. API errors appear on the page, and history/detail loading
can be retried. Invalid calculation inputs preserve the session. An invalid or
expired token requires login again. Only `access_token` is stored in local storage;
account data is verified with `/users/me` when loading a page.

## Run tests locally

Tests reset tables. Always set `DATABASE_URL` to the dedicated
`fastapi_test_db`, never the application database `fastapi_db`.

From this project root, in Bash:

```bash
python3 -m venv venv
source venv/bin/activate
python -m pip install -r requirements.txt
python -m playwright install --with-deps chromium

docker compose up -d db
# Run once, after PostgreSQL is healthy; skip if this database already exists.
docker compose exec db createdb -U postgres fastapi_test_db

export DATABASE_URL="postgresql://postgres:postgres@localhost:5432/fastapi_test_db"
export JWT_SECRET_KEY="local-test-signing-key"
pytest --run-slow
```

Individual suites and reports:

```bash
pytest tests/unit --junitxml=test-results/unit.xml
pytest tests/integration --run-slow --junitxml=test-results/integration.xml
pytest tests/e2e --junitxml=test-results/e2e.xml
pytest tests/e2e/test_calculations.py -v
```

## API contracts

`GET /register` and `GET /login` serve HTML. `POST /register` (201) and
`POST /login` (200) provide JSON authentication, also available through
`/users/register` and `/users/login`. Login accepts `{username, password}`;
`username` can contain an email. It returns `{access_token, token_type, user}`,
with the account UUID at `user.id`. `GET /users/me` returns the active account.

All persistent calculation requests require `Authorization: Bearer <access_token>`.
The dashboard's HTML routes serve empty page shells; records are loaded through
the authenticated API.

| Operation | Endpoint | Success |
| --- | --- | --- |
| Browse | `GET /calculations` | 200, current user's records |
| Read | `GET /calculations/{id}` | 200, one record |
| Edit | `PUT /calculations/{id}` | 200, updated record |
| Add | `POST /calculations` | 201, created record |
| Delete | `DELETE /calculations/{id}` | 204, empty body |

POST and PUT require a complete body, for example:

```json
{"a": 10, "b": 2, "type": "add", "user_id": "YOUR_USER_UUID"}
```

The supported types are `add`, `subtract`, `multiply`, and `divide`. Responses add
`id` and the computed `result`. PUT replaces all editable fields. DELETE has no
JSON response. Other users' records return 404; a mismatched `user_id` returns
403. Errors use `{"error": "message"}`: validation is 400 and invalid/missing
credentials are 401. The public `/add`, `/subtract`, `/multiply`, and `/divide`
endpoints remain available.
