# ExamReady AI

An academic preparation platform. The finished product will read a student's course material, estimate what they know with a trained model, and let an agent plan their exam preparation. The repository is named StudentEase.

**Status: Phase 1 of 8.** Working now: accounts, semesters, courses, exam settings and the exam dashboard. There is no document processing, machine learning or agent yet. See [requirements status](docs/requirements-status.md).

## Run with Docker

```sh
cp .env.example .env      # then fill in the three empty values
docker compose up --build
```

Open http://localhost:8080.

## Develop

You need Python 3.12 or later with [uv](https://docs.astral.sh/uv/), and Node 22.

```sh
docker compose up -d db redis

cd backend
cp .env.example .env      # use the APP_DB_PASSWORD from the main .env file
uv sync
uv run alembic upgrade head
uv run uvicorn app.main:app --reload

cd ../frontend            # in a second terminal
npm install
npm run dev               # http://localhost:5173
```

The API documentation is then at http://localhost:8000/api/v1/docs.

After changing an endpoint, run `infra/api-types.sh` so the web app's types match.

## Test

```sh
cd backend
export TEST_DATABASE_URL=postgresql+psycopg://examready:YOUR_APP_DB_PASSWORD@127.0.0.1:5432/examready_test
uv run pytest             # wipes the examready_test database only
uv run ruff check . && uv run mypy

cd ../frontend
npm run lint && npm test
npx playwright install chromium   # once
npm run e2e               # needs the API running on port 8000
```

## Layout

| Folder | Holds |
| --- | --- |
| `backend/app/api` | Routes. They check the login, validate input and call one service. |
| `backend/app/services` | Business rules |
| `backend/app/db` | Tables and sessions |
| `backend/app/platform` | Tokens, password hashing, rate limits |
| `backend/migrations` | Database changes |
| `frontend/src/features` | One folder per part of the web app |
| `frontend/e2e` | Browser tests |
| `infra` | Setup scripts |

## Privacy between students

Every query names its owner, and PostgreSQL row-level security repeats the check. A new student-owned table needs a policy like the ones in the first migration. `backend/tests/test_isolation.py` fails if a new endpoint with an ID is not tested against a second student.
