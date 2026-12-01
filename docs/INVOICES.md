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
- מייל (1.12.2026): חיבור ה-Gmail הוחלף לתיבה הנכונה. ייבוא ראשון ל-90 יום: 38 חשבוניות (Supabase, Vercel, Anthropic, ElevenLabs, Hedra, xAI, Railway, Google Workspace/Cloud). GitHub: לא נמצאו חשבוניות בתיבה. Green API (PayPro): הסכום רק בקישור חיצוני, לא יובא. חשבוניות Vercel בכרטיס מאוקטובר ואילך לא מיובאות מהמייל כי השימוש כבר נמשך מה-API.

## ריצה מתוזמנת
משימה מתוזמנת בחשבון ה-Claude של הבעלים רצה אחת לשבוע: מושכת מ-Vercel (API) ומה-Gmail, שולחת ל-import, ומדווחת כמה נוספו. הדרישה היחידה: חיבור ה-Gmail ב-claude.ai צריך להיות של תיבת הדואר שמקבלת את החשבוניות (`lironbek88@gmail.com`). כרגע החיבור הוא לתיבה `7015gdud@gmail.com`, ולכן ערוץ המייל ריק עד שהחיבור יוחלף.

## הטקסט למשימה המתוזמנת ב-claude.ai
יוצרים ב-claude.ai משימה מתוזמנת (Routine) שבועית, מסמנים בה את המחברים **Gmail** ו-**Vercel**, ומדביקים את ההנחיה הזו (להחליף את `<REPORT_TOKEN>` בטוקן הדיווח של המרחב "חיוב ושירות", שמתקבל מכפתור "טוקן דיווח" במרחב או מ-`POST /cc/workspaces/<ws>/report-token`):

```
You are the weekly vendor-invoice importer for the Control Center billing module (API https://master-auto-api.vercel.app). Find every vendor invoice/receipt email of the last 45 days in the connected Gmail mailbox and import it as an expense. Work autonomously; finish with a short Hebrew summary.
1. Search Gmail with each query (add newer_than:45d) and read every matching thread in full to extract amount, currency, invoice date, invoice number, vendor, org/project name and the message viewUrl:
   from:supabase.com (invoice OR receipt OR payment) | from:vercel.com (invoice OR receipt) | (from:anthropic.com OR from:stripe.com OR from:claude.com) (receipt OR invoice OR payment) | from:github.com (receipt OR invoice OR payment) | from:openai.com (receipt OR invoice) | subject:(invoice OR receipt OR חשבונית OR קבלה) -from:supabase.com -from:vercel.com -from:anthropic.com -from:stripe.com -from:github.com
   If `newer_than:7d` returns no threads at all, the connector is linked to the wrong mailbox: stop and report exactly that.
2. Build one item per invoice message: {"workspace_id":"ws_537ca9c4f75f4fc9","items":[{"external_id":"<gmail message id>","vendor":"supabase|vercel|anthropic|github|openai|<sender domain>","name":"Supabase Pro – <org>","amount":25,"currency":"USD","expense_date":"YYYY-MM-DD","invoice_number":"...","url":"<viewUrl>","project_hint":"<project/org if any>","description":"<one line>","source":"gmail"}]}
   Vercel usage is already pulled by the server from the API; include Vercel emails only when they carry an invoice number.
3. POST it to https://master-auto-api.vercel.app/billing/expenses/import/external with headers Content-Type: application/json and X-Report-Token: <REPORT_TOKEN>. The import is idempotent. If *.vercel.app is unreachable from your environment, use the Vercel connector: create a sandbox (create_sandboxes_v4, teamId team_yDRGpjwRRbNYo89s6eLFJpGm, projectId prj_RqDNVTcbmEFnwCj2f0HUAfoP9sYd, networkPolicy mode allow-all, persistent false, timeout 600000) and run `node -e` with fetch() for the POST, then read the command logs.
4. Report in Hebrew: invoices found per vendor, inserted vs skipped, errors, and anything that looked like an invoice but could not be parsed (subject + date).
```

## ידני
אפשר תמיד להוסיף הוצאה ידנית בדף "הוצאות", או לייבא קובץ דרך אותו endpoint.
