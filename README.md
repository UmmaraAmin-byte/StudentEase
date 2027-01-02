# ExamReady AI

An academic preparation platform. It reads a student's course material, estimates what they know with a trained model, and lets agents plan their exam preparation. The repository is named StudentEase.

**Status: all 8 phases are built.** It has: accounts, courses, the exam dashboard, document upload, text recognition, correction, search, a topic map of each course, an assistant that answers with sources, practice quizzes that adapt, timed mock exams with marks and feedback, a trained model that estimates what a student knows about each topic, and six agents that make and update a study plan which the student approves. See [requirements status](docs/requirements-status.md).

## Run with Docker

```sh
cp .env.example .env      # then fill in the four empty values at the top
docker compose up --build
```

Open http://localhost:8080. The first build downloads about 1 GB, including LibreOffice and the search model.

To look around with sample data, add a demo student with a month of work in three courses:

```sh
docker compose exec api python -m app.demo load     # prints the login. It takes about half a minute.
docker compose exec api python -m app.demo reset    # starts the demo student again, with dates from today
docker compose exec api python -m app.demo remove
```

To see the app with many users, add 500 invented students in four programmes and eight semesters, with courses, marks, files, tests and estimates:

```sh
docker compose exec api python -m app.demo.students load --count 500   # takes a few minutes and goes on where it stopped
docker compose exec api python -m app.demo.students remove
```

The demo student and administrators then get a **Students** page, which lists them and opens any of them. They are labelled as invented, and count neither as students of the app nor as data for training.

Neither needs an AI key or touches another account. The questions and answers were written for this project, not by the AI.

Two parts are optional and set in `.env`:

