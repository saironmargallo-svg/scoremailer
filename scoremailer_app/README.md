# ScoreMailer (Email scores to students + Student Portal)

A simple, mobile-friendly Flask app to upload a CSV/Excel of scores, send individualized emails to each student, and provide a secure portal link so each student can view only their own score.

## Features
- Upload CSV/Excel: `student_id, name, email, subject, score, max_score, [remarks]`
- One-click bulk email sending (per-student email)
- Student Portal with unique token links (no shared grades)
- Mobile-friendly UI + basic PWA (Add to Home Screen)
- SQLite storage (no external DB required)

## Quick start (local)
1. **Python 3.10+** and **pip** installed.
2. Create a virtualenv (optional) and install deps:
   ```bash
   pip install -r requirements.txt
   ```
3. Create `.env` with your email settings (see `.env.example`). For Gmail, enable 2FA and create an **App Password**.
4. Run:
   ```bash
   export FLASK_APP=app.py
   python app.py
   ```
5. Open http://localhost:5000 and login with your `ADMIN_PASSWORD`.

## Deploy to Render (recommended)
1. Push this folder to a new GitHub repo.
2. In Render, **Create New > Web Service**, connect the repo.
3. Use:
   - Build command: `pip install -r requirements.txt`
   - Start command: `gunicorn app:app`
4. Add environment variables in Render **(same as `.env`)**:
   - `APP_TITLE` (optional)
   - `ADMIN_PASSWORD`
   - `SECRET_KEY` (or let Render generate)
   - `BASE_URL` (set to your Render URL, e.g., `https://scoremailer.onrender.com/`)
   - `EMAIL_HOST` = `smtp.gmail.com`
   - `EMAIL_PORT` = `587`
   - `EMAIL_USERNAME` = your Gmail address
   - `EMAIL_PASSWORD` = your Gmail **App Password** (16 chars)
   - `FROM_NAME` (e.g., `Sir Sairon`)
   - `FROM_EMAIL` (optional; defaults to EMAIL_USERNAME)
   - `THROTTLE_SECONDS` (e.g., `0.5`)

> **Gmail note:** You must have 2‑Step Verification enabled and use an **App Password** for SMTP.

## CSV/Excel format
Required columns:
```
student_id, name, email, subject, score, max_score, [remarks]
```
You may include extra columns—they will be ignored.

## Privacy
- Each student receives their own email only.
- The portal uses a per-student tokenized link so no one can view another student's score.

## Troubleshooting
- **Emails not sending**: Double-check `EMAIL_USERNAME`/`EMAIL_PASSWORD` and that you used a Gmail App Password. Ensure `EMAIL_HOST/PORT` are correct.
- **Invalid link**: If you re-upload the same students, new tokens might be issued; always use the latest email.
- **Render build fails**: Verify `requirements.txt` and the Python version (Render infers automatically). Try redeploying.

---
Made for teachers who value privacy and simplicity.
