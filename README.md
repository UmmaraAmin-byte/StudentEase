# ExamReady AI

An academic preparation platform. The finished product will read a student's course material, estimate what they know with a trained model, and let an agent plan their exam preparation. The repository is named StudentEase.

**Status: Phase 2 of 8.** Working now: accounts, courses, the exam dashboard, document upload, text recognition, correction and search inside a course. There is no trained model or agent yet. See [requirements status](docs/requirements-status.md).

## Run with Docker

```sh
cp .env.example .env      # then fill in the four empty values at the top
docker compose up --build
```

Open http://localhost:8080. The first build downloads about 1 GB, including LibreOffice and the search model.

Two parts are optional and set in `.env`:

- **Handwriting:** set `GEMINI_API_KEY`. Pages are sent to Google only for students who allow it in their profile. Without a key, basic text recognition is used and the page is marked for checking.
- **Virus scanning:** set `CLAMAV_HOST=clamav` and start with `docker compose --profile scan up`. While the scanner is on but not answering, uploads are refused.

## Develop

You need Python 3.12 or later with [uv](https://docs.astral.sh/uv/), and Node 22.

```sh
docker compose up -d db redis s3

cd backend
cp .env.example .env      # use APP_DB_PASSWORD and S3_SECRET_KEY from the main .env file
uv sync
uv run python fetch_models.py   # once, 130 MB
uv run alembic upgrade head
uv run uvicorn app.main:app --reload

# in a second terminal, in backend. It reads the uploaded files and needs LibreOffice installed.
uv run celery -A app.workers.tasks worker --concurrency 2

cd ../frontend            # in a third terminal
npm install
npm run dev               # http://localhost:5173
```

The worker does not run on Windows itself. Use WSL, or keep to Docker there.

The API documentation is then at http://localhost:8000/api/v1/docs.

After changing an endpoint, run `infra/api-types.sh` so the web app's types match.

## Test

```sh
cd backend
export TEST_DATABASE_URL=postgresql+psycopg://examready:YOUR_APP_DB_PASSWORD@127.0.0.1:5432/examready_test
export S3_ACCESS_KEY=examready S3_SECRET_KEY=YOUR_S3_SECRET_KEY
uv run pytest             # wipes the examready_test database only. Needs LibreOffice.
uv run ruff check . && uv run mypy

cd ../frontend
npm run lint && npm test
npx playwright install chromium   # once
npm run e2e               # needs the API on port 8000 and the worker
```

## Layout

| Folder | Holds |
| --- | --- |
| `backend/app/api` | Routes. They check the login, validate input and call one service. |
| `backend/app/services` | Business rules |
| `backend/app/db` | Tables and sessions |
| `backend/app/platform` | Tokens, rate limits, file storage, virus scanner, LLM |
| `backend/app/ingestion` | File checks, ZIP unpacking, reading, passages, search vectors |
| `backend/app/workers` | Background jobs |
| `backend/migrations` | Database changes |
| `frontend/src/features` | One folder per part of the web app |
| `frontend/e2e` | Browser tests |
| `infra` | Setup scripts |

## How a document is read

1. The API checks each file by its content, stores it privately and queues a job.
2. The worker reads it in a separate process that has no passwords or keys, a memory limit and a time limit. That process can still reach the network, so run the worker on a restricted network in production.
3. Word and PowerPoint files become PDFs first. Pages with no text go through text recognition (PP-OCR).
4. Each page is cut into passages. A passage belongs to one page, so a search result can always name its source.
5. Search combines meaning (bge-small-en-v1.5 vectors) and words (PostgreSQL full text).

Text inside a document is treated as material only. It is never followed as an instruction.

## Privacy between students

Every query names its owner, and PostgreSQL row-level security repeats the check. A new student-owned table needs a policy like the ones in the first migration. `backend/tests/test_isolation.py` fails if a new endpoint with an ID is not tested against a second student.