- **AI features:** set `GEMINI_API_KEY`. A free key from [Google AI Studio](https://aistudio.google.com/apikey) works. It builds the topic map, answers questions, writes and marks practice tests, leads the agents, and reads handwriting, only for students who allow it in their profile. With a free key, Google may use what is sent and people there may read it, so do not use it for confidential files. Without a key, students can still add topics by hand, and handwriting gets basic text recognition.
- **Virus scanning:** set `CLAMAV_HOST=clamav` and start with `docker compose --profile scan up`. While the scanner is on but not answering, uploads are refused.

## Use it on an Android phone

The app in `android` shows ExamReady from your server. See [its README](android/README.md) for how to install it, connect it and build it.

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
uv run celery -A app.workers.tasks worker --beat --concurrency 2

# in a third terminal, in ml. It predicts what a student knows.
uv run uvicorn service.app:app --port 8100

cd ../frontend            # in a fourth terminal
npm install
npm run dev               # http://localhost:5173
```

The worker does not run on Windows itself. Use WSL, or keep to Docker there.

The API documentation is then at http://localhost:8000/api/v1/docs.

After changing an endpoint, run `infra/api-types.sh` so the web app's types match.

## Back up and restore

```sh
infra/backup.sh                    # writes backups/DATE with the database and all files
infra/restore.sh backups/DATE      # replaces everything with that backup
```

Run the first one every day, for example with cron: `0 2 * * * /path/to/StudentEase/infra/backup.sh`. Copy the folder to another computer too. It holds private documents, so protect it like the server. Backups older than 14 days are deleted. If you restore one, accounts deleted since then come back and must be deleted again.

## Put it on a server

You need a server with Ubuntu or Debian, 8 GB of memory, 30 GB of disk and [Docker](https://docs.docker.com/engine/install/), and a domain whose DNS record points to it. Ports 80 and 443 must be open.

```sh
git clone https://github.com/UmmaraAmin-byte/StudentEase && cd StudentEase
infra/server.sh install     # asks three questions, starts everything with HTTPS, plans daily backups
infra/server.sh update      # later: backs up, gets the newest version and starts it
```

Students can get such a server from Microsoft without a bank card, for as long as the $100 of [Azure for Students](https://azure.microsoft.com/free/students/) lasts. This makes the server and installs everything. Run it in [Azure Cloud Shell](https://shell.azure.com) with Bash:

```sh
curl -fsSLO https://raw.githubusercontent.com/UmmaraAmin-byte/StudentEase/main/infra/azure.sh && bash azure.sh
```

`bash azure.sh stop` turns the server off to save credit, and `bash azure.sh start` turns it on again.

For a demonstration, a Windows computer with Docker can do without a server and without a domain: double-click `infra\online.cmd`. The first time, it asks you to sign in to a free [Cloudflare](https://dash.cloudflare.com/sign-up) account. It then shows an address that works on any phone while the computer is on, and that stays the same. `infra\online.cmd off` closes it. One upload can be 100 MB at most this way, and the network must let UDP port 7844 out.

Without any computer of your own, a demonstration can run for free on Streamlit and Neon. See [cloud](cloud/README.md).

Then follow the [launch list](docs/launch.md): email, payments, the AI key and the first administrator.

## Test

The [test report](docs/testing.md) shows what was tested, the results, and what was not tested.

```sh
cd backend
export TEST_DATABASE_URL=postgresql+psycopg://examready:YOUR_APP_DB_PASSWORD@127.0.0.1:5432/examready_test
export S3_ACCESS_KEY=examready S3_SECRET_KEY=YOUR_S3_SECRET_KEY
uv run pytest             # wipes the examready_test database only. Needs LibreOffice.
uv run ruff check . && uv run mypy

cd ../ml && uv run pytest

cd ../frontend
npm run lint && npm test
npx playwright install chromium   # once
# needs the prediction service, and the API on port 8000 and the worker, both started with
# GEMINI_URL=http://127.0.0.1:4180 GEMINI_API_KEY=stand-in REGISTER_ATTEMPTS_PER_WINDOW=200 GEMINI_REQUESTS_PER_MINUTE=0 GEMINI_REQUESTS_PER_DAY=0 PRICE_PKR=500
# SAFEPAY_URL=http://127.0.0.1:4181 SAFEPAY_API_KEY=stand-in SAFEPAY_SECRET_KEY=stand-in PUBLIC_URL=http://localhost:4173
(cd ../backend && uv run python -m app.demo reset)
npm run e2e
```

## Layout

| Folder | Holds |
| --- | --- |
| `backend/app/api` | Routes. They check the login, validate input and call one service. |
| `backend/app/services` | Business rules |
| `backend/app/db` | Tables and sessions |
| `backend/app/platform` | Tokens, rate limits, file storage, virus scanner, LLM |
| `backend/app/ingestion` | File checks, ZIP unpacking, reading, passages, search vectors |
| `backend/app/agents` | The agents: what the AI may propose, and what the code allows |
| `backend/evaluation` | Measures how well the AI decides. Needs a key. |
| `backend/app/workers` | Background jobs |
| `backend/migrations` | Database changes |
| `ml` | The prediction model: training, reports and its own small service. See [its README](ml/README.md). |
| `frontend/src/features` | One folder per part of the web app |
| `frontend/e2e` | Browser tests |
| `frontend/e2e-android` | Tests of the Android app on an emulator |
| `android` | The Android app |
| `infra` | Setup scripts |
| `site` | The download page for students. GitHub Pages shows it. |

## How a document is read

1. The API checks each file by its content, stores it privately and queues a job.
2. A worker of its own (`reader` in Docker) takes one file after another, so that topic maps, tests and agents never wait behind a pile of uploads. On a server with many students and memory to spare, set `FILE_READERS=2`. It reads the file in a separate process that has no passwords or keys, a memory limit and a time limit. That process can still reach the network, so run the worker on a restricted network in production.
3. Word and PowerPoint files become PDFs first. Pages with no text go through text recognition (PP-OCR).
4. Each page is cut into passages. A passage belongs to one page, so a search result can always name its source.
5. Search combines meaning (bge-small-en-v1.5 vectors) and words (PostgreSQL full text).

## How the topic map is built

1. Topics come from the syllabus. Without one, they come from the headings of the other documents.
2. For each topic, search finds the best passages, and Gemini says which of them explain it, whether any disagree, and which topics come first.
3. The code checks every answer. A quote that is not in the passage is dropped, and a link that would make a circle is refused.
4. Missing material is counted from the stored passages, so deleting a lecture shows the gap at once.

The student's own changes are kept when the map is built again. A map of 30 topics takes about 8 requests.

Text inside a document is treated as material only. It is never followed as an instruction.

## How tests work

- **Questions** are written by Gemini from the passages of a topic. The code refuses a question whose quote is not in its passage or whose form is wrong. A question is asked once. Unused ones are kept for the next test.
- **Quizzes** adapt by topic: one level up after a right answer, one down after a wrong one.
- **Exams** end at a deadline that the server sets. The worker ends them on time even if the browser is closed, and a late answer is refused.
- **Marks** for questions with a key need no AI. Written answers are estimated point by point, and a point counts only with the student's own words as evidence.

A quiz of 10 questions takes 2 or 3 AI requests to prepare. Marking takes one request for every 4 written answers.

## How mastery is estimated

After each test the worker sends the results of the course, without the student's ID, to the prediction service. It returns the chance of answering a medium question on each topic right, with a range. With fewer than 5 answers on a topic, the app says so and shows no number. Students can allow the model to learn from their answers. It then trains again by itself, and a new version is used only if it is better for students it has not seen. A second model predicts the final exam from the marks so far. If the service is down, the last estimate stays with its date and the job tries again.

An answer counts if it has a key, or if it was marked by AI with high confidence. A question that was never opened does not count.

## How the study plan is made

The AI never chooses the days. `services/planning.py` does, by fixed rules:

1. Each topic gets a priority: its share of the exam, times how far the estimate is below the target. A topic without enough answers counts as unknown.
2. More work goes to the topics with the highest priority. What another topic builds on comes first.
3. Revision follows after 1, 3, 7 and 14 days. The steps get shorter when the exam is near.
4. No day gets more than the student's daily minutes, shared by all courses.

A new plan needs the student's approval if it is the first one, or if it changes a lot. Small changes start at once and can be undone. Every hour the worker looks for missed tasks and moves them to free days. If more than a quarter of the tasks would move, it asks first.

## How the review cards work

Cards are wrong answers, and the sentences that the topic map took from the student's notes. They need no AI requests. After each right answer a card stays away longer: 1, 3, 7, 14 and 30 days, and every card comes back before the exam. A wrong answer starts again at one day, and only the first try of a day counts. At most 10 new sentences start each day. Reviews do not change the estimates, because a question that was seen before shows memory of the question. The code is in `services/cards.py`. The revision sheet puts the same content on a few pages to print.

## How assignments are written

A template is any Word file: a blank one or an old assignment. `services/assignment_file.py` keeps its cover, header, logo and fonts, finds the lines that hold facts such as the name or the teacher, and puts the new body in the look of the old one. The student checks this once, and the template is used for every later assignment. Two ready-made templates are there from the start.

1. The AI splits the assignment sheet into questions. A question is kept only if its words are on the sheet.
2. It drafts the answers in batches from the passages of the course. A paragraph gets a source number only if its quote is really in the passage. Other paragraphs are marked as not from the documents.
3. Results, screenshots and opinions are never invented. The draft says `[Add: ...]` where only the student can know.
4. A list shows what is left: the AI's unchanged words, paragraphs without a source, open places. It informs the student and does not stop the download.

The name and registration number go on the cover and are never sent to the AI. The code is in `services/drafts.py` and `services/assignments.py`.

## How the agents work

An orchestrator reads the goal and the log and picks one of six specialists. The specialist asks for tools. Both are answers of Gemini, and both are only proposals. `agents/graph.py` decides:

- Each specialist has a fixed list of tools. Anything else is refused.
- A tool that fails is tried three times. After a change, the code reads the database again and reports a failure if the change is not there.
- A plan that needs approval pauses the run. It goes on after the answer, also when the worker was restarted in between.
- A run stops after 40 steps, 25 tools, 10 minutes of work or 150,000 tokens, or when it repeats itself. The student can let it go on.
- What the student reads at the end is made from the log of the tools, not from the words of the AI.

Finished tests start an update by themselves if they changed what matters most.

To measure how well Gemini leads the agents in 40 situations, run `uv run python -m evaluation.agents` in `backend` with a key.

## How readiness is calculated

The score is the average estimate of the topics, weighted by their share of the exam. Topics with fewer than 5 answers are left out and named. If the rest covers less than 60% of the exam, there is no score yet. The range comes from the ranges of the topics. The Progress page shows the points of each topic and can be printed or saved as a PDF.

## Taking data away, and deleting it

In the profile, a student can download a ZIP file with every record and document, and delete the account. Deletion removes the records at once and the files in the background, usually within seconds. Backups must not be kept longer than 30 days.

## Privacy between students

Every query names its owner, and PostgreSQL row-level security repeats the check. A new student-owned table needs a policy like the ones in the first migration. `backend/tests/test_isolation.py` fails if a new endpoint with an ID is not tested against a second student.
