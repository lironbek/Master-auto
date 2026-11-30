# חשבוניות ספקים → הוצאות (Supabase, Vercel, Claude, GitHub…)

הוצאות התשתית של כל הפרויקטים נכנסות למודול החיוב (דף "הוצאות", מרחב "חיוב ושירות") בשני ערוצים:

## 1. מהחשבונות עצמם (API)
- **Vercel**: השרת עצמו מושך את חיובי הצוות מ-`GET /v1/billing/charges` עם הטוקן של חיבור ה-Vercel שכבר קיים במרכז הבקרה. ההגדרה: "חיוב ושירות" → הגדרות → "חשבוניות ספקים → הוצאות" → בחירת חיבור Vercel. המשיכה רצה אוטומטית מתוך `/cc/sync/all` (כל 15 דקות) וגם בלחיצה על "משוך עכשיו" (`POST /billing/vendors/pull`). כל ריצה מביאה עד 12 ימים שעדיין לא נשמרו (60 יום אחורה), שומרת סיכום יומי ב-`bl_settings.vercel_days`, ובונה/מעדכנת **שורת הוצאה אחת לחודש לכל סוג שירות** (Vercel Functions, Subscription Licenses, Observability…) עם פירוט השירותים והפרויקטים שמאחורי הסכום. מזהה: `vercel:<team>:<YYYY-MM>:<category>`.
- **Anthropic / Supabase / GitHub**: אין API ציבורי לחשבוניות, לכן הן מגיעות מהמייל (ערוץ 2).

## 2. מהמייל (Gmail)
חיפוש בתיבה של הבעלים אחת לשבוע:

| ספק | שאילתת Gmail | מה מחלצים |
|---|---|---|
| Supabase | `from:supabase.com (invoice OR receipt)` | סכום, תאריך, מספר חשבונית, שם הארגון |
| Vercel | `from:vercel.com (invoice OR receipt)` | סכום, תאריך, מספר חשבונית, שם הצוות |
| Anthropic (Claude) | `(from:anthropic.com OR from:stripe.com) receipt` | סכום, תאריך, מספר קבלה |
| GitHub | `from:github.com (receipt OR invoice)` | סכום, תאריך |
| אחר | `subject:(invoice OR receipt OR חשבונית) newer_than:40d` | ספק, סכום, תאריך |

כל פריט נשלח ל-`POST /billing/expenses/import` (עם התחברות משתמש) או ל-`POST /billing/expenses/import/external` עם הכותרת `X-Report-Token: <טוקן הדיווח של המרחב>` (אותו טוקן שמשרת את `/cc/report`, כך שמשימה מתוזמנת לא צריכה סיסמה), עם `external_id` = מזהה ההודעה (או מזהה החיוב ב-Vercel). הייבוא **אידמפוטנטי**: אותו מזהה לא ייכנס פעמיים, ולכן אפשר למשוך חלון חופף (40 יום) בכל ריצה.

```json
{ "workspace_id": "ws_537ca9c4f75f4fc9",
  "items": [{ "external_id": "19ec…", "vendor": "supabase", "name": "Supabase Pro – lironbek's Org", "amount": 25, "currency": "USD",
              "expense_date": "2026-11-03", "invoice_number": "INV-…", "url": "https://mail.google.com/…", "project_hint": "nevemichael", "source": "gmail" }] }
```

הקטגוריה נקבעת מהספק (Supabase → דאטהבייס, Vercel → תשתית, Claude/OpenAI/GitHub → תוכנה), ההמרה לש"ח לפי שער היום, והלוגו של הספק מופיע בטבלה עם קישור לחשבונית.

## מצב נוכחי (30.11.2026)
- Vercel: מחובר ורץ. נמשכו 60 יום אחורה (אוקטובר מלא + נובמבר עד אתמול) ל-15 שורות הוצאה חודשיות במרחב "חיוב ושירות". מתעדכן אוטומטית.
- Supabase / Claude (Anthropic) / GitHub: אין להם API לחשבוניות; הערוץ היחיד הוא המייל, וחיבור ה-Gmail ב-claude.ai כרגע אינו של תיבת הדואר של הבעלים (החיפושים ריקים). ברגע שהחיבור יוחלף, המשימה המתוזמנת למטה תמשוך גם אותן.

## ריצה מתוזמנת
משימה מתוזמנת בחשבון ה-Claude של הבעלים רצה אחת לשבוע: מושכת מ-Vercel (API) ומה-Gmail, שולחת ל-import, ומדווחת כמה נוספו. הדרישה היחידה: חיבור ה-Gmail ב-claude.ai צריך להיות של תיבת הדואר שמקבלת את החשבוניות (`lironbek88@gmail.com`). כרגע החיבור הוא לתיבה `7015gdud@gmail.com`, ולכן ערוץ המייל ריק עד שהחיבור יוחלף.

## ידני
אפשר תמיד להוסיף הוצאה ידנית בדף "הוצאות", או לייבא קובץ דרך אותו endpoint.
