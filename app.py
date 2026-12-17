"""
English Loop - daily English writing practice, by email + website.

How it works
  1. Anyone enters their email and a time on the home page.
  2. They get an email with their personal link.
  3. Every day at their time: "It's time for your English" + today's topic.
  4. They click, write on the website, and the corrections appear on the page.

Run:   python app.py
Open:  http://localhost:5000

Install once:   pip install flask apscheduler google-genai tzdata
"""

import json
import os
import random
import secrets
import smtplib
import threading
from datetime import date, datetime, timezone
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from zoneinfo import ZoneInfo

from apscheduler.schedulers.background import BackgroundScheduler
from flask import Flask, abort, redirect, render_template_string, request, url_for
from dotenv import load_dotenv
from google import genai
from google.genai import types

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), "settings.env"))

# ======================================================================
# 1) SETTINGS - secrets are NOT written here. Put them in settings.env
# ======================================================================
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
SENDER_EMAIL = os.environ.get("SENDER_EMAIL", "")  # Gmail that SENDS the emails
SENDER_APP_PASSWORD = os.environ.get("SENDER_APP_PASSWORD", "")

# The address people open. Keep as is on your computer.
# When you put the site online, change it to the real address (https://...).
BASE_URL = os.environ.get("BASE_URL", "http://localhost:5000").rstrip("/")

GEMINI_MODEL = "gemini-3.5-flash-lite"   # change here if Google renames the model
MAX_FEEDBACKS_PER_DAY = 5                # protects your free quota when others use it
MAX_TEXT_LENGTH = 3000
# ======================================================================

DATA_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data.json")
LOCK = threading.RLock()
if not (GEMINI_API_KEY and SENDER_EMAIL and SENDER_APP_PASSWORD):
    raise SystemExit("Missing settings. Copy settings.example.env to settings.env and fill it in.")

client = genai.Client(api_key=GEMINI_API_KEY)
app = Flask(__name__)
scheduler = BackgroundScheduler()

TOPICS = [
    "Describe your perfect weekend",
    "A place you would love to visit, and why",
    "Your favourite dish and how it is made",
    "Something you learned recently",
    "A person who has influenced you",
    "A challenge you overcame",
    "Is working from home better than working in an office?",
    "A film or show you would recommend",
    "A habit you would like to change",
    "Describe a memory that makes you smile",
    "How has technology changed the way we learn?",
    "What does success mean to you?",
    "Describe your ideal job",
    "Something you are proud of",
]


# ---------------------------------------------------------------- storage
def load():
    with LOCK:
        if not os.path.exists(DATA_FILE):
            return {"users": {}}
        with open(DATA_FILE, encoding="utf-8") as f:
            data = json.load(f)
        if "users" not in data:  # file from an older version
            return {"users": {}}
        return data


def save(data):
    with LOCK:
        with open(DATA_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)


def tz_of(user):
    try:
        return ZoneInfo(user.get("tz") or "UTC")
    except Exception:
        return timezone.utc


def local_now(user):
    return datetime.now(tz_of(user))


def ensure_topic(user):
    """Give the user one topic per (local) day. Modifies `user`; caller saves."""
    today = local_now(user).date().isoformat()
    if user["today"]["date"] != today:
        previous = user["today"]["topic"]
        user["today"] = {"date": today, "topic": random.choice([t for t in TOPICS if t != previous])}
    return user["today"]["topic"]


def recent_weaknesses(user, n=8):
    tags = []
    for entry in user["history"][-n:]:
        tags.extend(entry.get("result", {}).get("weaknesses", []))
    return ", ".join(dict.fromkeys(tags)) or "none yet"


def get_user_or_404(data, token):
    user = data["users"].get(token)
    if not user:
        abort(404)
    return user


# ------------------------------------------------------------------ email
def send_email(to, subject, text, html):
    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = SENDER_EMAIL
    msg["To"] = to
    msg.attach(MIMEText(text, "plain"))
    msg.attach(MIMEText(html, "html"))
    errors = []
    # Try the secure port 465 first. If a network/antivirus blocks it, try port 587.
    for mode, port in (("ssl", 465), ("starttls", 587)):
        try:
            if mode == "ssl":
                server = smtplib.SMTP_SSL("smtp.gmail.com", port, timeout=30)
            else:
                server = smtplib.SMTP("smtp.gmail.com", port, timeout=30)
                server.ehlo()
                server.starttls()
                server.ehlo()
            with server:
                server.login(SENDER_EMAIL, SENDER_APP_PASSWORD)
                server.sendmail(SENDER_EMAIL, to, msg.as_string())
            return "ok"
        except Exception as e:
            print(f"EMAIL ERROR (port {port}):", repr(e))
            errors.append(f"port {port}: {e}")
    return "Email failed: " + " | ".join(errors)


