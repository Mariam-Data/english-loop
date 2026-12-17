# English Loop

A small website for daily English writing practice.
Every day you get an email ("It's time for your English") with a topic. You click the link,
write a few sentences, and the corrections appear on the page. Your recurring mistakes are
remembered and used to personalise the next feedback.

Built with Python, Flask and the Gemini API.

## Run it

1. Install Python 3.9 or newer.
2. Install the libraries:
   ```
   pip install -r requirements.txt
   ```
3. Copy `settings.example.env` to `settings.env` and fill it in:
   - `GEMINI_API_KEY`: a free key from https://aistudio.google.com/apikey
   - `SENDER_EMAIL`: the Gmail address that sends the reminders
   - `SENDER_APP_PASSWORD`: a Gmail App Password (https://myaccount.google.com/apppasswords, needs 2-Step Verification)
4. Start it:
   ```
   python app.py
   ```
5. Open http://localhost:5000

## Notes

- Reminder emails are only sent while the app is running.
- Never upload `settings.env` or `data.json`. They are listed in `.gitignore`.
