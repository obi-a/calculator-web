# Module 13

- [GitHub repository](https://github.com/obi-a/calculator-web)
- [Docker Hub repository](https://hub.docker.com/r/decodeinvesting/calculator-web/)
- [Reflection](REFLECTION.md)

## Run the application

From this project root, using Bash:

```bash
export JWT_SECRET_KEY="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
docker compose up --build -d web
```

Open:

- <http://localhost:8000/> — calculator and account navigation.
- <http://localhost:8000/register> — registration form.
- <http://localhost:8000/login> — login form.
- <http://localhost:8000/docs> — interactive OpenAPI documentation.
- <http://localhost:8000/redoc> — API documentation.


## Run tests locally

Use Python 3.11+ (3.12 recommended) and Docker Compose. In Bash:

```bash
python -m venv venv
source venv/bin/activate
python -m pip install -r requirements.txt
python -m playwright install --with-deps chromium

docker compose up -d db
# Run once, after PostgreSQL is ready.
docker compose exec db createdb -U postgres fastapi_test_db

export DATABASE_URL="postgresql://postgres:postgres@localhost:5432/fastapi_test_db"
export JWT_SECRET_KEY="local-test-signing-key"
pytest --run-slow
```

Individual suites:

```bash
pytest tests/unit
pytest tests/integration --run-slow
pytest tests/e2e -v
pytest tests/e2e/test_auth.py -v
```

## Manual checks

1. Open `/register` and enter a valid username, email, and password such as
   `SecurePass123`, with matching confirmation. Expect a registration success
   message. Optional names can be left blank.
2. Try a short password, malformed email, or mismatched confirmation. Expect
   feedback before submission. Reusing an account's username or email should show
   the server's duplicate-account error.
3. Open `/login` and enter the registered email and password. Expect a login
   success message and the account name in the navigation.
4. Follow **Continue to calculator** and reload. The account should stay signed in;
   browser developer tools should show a successful `/users/me` request with a
   bearer header. A wrong password should show `Invalid username or password`.
5. Choose **Log out**. The login page should appear and `access_token` should be
   removed from local storage.

JSON authentication endpoints are `POST /register` (201) and `POST /login` (200).
Their existing equivalents, `/users/register` and `/users/login`, are also
supported. GET requests to `/register` and `/login` serve HTML forms. Registration
returns `UserRead`; login returns `{access_token, token_type, user}`. The user UUID
is `user.id` in the login response. `GET /users/me` requires a valid bearer token
and returns the active account. Errors use `{error: "message"}`.

To check the persistent calculation API in `/docs`:

1. Register and log in. Copy `access_token` into **Authorize**, entering only the
   token, and save `user.id`.
2. `POST /calculations` with
   `{"a":10,"b":2,"type":"add","user_id":"YOUR_USER_ID"}` returns 201 and result 12.
3. `GET /calculations` and `GET /calculations/{id}` return the user's saved data.
4. `PUT /calculations/{id}` with
   `{"a":6,"b":7,"type":"multiply","user_id":"YOUR_USER_ID"}` returns result 42.
   PUT requires a complete body.
5. `DELETE /calculations/{id}` returns an empty 204; a subsequent read returns 404.
   A divide calculation with `b` equal to zero returns 400.
