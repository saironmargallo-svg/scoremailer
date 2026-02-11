import os
import sqlite3
import smtplib
import ssl
import time
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from urllib.parse import urljoin
from datetime import datetime
import secrets

from flask import Flask, render_template, request, redirect, url_for, session, send_from_directory, flash
from werkzeug.utils import secure_filename
import pandas as pd

APP_TITLE = os.getenv("APP_TITLE", "ScoreMailer")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "admin123")
SECRET_KEY = os.getenv("SECRET_KEY", secrets.token_hex(16))
BASE_URL = os.getenv("BASE_URL", "http://localhost:5000/")

# SMTP configuration (Gmail or other SMTP)
EMAIL_HOST = os.getenv("EMAIL_HOST", "smtp.gmail.com")
EMAIL_PORT = int(os.getenv("EMAIL_PORT", "587"))
EMAIL_USERNAME = os.getenv("EMAIL_USERNAME")
EMAIL_PASSWORD = os.getenv("EMAIL_PASSWORD")
FROM_NAME = os.getenv("FROM_NAME", APP_TITLE)
FROM_EMAIL = os.getenv("FROM_EMAIL", EMAIL_USERNAME or "noreply@example.com")
THROTTLE_SECONDS = float(os.getenv("THROTTLE_SECONDS", "0.5"))

# Basic app
app = Flask(__name__)
app.config['SECRET_KEY'] = SECRET_KEY
app.config['MAX_CONTENT_LENGTH'] = 10 * 1024 * 1024  # 10 MB

DB_PATH = os.path.join(os.path.dirname(__file__), 'data.db')
UPLOAD_DIR = os.path.join(os.path.dirname(__file__), 'uploads')
os.makedirs(UPLOAD_DIR, exist_ok=True)

REQUIRED_COLUMNS = [
    'student_id', 'name', 'email', 'subject', 'score', 'max_score'
]

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS students (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id TEXT,
            name TEXT,
            email TEXT,
            subject TEXT,
            score REAL,
            max_score REAL,
            remarks TEXT,
            token TEXT,
            emailed_at TEXT
        );
    """)
    conn.commit()
    conn.close()

@app.before_first_request
def setup():
    init_db()

# ---------------- Security helpers ----------------

def require_login(func):
    from functools import wraps
    @wraps(func)
    def wrapper(*args, **kwargs):
        if not session.get('logged_in'):
            return redirect(url_for('login'))
        return func(*args, **kwargs)
    return wrapper

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        password = request.form.get('password', '')
        if password == ADMIN_PASSWORD:
            session['logged_in'] = True
            return redirect(url_for('upload'))
        flash('Incorrect admin password.', 'danger')
    return render_template('login.html', app_title=APP_TITLE)

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))

# ---------------- Admin: upload / preview / send ----------------

@app.route('/')
@require_login
def upload():
    return render_template('upload.html', app_title=APP_TITLE)

@app.route('/upload', methods=['POST'])
@require_login
def handle_upload():
    file = request.files.get('file')
    if not file:
        flash('No file selected.', 'danger')
        return redirect(url_for('upload'))
    filename = secure_filename(file.filename)
    path = os.path.join(UPLOAD_DIR, filename)
    file.save(path)

    try:
        df = pd.read_csv(path)
    except Exception:
        try:
            df = pd.read_excel(path)
        except Exception as e:
            flash(f'Failed to read file: {e}', 'danger')
            return redirect(url_for('upload'))

    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        flash(f'Missing required columns: {missing}', 'danger')
        return redirect(url_for('upload'))

    # Add optional remarks if missing
    if 'remarks' not in df.columns:
        df['remarks'] = ''

    # Store to temp session for preview
    session['pending_records'] = df.to_dict(orient='records')
    session['source_file'] = filename
    return redirect(url_for('preview'))

@app.route('/preview')
@require_login
def preview():
    records = session.get('pending_records', [])
    return render_template('preview.html', app_title=APP_TITLE, records=records, columns=list(records[0].keys()) if records else [])

@app.route('/send-emails', methods=['POST'])
@require_login
def send_emails():
    records = session.get('pending_records', [])
    if not records:
        flash('No records to send. Please upload again.', 'warning')
        return redirect(url_for('upload'))

    base_url = BASE_URL
    if not base_url.endswith('/'):
        base_url += '/'

    # Insert/update DB & send
    conn = get_db()
    cur = conn.cursor()

    sent = 0
    errors = []

    for r in records:
        student_id = str(r.get('student_id', '')).strip()
        name = str(r.get('name', '')).strip()
        email = str(r.get('email', '')).strip()
        subject = str(r.get('subject', '')).strip() or 'Your score'
        score = float(r.get('score', 0))
        max_score = float(r.get('max_score', 100))
        remarks = str(r.get('remarks', '')).strip()

        # Upsert
        cur.execute('SELECT id, token FROM students WHERE email = ? AND subject = ? LIMIT 1', (email, subject))
        row = cur.fetchone()
        if row:
            token = row['token'] or secrets.token_urlsafe(16)
            cur.execute("""
                UPDATE students SET student_id=?, name=?, score=?, max_score=?, remarks=?, token=? WHERE id=?
            """, (student_id, name, score, max_score, remarks, token, row['id']))
        else:
            token = secrets.token_urlsafe(16)
            cur.execute("""
                INSERT INTO students (student_id, name, email, subject, score, max_score, remarks, token)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (student_id, name, email, subject, score, max_score, remarks, token))
        conn.commit()

        portal_link = urljoin(base_url, f"portal?t={token}")

        try:
            send_email(
                to=email,
                subject=f"{subject} — {APP_TITLE}",
                html=render_template('email.html', name=name, subject=subject, score=score, max_score=max_score, remarks=remarks, portal_link=portal_link, app_title=APP_TITLE)
            )
            cur.execute('UPDATE students SET emailed_at=? WHERE token=?', (datetime.utcnow().isoformat(), token))
            conn.commit()
            sent += 1
            time.sleep(THROTTLE_SECONDS)
        except Exception as e:
            errors.append((email, str(e)))

    session.pop('pending_records', None)

    return render_template('send_result.html', app_title=APP_TITLE, sent=sent, errors=errors)

