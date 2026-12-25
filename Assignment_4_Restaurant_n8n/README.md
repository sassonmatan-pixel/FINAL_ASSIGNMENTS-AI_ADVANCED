<div dir="rtl">

# משימה 4: סוכן מסעדה + n8n

**מגיש:** מתן ששון

צ'אטבוט למסעדה שמזמין ומבטל שולחנות. כל הזמנה וביטול נשמרים ב-SQLite ונשלחים ל-n8n, ושם כל סוג אירוע מקבל הודעה אחרת.

## איך זה עובד

</div>

```
Gradio chat -> classify_question (Gemini) -> SQLite -> POST webhook -> n8n
n8n:  Webhook -> If -> true  -> reservation message
                    -> false -> cancellation message
```

<div dir="rtl">

## חלק 1: הצ'אטבוט בפייתון

| דרישה | איך עניתי עליה | איפה |
|---|---|---|
| טבלת `reservations` | מזהה, שם, תאריך, שעה, מספר סועדים, פרטי קשר, סטטוס (ברירת מחדל `confirmed`) וזמן יצירה | `initialize_database()` בקובץ `restaurant_db.py` |
| פונקציות הזמנה וביטול | `book_reservation()` שומרת ומחזירה מספר הזמנה. `cancel_reservation()` משנה את הסטטוס ל-`cancelled` ולא מוחקת את השורה. `get_reservations()` מחזירה הזמנות פעילות | `restaurant_db.py` |
| סיווג ההודעה | ה-LLM בוחר אחת מחמש קטגוריות: `reservation`, `cancellation`, `menu`, `hours`, `general`. תשובה לא תקינה הופכת ל-`general` | `classify_question()` בקובץ `restaurant_chatbot.py` |
| חילוץ פרטי ההזמנה | ה-LLM מחזיר JSON עם שם, תאריך, שעה, מספר סועדים ופרטי קשר. אם חסר פרט חובה, הבוט מבקש אותו | `_handle_reservation()` |
| ביטול הזמנה | הבוט מוצא את מספר ההזמנה בהודעה ומבטל אותה | `_handle_cancellation()` |
| שליחה ל-n8n | הודעת POST גם בהזמנה וגם בביטול. אם n8n לא זמין, הצ'אט ממשיך לעבוד | `_notify_n8n()` |

**תוספות שלי מעבר לדרישות:**

- הבוט יודע מה התאריך היום, ולכן "tomorrow" נשמר כתאריך מלא.
- ביטול של מספר שלא קיים מחזיר הודעה מתאימה, ולא נשלח ל-n8n.
- המפתח הסודי נקרא מקובץ `.env` ולא כתוב בקוד.

### הדגמה: הזמנה וביטול

![הדגמת הצ'אט](screenshots/1_chat_demo.png)

## חלק 2: ה-Workflow ב-n8n

הקובץ המלא: `n8n_workflow.json`

![ה-Workflow](screenshots/2_n8n_workflow.png)

| דרישה | איך עניתי עליה |
|---|---|
| Webhook שמקבל נתונים | שיטה `POST`, נתיב `restaurant`, ללא אימות |
| פיצול לשני מסלולים | צומת If בודק אם `{{ $json.body.event }}` שווה ל-`reservation` |
| הודעה שונה לכל מסלול | שני צמתים מסוג Respond to Webhook, כל אחד עם טקסט משלו |

ההודעות:

</div>

```
New reservation #2: Dani, party of 3, 2026-12-26 at 20:00
Reservation #2 has been cancelled
```

<div dir="rtl">

**הזמנה עוברת במסלול true:**

![הרצת הזמנה](screenshots/3_execution_reservation.png)

**ביטול עובר במסלול false:**

![הרצת ביטול](screenshots/4_execution_cancellation.png)

## הקבצים

| קובץ | תפקיד |
|---|---|
| `restaurant_chatbot_app.py` | הצ'אט בדפדפן (Gradio) |
| `main.py` | הצ'אט בטרמינל |
| `restaurant_chatbot.py` | סיווג, חילוץ פרטים ושליחה ל-n8n |
| `restaurant_db.py` | טבלאות ופעולות SQLite |
| `n8n_workflow.json` | ה-Workflow לייבוא ל-n8n |
| `.env.example` | דוגמה לקובץ ההגדרות |

## איך מריצים

1. מפעילים את n8n:

</div>

```
docker run -d --name n8n -p 5678:5678 -v n8n_data:/home/node/.n8n n8nio/n8n
```

<div dir="rtl">

2. נכנסים ל-`http://localhost:5678`, מייבאים את `n8n_workflow.json` ולוחצים Publish.
3. מעתיקים את `.env.example` לקובץ בשם `.env` וממלאים מפתח של Google Gemini.
4. מתקינים ומפעילים:

</div>

```
pip install -r requirements.txt
python restaurant_chatbot_app.py
```

<div dir="rtl">

5. פותחים את `http://127.0.0.1:7860` וכותבים, למשל: `Table for 3 tomorrow at 20:00, my name is Dani`

</div>
