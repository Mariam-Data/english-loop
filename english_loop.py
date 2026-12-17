from google import genai
from datetime import datetime
import random
import os
from dotenv import load_dotenv

load_dotenv("settings.env")

API_KEY = os.environ["GEMINI_API_KEY"]
MODEL = "gemini-3.5-flash-lite"

client = genai.Client(api_key=API_KEY)

WEAKNESS_FILE = "weaknesses.txt"
LOG_FILE = "progress_log.txt"

TOPICS = [
    "Describe your perfect weekend",
    "A place you would love to visit and why",
    "Your favorite dish and how it's made",
    "Something you learned recently",
    "A person who has influenced you",
    "Describe a challenge you overcame",
    "Your opinion on working from home",
    "A film or show you'd recommend",
]


def load_weaknesses(n=10):
    if not os.path.exists(WEAKNESS_FILE):
        return "none yet"
    with open(WEAKNESS_FILE, encoding="utf-8") as f:
        lines = f.read().strip().splitlines()
    return "; ".join(lines[-n:]) if lines else "none yet"


topic = random.choice(TOPICS)
print("=" * 50)
print(f"Today's topic: {topic}")
print("=" * 50)

answer = ""
while not answer.strip():
    answer = input("\nWrite your answer (3-5 sentences), then press Enter:\n> ")

prompt = f"""I'm a C1 English learner. Topic: {topic}
My answer: {answer}
My known recurring weaknesses: {load_weaknesses()}

1. Show a corrected version of my text.
2. List each mistake with a brief explanation.
3. Give 2 more natural or advanced phrases I could have used.
4. On the very last line, write exactly: WEAKNESSES: followed by 1-3 short tags of my mistake patterns, separated by commas."""

response = client.models.generate_content(model=MODEL, contents=prompt)
text = response.text.strip()

lines = text.splitlines()
feedback_lines = [l for l in lines if not l.startswith("WEAKNESSES:")]
tag_lines = [l for l in lines if l.startswith("WEAKNESSES:")]

print("\n" + "=" * 50)
print("FEEDBACK")
print("=" * 50)
print("\n".join(feedback_lines))

if tag_lines:
    with open(WEAKNESS_FILE, "a", encoding="utf-8") as f:
        f.write(tag_lines[0].replace("WEAKNESSES:", "").strip() + "\n")

with open(LOG_FILE, "a", encoding="utf-8") as f:
    f.write(f"\n=== {datetime.now():%Y-%m-%d %H:%M} | {topic}\n")
    f.write(f"Answer: {answer}\n{chr(10).join(feedback_lines)}\n")

print("\nSaved to progress_log.txt. See you tomorrow!")
input("Press Enter to close...")