def email_html(heading, topic, button_text, link, footer):
    return f"""
    <div style="font-family:Georgia,serif;max-width:480px;margin:auto;color:#1d2433;line-height:1.5">
      <p style="font-size:15px;color:#6b7280;margin:0 0 4px">{heading}</p>
      <h2 style="margin:0 0 16px;font-size:26px">{topic}</h2>
      <p>Four or five sentences is plenty.</p>
      <p><a href="{link}" style="background:#1d2a5c;color:#fff;padding:12px 22px;
         border-radius:6px;text-decoration:none;display:inline-block">{button_text}</a></p>
      <p style="font-size:13px;color:#6b7280;margin-top:28px">{footer}</p>
    </div>"""


def send_reminder(token, email, topic):
    link = f"{BASE_URL}/u/{token}"
    text = f"It's time for your English!\n\nToday's topic: {topic}\n\nStart writing: {link}\n"
    html = email_html("It's time for your English", topic, "Start writing", link,
                      "You can change the time or stop these emails from the settings at the bottom of the page.")
    return send_email(email, "It's time for your English", text, html)


def send_welcome(token, email, topic):
    link = f"{BASE_URL}/u/{token}"
    text = (f"Welcome to English Loop!\n\nThis is your personal link. Keep this email:\n{link}\n\n"
            f"Today's topic: {topic}\n")
    html = email_html("Welcome! Your personal practice page is ready.", topic, "Start today's practice", link,
                      "This link is private and belongs to you. Don't share it. Every day you will get a reminder email.")
    return send_email(email, "Your English practice link", text, html)


# ------------------------------------------------------------- scheduler
def tick():
    """Runs every minute. Sends the daily email to everyone whose time has come."""
    due = []
    with LOCK:
        data = load()
        changed = False
        for token, user in data["users"].items():
            now = local_now(user)
            today = now.date().isoformat()
            if user.get("last_sent") == today:
                continue
            hour, minute = map(int, user["send_time"].split(":"))
            minutes_after = (now.hour * 60 + now.minute) - (hour * 60 + minute)
            # send at the chosen time, or up to 6 hours late if the app was off
            if 0 <= minutes_after <= 360:
                due.append((token, user["email"], ensure_topic(user)))
                user["last_sent"] = today
                changed = True
        if changed:
            save(data)
    for token, email, topic in due:
        send_reminder(token, email, topic)


# ------------------------------------------------------------------ AI
def get_feedback(user, topic, answer):
    prompt = f"""You are a warm, precise English teacher. The student is an advanced (C1) learner
whose first language is Arabic. Topic: {topic}

Student's text:
\"\"\"{answer}\"\"\"

Known recurring weaknesses of this student: {recent_weaknesses(user)}

Return ONLY valid JSON with exactly these keys:
{{
  "corrected": "the full corrected, natural version of the text",
  "mistakes": [{{"wrong": "...", "right": "...", "why": "short, clear explanation"}}],
  "phrases": ["2-3 more natural or advanced phrases the student could use on this topic"],
  "weaknesses": ["1-3 short tags for the mistake patterns, e.g. 'articles', 'prepositions'"],
  "comment": "one encouraging sentence"
}}
If there are no mistakes, return an empty list for "mistakes"."""
    try:
        response = client.models.generate_content(
            model=GEMINI_MODEL,
            contents=prompt,
            config=types.GenerateContentConfig(response_mime_type="application/json"),
        )
        raw = (response.text or "").strip()
        raw = raw.removeprefix("```json").removesuffix("```").strip()
        result = json.loads(raw)
        for key, default in (("mistakes", []), ("phrases", []), ("weaknesses", []),
                             ("comment", ""), ("corrected", "")):
            result.setdefault(key, default)
        return result
    except Exception as e:
        return {"corrected": "", "mistakes": [], "phrases": [], "weaknesses": [],
                "comment": "", "error": str(e)}


