# Test report

Measured on 1 January 2027 on a test copy with made-up data, on Linux with 4 processors and 15 GB of memory. No real student's data and no real AI were used: a stand-in gives prepared AI answers, so the tests cost nothing and always ask the same.

## Results

| Kind | What was tested | Result |
| --- | --- | --- |
| Unit | Single rules without the rest of the app: planning, marking, file checks, quotes, cutting text into passages, readiness, dates and labels in the web app | 133 passed (115 backend, 18 web app) |
| Integration | The API together with the database, file storage, queue, document reader and agents. Also the prediction model with its service. | 320 passed (295 backend, 25 prediction model) |
| System | Complete journeys in a real browser with every part running: register, upload, topic map, assistant, quiz, timed exam, plan, review cards, export, delete account, and the steps of the demonstration | 35 of 35 passed. These are 13 journeys, each at the size of a computer and of a phone, 2 more on a computer, and the 7 tests of the next row. |
| Responsiveness | 34 pages of the sample data at 7 sizes: 320, 360, 740, 768, 1024, 1280 and 1920 pixels wide | No page scrolls sideways, and no page shows an error. The automatic accessibility check (WCAG 2.2 AA, at 360 and 1280 pixels) found nothing. |
| Security | Another student's data (147 tests), logins, admin rights, SQL and script injection, other websites, orders hidden in documents, secrets in answers | 222 passed |
| Reliability | Database, queue, storage or prediction service stopped, a job killed halfway, unusual input, 300 requests at the same moment | 11 automatic tests passed, and the checks by hand below |
| Performance | 20 to 200 students at once, and page speed | See below |

The backend tests are 643 in all and run 92% of its lines.

### 500 sample students, 2 January 2027

After the 500 invented students and their page were added, every test ran again on the same kind of computer: 789 of 789 backend tests (93% of the lines), 37 of the prediction model, 35 of the web app and 44 of 44 in a browser.

- Loading 500 students took under 5 minutes and made the database 101 MB. With all of them in it, the list came after about 0.3 seconds.
- `test_samples.py` opens every page of several of them, and checks that real students neither see them nor can be opened, that they never train the model, and that deleting them leaves nothing behind.

### Performance

Each simulated student opens a page, waits 1 to 3 seconds and goes on. Run for 22 seconds at each size. The load generator ran on the same computer, and only reading pages was measured, not AI answers.

| Students at once | Requests per second | Half answered within | 95% answered within | Errors |
| --- | --- | --- | --- | --- |
| 20 | 27 | 19 ms | 210 ms | 0 |
| 50 | 61 | 46 ms | 540 ms | 0 |
| 100 | 77 | 590 ms | 1.2 s | 0 |
| 200 | 81 | 1.8 s | 2.6 s | 0 |

One server of this size answers about 80 requests per second. More students than about 100 at once wait noticeably.

Lighthouse gives the start page 98 of 100 for speed on a phone and 100 on a computer, and 100 for accessibility on both. The dashboard with the sample data is complete after about 0.23 seconds on the same computer.

### Reliability, checked by hand on the running app

| What was stopped | What happened |
| --- | --- |
| Database | Every request gets a clear "try again" message at once. Works again 0.4 s after the database is back. |
| Queue (Redis) | Reading pages still works. Login gives a "try again" message. An upload is kept and marked as not started after 6 seconds, and can be tried again. |
| Queue, for 10 seconds while the worker had a job | The worker ended and was started again, and scheduled jobs went on. |
| File storage | Everything but uploads still works. An upload gives a "try again" message. |
| Prediction service | All pages still work and show the last estimates. |
| Worker, killed while it read a file | After its restart it read the file again. It was ready 47 seconds later. |

### Security tools

| Tool | Result |
| --- | --- |
| Schemathesis, 3,546 random requests to 75 endpoints as a logged-in student | No crash. One planned answer, "payment is not set up", counts as an error for the tool. It did not call the endpoints for deleting, login, payment and passwords. |
| npm audit | No known holes |
| pip-audit | One known hole, CVE-2026-137940 in the picture library Pillow. No fixed version exists yet. It is in a function (ImageMath) that this app does not use. |
| Bandit | No finding of medium or high severity |

## Problems found and fixed

1. With 100 students at once, the server blocked itself and answered nobody for 30 seconds. Requests now wait their turn.
2. A file that was being read when the computer restarted stayed "processing" for 30 minutes and then failed. It now starts again at once.
3. The study plan could hold the same revision twice on one day.
4. A very large page number crashed three lists.
5. An invisible zero character in a title crashed the request.
6. When the database, the queue or the storage was down, the message was "Something went wrong". It now says to try again in a minute.
7. Every start compiled the whole program again. Without that, loading it takes 2.3 instead of 5.7 seconds on the test computer.
8. While the server was starting, the web app showed an error and waited for a click. It now opens by itself.
9. The dashboard was one long column on a computer. It now has two.
10. On a laptop, the clock for scheduled jobs (moving missed tasks, ending stuck files) stopped after 6 minutes, because its small file could not be locked. It now needs no file, and missed tasks are also moved right after every start.
11. When the queue restarted in the middle of a job, the worker ended for good. Docker now starts it again.
12. After an update the web page could lose the app and show an error until it was restarted, because it remembered an old address. It now asks for the address again.

## Failed on the way

- One login test failed in the last full run, because the test computer had a higher login limit set. With the normal limit it passed.
- One browser test failed in the last full run, because it expected a task for today in a plan that started later. The test was corrected and passed.

## Not tested

- The quality of the real Gemini's questions, marks and topics. One run with the real Gemini on the sample notes worked from start to end on a laptop: a quiz, a mock exam, a plan, the assistant, the agents, and a new exam of 11 questions whose 5 written answers were all marked. That shows that it works, not how good it is. Handwriting was not part of it. See [requirements status](requirements-status.md).
- Real phones, and browsers other than Chromium. The sizes above are windows of a browser.
- Use by real students, or with a screen reader.
- An attack by a professional tester.
- Running for days without a break, and many students asking the AI at the same time.
- Payments with a real Safepay account, and email through a real provider.
- How much shorter the start became on a slow computer. On a Windows laptop with 8 GB of memory the app was ready 142 seconds after `docker compose up`.

## Run the tests

GitHub runs the unit, integration, system, responsiveness, security and reliability tests on every push. The results are on the [Actions page](https://github.com/UmmaraAmin-byte/StudentEase/actions), which is the easiest place to show them.

To run them yourself, prepare the computer as in the [README](../README.md#test). Then:

| Kind | Command | Folder |
| --- | --- | --- |
| Unit | `uv run pytest -m unit` and `npm test` | `backend`, `frontend` |
| Integration | `uv run pytest -m integration` and `uv run pytest` | `backend`, `ml` |
| Security | `uv run pytest -m security` | `backend` |
| Reliability | `uv run pytest -m reliability` | `backend` |
| System | `npm run e2e` | `frontend` |
| Responsiveness | `npm run e2e -- demo --project desktop` | `frontend` |
| Performance | `uvx locust -f infra/load_test.py --headless -u 50 -r 25 -t 30s --host http://localhost:8080` | the main folder |

The last three need the sample data: `uv run python -m app.demo reset` in `backend`, or `docker compose exec api python -m app.demo reset`. The load test refuses any address but your own computer.