# ---------------- Student Portal ----------------

@app.route('/portal')
def portal():
    token = request.args.get('t')
    if token:
        conn = get_db()
        cur = conn.cursor()
        cur.execute('SELECT * FROM students WHERE token = ? LIMIT 1', (token,))
        row = cur.fetchone()
        if row:
            return render_template('portal.html', app_title=APP_TITLE, row=row, token=token)
        else:
            flash('Invalid or expired link.', 'danger')
            return redirect(url_for('portal'))

    return render_template('portal.html', app_title=APP_TITLE, row=None, token=None)

@app.post('/portal/request')
def portal_request_link():
    email = request.form.get('email', '').strip()
    if not email:
        flash('Please enter your email.', 'warning')
        return redirect(url_for('portal'))

    conn = get_db()
    cur = conn.cursor()
    cur.execute('SELECT * FROM students WHERE email = ? ORDER BY id DESC LIMIT 1', (email,))
    row = cur.fetchone()
    if not row:
        flash('Email not found. Please check with your teacher.', 'warning')
        return redirect(url_for('portal'))

    token = row['token'] or secrets.token_urlsafe(16)
    if not row['token']:
        cur.execute('UPDATE students SET token=? WHERE id=?', (token, row['id']))
        conn.commit()

    base_url = BASE_URL
    if not base_url.endswith('/'):
        base_url += '/'
    portal_link = urljoin(base_url, f"portal?t={token}")

    try:
        send_email(
            to=email,
            subject=f"Your secure score link — {APP_TITLE}",
            html=render_template('email_link.html', portal_link=portal_link, app_title=APP_TITLE)
        )
        flash('A secure link has been sent to your email.', 'success')
    except Exception as e:
        flash(f'Failed to send email: {e}', 'danger')

    return redirect(url_for('portal'))

# ---------------- Email helper ----------------

def send_email(to: str, subject: str, html: str):
    if not EMAIL_USERNAME or not EMAIL_PASSWORD:
        raise RuntimeError('Email credentials are not configured. Set EMAIL_USERNAME and EMAIL_PASSWORD.')

    msg = MIMEMultipart('alternative')
    msg['Subject'] = subject
    msg['From'] = f"{FROM_NAME} <{FROM_EMAIL}>"
    msg['To'] = to

    # Plain-text fallback
    plain = f"This message contains HTML content. Please view it in an HTML-capable email client."
    msg.attach(MIMEText(plain, 'plain'))
    msg.attach(MIMEText(html, 'html'))

    context = ssl.create_default_context()
    with smtplib.SMTP(EMAIL_HOST, EMAIL_PORT) as server:
        server.starttls(context=context)
        server.login(EMAIL_USERNAME, EMAIL_PASSWORD)
        server.send_message(msg)

# ---------------- PWA assets ----------------

@app.route('/manifest.json')
def manifest():
    return send_from_directory('static', 'manifest.json', mimetype='application/json')

@app.route('/service-worker.js')
def sw():
    return send_from_directory('static', 'service-worker.js', mimetype='application/javascript')

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=int(os.getenv('PORT', 5000)), debug=True)