# ------------------------------------------------------------------ pages
STYLE = """
  :root { --paper:#fbfaf6; --ink:#1d2433; --muted:#6b7280; --line:#e4e1d6;
          --navy:#1d2a5c; --wrong:#b3261e; --right:#1b6b3a; --mark:#fff2a8; }
  * { box-sizing:border-box; }
  body { margin:0; background:var(--paper); color:var(--ink); font:18px/1.6 'Newsreader', Georgia, serif; }
  main { max-width:680px; margin:0 auto; padding:40px 20px 80px; }
  h1,h2,button,input,label,.ui,summary,.note,.msg,.tag { font-family:'Instrument Sans', system-ui, sans-serif; }
  h1 { font-size:15px; font-weight:600; color:var(--muted); margin:0 0 28px; }
  h2 { font-size:15px; font-weight:600; margin:40px 0 12px; }
  .topic { font-size:34px; line-height:1.2; font-weight:600; margin:0 0 8px; }
  .hint { color:var(--muted); margin:0 0 20px; }
  textarea { width:100%; min-height:200px; padding:16px; font:inherit; color:inherit; background:#fff;
             border:1px solid var(--line); border-radius:8px; resize:vertical; }
  textarea:focus, input:focus, button:focus-visible { outline:2px solid var(--navy); outline-offset:1px; }
  button { background:var(--navy); color:#fff; border:0; border-radius:6px; padding:12px 22px;
           font-size:15px; font-weight:600; cursor:pointer; }
  button.quiet { background:transparent; color:var(--navy); border:1px solid var(--line); }
  button.danger { background:transparent; color:var(--wrong); border:1px solid var(--line); }
  button:disabled { opacity:.6; cursor:wait; }
  .row { display:flex; gap:12px; align-items:flex-end; flex-wrap:wrap; margin-top:14px; }
  .note { font-size:14px; color:var(--muted); }
  .msg { background:var(--mark); padding:10px 14px; border-radius:6px; font-size:14px; margin-bottom:20px; }
  .feedback { margin-top:36px; border-top:2px solid var(--ink); padding-top:8px; }
  .corrected { background:#fff; border:1px solid var(--line); border-radius:8px; padding:16px; }
  .mistake { padding:12px 0; border-bottom:1px solid var(--line); }
  .wrong { color:var(--wrong); text-decoration:line-through; text-decoration-thickness:1.5px; }
  .right { color:var(--right); font-weight:600; }
  .why { color:var(--muted); font-size:16px; margin-top:2px; }
  mark { background:var(--mark); padding:0 3px; }
  ul.phrases { padding-left:20px; margin:0; }
  details { border-bottom:1px solid var(--line); padding:10px 0; }
  summary { cursor:pointer; font-size:15px; }
  .settings { margin-top:56px; padding-top:8px; border-top:1px solid var(--line); }
  input { font:inherit; font-size:16px; padding:10px 12px; border:1px solid var(--line); border-radius:6px; background:#fff; }
  label { font-size:14px; color:var(--muted); display:block; margin-bottom:4px; }
  .tag { display:inline-block; background:#eceaf5; color:var(--navy); border-radius:20px;
         padding:2px 12px; font-size:13px; margin:0 6px 6px 0; }
"""

FONTS = """<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Newsreader:ital,opsz,wght@0,6..72,400;0,6..72,600&family=Instrument+Sans:wght@400;600&display=swap" rel="stylesheet">"""

LANDING = """
<!doctype html>
<html lang="en"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>English Loop</title>{{ fonts|safe }}<style>{{ style|safe }}</style></head>
<body><main>
  <h1>English Loop</h1>
  {% if msg %}<div class="msg">{{ msg }}</div>{% endif %}
  <p class="topic">A little English every day.</p>
  <p class="hint">Pick a time. We email you a topic. You write a few sentences, and the corrections appear on the page.</p>

  <form method="post" action="{{ url_for('signup') }}">
    <input type="hidden" name="tz" id="tz" value="UTC">
    <div class="row">
      <div><label for="email">Your email</label>
        <input id="email" type="email" name="email" placeholder="you@example.com" required></div>
      <div><label for="t">Remind me at</label>
        <input id="t" type="time" name="send_time" value="09:00" required></div>
      <button type="submit">Send me my link</button>
    </div>
    <p class="note">Already signed up? Enter the same email and we'll send your link again.</p>
  </form>
</main>
<script>
  try { document.getElementById('tz').value = Intl.DateTimeFormat().resolvedOptions().timeZone; } catch (e) {}
</script></body></html>
"""

