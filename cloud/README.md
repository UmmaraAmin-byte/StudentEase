# ExamReady on Streamlit Community Cloud

This runs the whole app for free, without a computer of your own: Streamlit runs the code, and two [Neon](https://neon.com) projects keep the data.

ExamReady is not a Streamlit app. `streamlit_app.py` uses Streamlit's [own web server](https://docs.streamlit.io/develop/concepts/architecture/asgi-and-fastapi) to answer with the website and the API as well. `examready_cloud.py` starts Redis, the workers and the prediction service beside it and starts them again if they end.

| Address | What answers |
| --- | --- |
| `https://NAME.streamlit.app` | Streamlit's page, which shows the website in its full size. Also wakes a sleeping app. |
| `https://NAME.streamlit.app/~/+/app/` | The website itself |
| `https://NAME.streamlit.app/~/+/api/v1` | The API |

## Set it up

1. **Database.** Make a Neon project in `aws-us-west-2`, which is close to Streamlit's computers. Run as its owner:

   ```sql
   CREATE ROLE examready LOGIN PASSWORD '...';
   GRANT examready TO neondb_owner;
   CREATE DATABASE examready OWNER examready;
   -- and in the new database:
   CREATE EXTENSION vector;
   ```

   Never give the app the role `neondb_owner`. It skips the rules in the database that keep students apart.
2. **Files.** Make a second Neon project in `aws-us-east-2`, because not every region stores files. Add a private bucket `examready` and a credential with `storage:read` and `storage:write`.
3. **App.** On [Streamlit](https://share.streamlit.io), deploy this repository with the main file `cloud/streamlit_app.py` and Python 3.13 or 3.14. Under Secrets:

   ```toml
   DATABASE_URL = "postgresql+psycopg://examready:PASSWORD@HOST/examready?sslmode=require"   # the address without "-pooler"
   JWT_SECRET = "..."            # openssl rand -hex 32
   S3_ENDPOINT = "https://..."
   S3_REGION = "us-east-2"
   S3_ACCESS_KEY = "nak_live_..."
   S3_SECRET_KEY = "nsk_live_..."
   PUBLIC_URL = "https://NAME.streamlit.app/~/+/app"
   DEMO_PASSWORD = "..."         # optional: adds the sample student demo@example.com
   SAMPLE_STUDENTS = "500"       # with DEMO_PASSWORD: how many invented students to add. "0" deletes them
   GEMINI_API_KEY = "..."        # optional: turns the AI on
   ```

   To show online payment with test cards, add the keys of a free [Safepay sandbox account](https://sandbox.api.getsafepay.com), which are under Developers > API there:

   ```toml
   PRICE_PKR = "1500"
   TRIAL_DAYS = "60"             # so that nobody is locked out during a demonstration
   SAFEPAY_API_KEY = "sec_..."
   SAFEPAY_SECRET_KEY = "..."
   ```

   The start of the log then says whether Safepay accepts them. Streamlit's proxy drops the header that signs Safepay's messages, so here the app asks Safepay itself. That is enough for the sandbox. Real money needs the server from the main README.

   Every other setting of the main `.env.example` works here too. Streamlit ignores changed settings until you choose **Reboot app**.

`DEMO_COMMAND = "reset"` makes a new sample student, with dates from today, at every start. Remove it after one start.

The first start with sample students works for a while longer (up to an hour here, a few minutes on a normal server), while the app can already be used. Later starts add only what is missing.

## After a change

- In `frontend`: run `cloud/build-site.sh` and commit `cloud/site`. Streamlit cannot build the website itself.
- In the Python packages: make the same change in `cloud/pyproject.toml` and run `uv lock` in `cloud`.
- Then choose **Reboot app** on Streamlit.

## Limits

- Streamlit gives about 2.7 GB of memory and sleeps after 12 hours without visitors. The first visitor then has to press a button and wait a minute or two.
- A restart loses jobs that were waiting, and the counts of the daily limits. Accounts, courses, results and files stay.
- Neon's free plan has 1 GB for the database, 5 GB for files and 100 hours of computing a month. Jobs on a timer therefore run less often here.
- Streamlit's proxy changes some answers, and drops most headers and cookies. `examready_cloud.py` and `frontend/src/lib/api.ts` work around that. The security headers are lost too, so the page carries the content rules itself.
- Visitors share the address of Streamlit's proxy, so the limit for new accounts counts all of them together: 60 in 15 minutes.
- It holds everyone's data on free plans without backups. Use it for a demonstration, and the server from the main README for real students.
