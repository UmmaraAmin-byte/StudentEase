# Launch list

What to do before paying students use ExamReady. Checked on 1 January 2027. Prices and rules of other companies change, so look again before you pay.

## Only you can do these

1. **Get a server** with 8 GB of memory and a **domain**. Run `infra/server.sh install` on it.
2. **Name who runs it.** The terms and the privacy notice show `OPERATOR_NAME` and `OPERATOR_CONTACT`. Let someone who knows the law where you sell read both texts. They promise a refund within 7 days of paying. Change that in `frontend/src/features/legal/legal-pages.tsx` if you do not want it, and `TERMS_VERSION` with it.
3. **Email.** Open an account with any service that offers SMTP, prove that the domain is yours there, and fill in the `SMTP_` lines and `MAIL_FROM` in `.env`. Try it: `docker compose exec api python -m app.admin test-email YOU@EXAMPLE.COM`. Set `ALERT_EMAIL` to hear about problems.
4. **Payments.** Apply for a [Safepay](https://getsafepay.com) account. Ask them which papers they need from you, for example an NTN and a bank account in the same name.
   - Test first with the sandbox keys and `SAFEPAY_ENVIRONMENT=sandbox`.
   - In their dashboard, send the events `payment.succeeded` (version 2.0.0) to `https://YOUR-DOMAIN/api/v1/payments/safepay`, and copy the shared secret to `SAFEPAY_WEBHOOK_SECRET`.
   - Buy a pass with a test card. Your profile must show the new date. Then change to the live keys and `production`.
   - Refunds are made in the Safepay dashboard. Take the days back on the admin page with a negative number.
   - Until Safepay works, set the price and leave its keys empty. Students then write to you, pay by bank transfer, and you add the days on the admin page.
5. **Price.** Set `PRICE_PKR`, `PASS_DAYS` and `TRIAL_DAYS`. Nothing renews by itself.
6. **Paid Gemini.** See below. Turn billing on for the key in Google AI Studio, then set `GEMINI_PAID=true`, and raise `GEMINI_REQUESTS_PER_DAY` and `GEMINI_REQUESTS_PER_MINUTE` to what AI Studio shows for your key. Students are asked for permission again only if you ever go back to a free key.
7. **Become the administrator:** `docker compose exec api python -m app.admin make-admin YOU@EXAMPLE.COM`. Then open `/admin`.
8. **Copy the backups** to another computer. They hold private documents.

After a change in `.env`, run `docker compose -f docker-compose.yml -f docker-compose.server.yml up -d`.

## Why paying students need the paid Gemini key

| | Free key | Paid key |
| --- | --- | --- |
| What Google may do with documents | Use them to improve its products. People may read them. | Not used to improve products |
| Requests | About 500 a day for all students together | Much higher, shown in AI Studio |
| Students in the EU, UK or Switzerland | Not allowed | Allowed |
| Price | 0 | $0.30 for a million input tokens and $2.50 for a million output tokens with Gemini 3.5 Flash-Lite. At least $5 is paid in advance. |

A student may send 100 requests a day. If a request is 6,000 tokens in and 1,000 out, which is a guess, it costs about $0.0043, so 30 requests on each of 30 days cost about $4. Look at the real use in AI Studio during the trial before you set the price. `LLM_REQUESTS_PER_DAY` limits the most that one student can cost.

Google requires that users of an app with Gemini are 18 or older. The sign-up asks for it.

## Not proven yet

- How good the real Gemini is at questions, marks, plans and handwriting. Run `uv run python -m evaluation.agents` with a key, and mark some answers yourself next to the app.
- Safepay with a real account.
- More than a small group at once. Watch "Jobs waiting" on the admin page. If it stays high, get a server with more processors.
- Nobody outside has tested the security.