PRACTICE = """
<!doctype html>
<html lang="en"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>English Loop</title>{{ fonts|safe }}<style>{{ style|safe }}</style></head>
<body><main>
  <h1>English Loop &nbsp;·&nbsp; {{ today_label }}</h1>
  {% if msg %}<div class="msg">{{ msg }}</div>{% endif %}

  <p class="topic">{{ topic }}</p>
  <p class="hint">Write four or five sentences. Don't stop to check anything while you write.</p>

  <form method="post" action="{{ url_for('submit', token=token) }}"
        onsubmit="var b=this.querySelector('button');b.disabled=true;b.textContent='Checking your text…'">
    <textarea name="answer" maxlength="{{ max_len }}" placeholder="Start writing here…" required></textarea>
    <div class="row">
      <button type="submit">Get my feedback</button>
      <span class="note">Takes a few seconds. {{ left }} left today.</span>
    </div>
  </form>

  {% if latest %}
  <section class="feedback">
    {% set r = latest.result %}
    {% if r.error %}
      <h2>Feedback</h2>
      <div class="msg">Couldn't get feedback this time. Please try again in a minute. ({{ r.error }})</div>
    {% else %}
      <h2>Feedback on your last text</h2>
      {% if r.comment %}<p>{{ r.comment }}</p>{% endif %}
      <h2>Corrected version</h2>
      <div class="corrected">{{ r.corrected }}</div>

      <h2>What changed</h2>
      {% if r.mistakes %}
        {% for m in r.mistakes %}
        <div class="mistake">
          <span class="wrong">{{ m.wrong }}</span> &rarr; <span class="right">{{ m.right }}</span>
          <div class="why">{{ m.why }}</div>
        </div>
        {% endfor %}
      {% else %}
        <p>No mistakes found. Well done.</p>
      {% endif %}

      {% if r.phrases %}
      <h2>Phrases worth using</h2>
      <ul class="phrases">{% for p in r.phrases %}<li><mark>{{ p }}</mark></li>{% endfor %}</ul>
      {% endif %}

      {% if r.weaknesses %}
      <h2>Patterns to watch</h2>
      {% for w in r.weaknesses %}<span class="tag">{{ w }}</span>{% endfor %}
      {% endif %}
    {% endif %}
  </section>
  {% endif %}

  {% if history %}
  <h2>Previous days</h2>
  {% for h in history %}
  <details>
    <summary>{{ h.date }} &mdash; {{ h.topic }}</summary>
    <p><strong>You wrote:</strong> {{ h.answer }}</p>
    {% if h.result.corrected %}<p><strong>Corrected:</strong> {{ h.result.corrected }}</p>{% endif %}
  </details>
  {% endfor %}
  {% endif %}

  <section class="settings">
    <h2>Daily reminder</h2>
    <form method="post" action="{{ url_for('settings', token=token) }}">
      <input type="hidden" name="tz" id="tz" value="{{ tz }}">
      <div class="row">
        <div><label for="t">Remind me at</label>
          <input id="t" type="time" name="send_time" value="{{ send_time }}" required></div>
        <button type="submit">Save time</button>
        <button type="submit" class="quiet" formaction="{{ url_for('test_email', token=token) }}">Email me now</button>
      </div>
      <p class="note">Reminders go to {{ email }}.</p>
    </form>
    <form method="post" action="{{ url_for('delete', token=token) }}"
          onsubmit="return confirm('Delete your account and all your texts? This cannot be undone.')">
      <button type="submit" class="danger">Stop emails and delete my data</button>
    </form>
  </section>
</main>
<script>
  try { document.getElementById('tz').value = Intl.DateTimeFormat().resolvedOptions().timeZone; } catch (e) {}
</script></body></html>
"""


@app.route("/")
def home():
    return render_template_string(LANDING, style=STYLE, fonts=FONTS, msg=request.args.get("msg", ""))


