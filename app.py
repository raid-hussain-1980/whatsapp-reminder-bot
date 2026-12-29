import os, sqlite3, threading, time, requests
from datetime import datetime, timedelta
from flask import Flask, request

app = Flask(__name__)
TOKEN = os.environ.get("WHATSAPP_TOKEN", "")
PHONE_ID = os.environ.get("PHONE_NUMBER_ID", "")
VERIFY = os.environ.get("VERIFY_TOKEN", "raid-reminder-bot")
DB = "bot.db"

def db():
    c = sqlite3.connect(DB); c.row_factory = sqlite3.Row; return c
with db() as c:
    c.execute("CREATE TABLE IF NOT EXISTS state(phone TEXT PRIMARY KEY, step TEXT, course TEXT, title TEXT, date TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS assignments(id INTEGER PRIMARY KEY, phone TEXT, course TEXT, title TEXT, due TEXT, reminded_day INT DEFAULT 0, reminded_hour INT DEFAULT 0)")

def send(to, text):
    requests.post(f"https://graph.facebook.com/v21.0/{PHONE_ID}/messages",
        headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"},
        json={"messaging_product": "whatsapp", "to": to, "type": "text", "text": {"body": text}}, timeout=20)


@app.route("/privacy")
def privacy():
    return """<!doctype html><html lang="ar" dir="rtl"><meta charset="utf-8">
<title>سياسة الخصوصية</title>
<h1>سياسة الخصوصية لروبوت التذكير بالواجبات</h1>
<p>يستخدم هذا الروبوت رقم هاتف المستخدم وبيانات الواجبات التي يدخلها بنفسه لغرض إرسال تذكيرات بمواعيد التسليم فقط.</p>
<p>لا تباع البيانات ولا تشارك مع أي طرف ثالث، وتستخدم فقط لتشغيل خدمة التذكير.</p>
<p>لطلب حذف البيانات تواصل مع إدارة الروبوت عبر رقم الواتساب الخاص بالخدمة.</p></html>""", 200

@app.route("/webhook", methods=["GET"])
def verify():
    if request.args.get("hub.verify_token") == VERIFY:
        return request.args.get("hub.challenge", ""), 200
    return "forbidden", 403

@app.route("/webhook", methods=["POST"])
def hook():
    data = request.get_json(silent=True) or {}
    try:
        msg = data["entry"][0]["changes"][0]["value"]["messages"][0]
        phone = msg["from"]; text = msg.get("text", {}).get("body", "").strip()
    except Exception:
        return "ok", 200
    with db() as c:
        row = c.execute("SELECT * FROM state WHERE phone=?", (phone,)).fetchone()
        step = row["step"] if row else None
        if text in ("إضافة واجب", "اضافة واجب") or step is None:
            c.execute("INSERT OR REPLACE INTO state VALUES(?,?,?,?,?)", (phone, "course", "", "", ""))
            send(phone, "مرحبا، سأذكرك قبل مواعيد تسليم واجباتك.\nاكتب اسم المساق، مثال: وسائط متعددة")
        elif step == "course":
            c.execute("UPDATE state SET step='title', course=? WHERE phone=?", (text, phone))
            send(phone, "اكتب اسم الواجب، مثال: تقرير")
        elif step == "title":
            c.execute("UPDATE state SET step='date', title=? WHERE phone=?", (text, phone))
            send(phone, "اكتب تاريخ التسليم بهذا الشكل: 30/12/2026")
        elif step == "date":
            c.execute("UPDATE state SET step='time', date=? WHERE phone=?", (text, phone))
            send(phone, "اكتب وقت التسليم بهذا الشكل: 10:00 صباحا")
        elif step == "time":
            t = text.replace("صباحا", "").replace("مساء", "").strip()
            hour, minute = [int(x) for x in t.split(":")]
            if "مساء" in text and hour < 12: hour += 12
            due = datetime.strptime(row["date"], "%d/%m/%Y").replace(hour=hour, minute=minute)
            c.execute("INSERT INTO assignments(phone,course,title,due) VALUES(?,?,?,?)", (phone, row["course"], row["title"], due.isoformat()))
            c.execute("DELETE FROM state WHERE phone=?", (phone,))
            send(phone, f"تم حفظ التذكير.\nالمساق: {row['course']}\nالواجب: {row['title']}\nالموعد: {row['date']} {text}\nسأذكرك قبل الموعد بيوم وقبل الموعد بساعة.")
    return "ok", 200

def scheduler():
    while True:
        now = datetime.now()
        with db() as c:
            rows = c.execute("SELECT * FROM assignments").fetchall()
            for r in rows:
                due = datetime.fromisoformat(r["due"])
                if not r["reminded_day"] and due - timedelta(days=1) <= now < due:
                    send(r["phone"], f"تذكير: موعد تسليم واجب {r['title']} في مساق {r['course']} غدا.")
                    c.execute("UPDATE assignments SET reminded_day=1 WHERE id=?", (r["id"],))
                if not r["reminded_hour"] and due - timedelta(hours=1) <= now < due:
                    send(r["phone"], f"تذكير: بقيت ساعة على تسليم واجب {r['title']} في مساق {r['course']}.")
                    c.execute("UPDATE assignments SET reminded_hour=1 WHERE id=?", (r["id"],))
        time.sleep(60)

threading.Thread(target=scheduler, daemon=True).start()
if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