@app.route("/signup", methods=["POST"])
def signup():
    email = request.form.get("email", "").strip().lower()
    send_time = request.form.get("send_time", "09:00")
    tz = request.form.get("tz", "UTC")
    if "@" not in email or len(email) > 254:
        return redirect(url_for("home", msg="That email doesn't look right. Please check it."))

    with LOCK:
        data = load()
        token = next((t for t, u in data["users"].items() if u["email"] == email), None)
        if token is None:
            token = secrets.token_urlsafe(16)
            user = {"email": email, "send_time": send_time, "tz": tz,
                    "today": {"date": "", "topic": ""}, "history": []}
            data["users"][token] = user
            user["last_sent"] = local_now(user).date().isoformat()  # first reminder is tomorrow
        topic = ensure_topic(data["users"][token])
        save(data)

    status = send_welcome(token, email, topic)
    if status != "ok":
        return redirect(url_for("home", msg=status))
    return redirect(url_for("home", msg="Done. Check your inbox for your personal link (and your spam folder)."))


@app.route("/u/<token>")
def practice(token):
    with LOCK:
        data = load()
        user = get_user_or_404(data, token)
        topic = ensure_topic(user)
        save(data)
    today = local_now(user).date().isoformat()
    used_today = sum(1 for h in user["history"] if h["date"] == today)
    latest = user["history"][-1] if user["history"] and user["history"][-1]["date"] == today else None
    return render_template_string(
        PRACTICE, style=STYLE, fonts=FONTS, token=token, topic=topic,
        today_label=local_now(user).strftime("%A, %d %B"),
        latest=latest, history=list(reversed(user["history"][-8:])),
        email=user["email"], send_time=user["send_time"], tz=user.get("tz", "UTC"),
        msg=request.args.get("msg", ""), max_len=MAX_TEXT_LENGTH,
        left=max(0, MAX_FEEDBACKS_PER_DAY - used_today),
    )


@app.route("/u/<token>/submit", methods=["POST"])
def submit(token):
    answer = request.form.get("answer", "").strip()[:MAX_TEXT_LENGTH]
    with LOCK:
        data = load()
        user = get_user_or_404(data, token)
        topic = ensure_topic(user)
        today = local_now(user).date().isoformat()
        used_today = sum(1 for h in user["history"] if h["date"] == today)
        user_copy = json.loads(json.dumps(user))
    if not answer:
        return redirect(url_for("practice", token=token, msg="Write something first."))
    if used_today >= MAX_FEEDBACKS_PER_DAY:
        return redirect(url_for("practice", token=token, msg="You've reached today's limit. See you tomorrow!"))

    result = get_feedback(user_copy, topic, answer)  # slow call, done outside the lock

    with LOCK:
        data = load()
        user = get_user_or_404(data, token)
        user["history"].append({"date": today, "topic": topic, "answer": answer, "result": result})
        save(data)
    return redirect(url_for("practice", token=token))


@app.route("/u/<token>/settings", methods=["POST"])
def settings(token):
    with LOCK:
        data = load()
        user = get_user_or_404(data, token)
        user["send_time"] = request.form.get("send_time", user["send_time"])
        user["tz"] = request.form.get("tz", user.get("tz", "UTC"))
        now = local_now(user)
        hour, minute = map(int, user["send_time"].split(":"))
        time_already_passed = (now.hour * 60 + now.minute) >= (hour * 60 + minute)
        # if the new time already passed today, the next email is tomorrow
        user["last_sent"] = now.date().isoformat() if time_already_passed else ""
        save(data)
    return redirect(url_for("practice", token=token, msg=f"Saved. You'll get an email every day at {user['send_time']}."))


@app.route("/u/<token>/test", methods=["POST"])
def test_email(token):
    with LOCK:
        data = load()
        user = get_user_or_404(data, token)
        topic = ensure_topic(user)
        save(data)
    status = send_reminder(token, user["email"], topic)
    msg = "Sent. Check your inbox." if status == "ok" else status
    return redirect(url_for("practice", token=token, msg=msg))


@app.route("/u/<token>/delete", methods=["POST"])
def delete(token):
    with LOCK:
        data = load()
        get_user_or_404(data, token)
        del data["users"][token]
        save(data)
    return redirect(url_for("home", msg="Your account and data were deleted."))


if __name__ == "__main__":
    scheduler.add_job(tick, "interval", minutes=1, id="tick", coalesce=True, max_instances=1)
    scheduler.start()
    port = int(os.environ.get("PORT", 5000))
    host = "0.0.0.0" if os.environ.get("PORT") else "127.0.0.1"
    print(f"\nOpen this in your browser:  http://localhost:{port}\n")
    app.run(host=host, port=port, debug=False)
