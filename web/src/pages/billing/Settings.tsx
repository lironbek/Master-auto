import { useEffect, useState, type FormEvent } from 'react'
import { api } from '../../api'
import { Card, Empty, ErrorBox, Field, Spinner, Table } from '../../components/ui'
import { FirstWorkspace } from '../../components/cc'
import { useWorkspace } from '../../workspace'
import { today, type BlCustomer, type BlEmployee, type BlProduct, type BlSettings, type BlTicketSource, type BlVendorPull } from './types'

interface Fx { id: string; currency: string; rate_date: string; rate: number | string }

export default function BlSettingsPage() {
  const { workspaces, current, loading } = useWorkspace()
  const [s, setS] = useState<BlSettings | null>(null)
  const [fx, setFx] = useState<Fx[]>([])
  const [error, setError] = useState<unknown>(null)
  const [note, setNote] = useState('')
  const [imp, setImp] = useState<{ fetched: Record<string, number>; report: Record<string, { inserted: number; skipped: number; errors: number }> | null } | null>(null)
  const [impBusy, setImpBusy] = useState(false)
  const [srcs, setSrcs] = useState<BlTicketSource[]>([])
  const [editSrc, setEditSrc] = useState<BlTicketSource | null>(null)
  const [newKind, setNewKind] = useState('supabase_pg')
  const [customers, setCustomers] = useState<BlCustomer[]>([])
  const [employees, setEmployees] = useState<BlEmployee[]>([])
  const [products, setProducts] = useState<BlProduct[]>([])
  const [srcBusy, setSrcBusy] = useState(false)
  const [vend, setVend] = useState<BlVendorPull | null>(null)
  const [vendBusy, setVendBusy] = useState(false)
  const ws = current?.id || workspaces[0]?.id
  const load = () => Promise.all([api.get<BlSettings>(`/billing/settings?workspace_id=${ws}`), api.get<Fx[]>('/billing/fx'), api.get<BlTicketSource[]>(`/billing/sources?workspace_id=${ws}`),
    api.get<BlCustomer[]>(`/billing/customers?workspace_id=${ws}`), api.get<BlEmployee[]>(`/billing/employees?workspace_id=${ws}`), api.get<BlProduct[]>(`/billing/products?workspace_id=${ws}`), api.get<BlVendorPull>(`/billing/vendors?workspace_id=${ws}`)])
    .then(([a, b, c, d, e, f, g]) => { setS(a); setFx(b); setSrcs(Array.isArray(c) ? c : []); setCustomers(d); setEmployees(e); setProducts(f); setVend(g) }).catch(setError)
  useEffect(() => { if (ws) load() }, [ws])
  if (loading) return <Spinner />
  if (workspaces.length === 0) return <FirstWorkspace />
  async function save(e: FormEvent) {
    e.preventDefault(); const fd = new FormData(e.target as HTMLFormElement)
    try {
      await api.put(`/billing/settings?workspace_id=${ws}`, { vat_pct: Number(fd.get('vat_pct')), hourly_rate: Number(fd.get('hourly_rate')), ticket_prefix: fd.get('ticket_prefix'), tickets_closed_before: String(fd.get('tickets_closed_before') ?? ''), fx_defaults: { USD: Number(fd.get('usd')), EUR: Number(fd.get('eur')) },
        business: { name: fd.get('b_name'), address: fd.get('b_address'), vat_id: fd.get('b_vat'), phone: fd.get('b_phone'), email: fd.get('b_email') } })
      setNote('ההגדרות נשמרו.'); load()
    } catch (err) { setError(err) }
  }
  async function importLegacy(e: FormEvent, dry: boolean) {
    e.preventDefault(); const fd = new FormData((e.target as HTMLElement).closest('form') as HTMLFormElement); setImpBusy(true)
    try {
      const r = await api.post<{ fetched: Record<string, number>; report: Record<string, { inserted: number; skipped: number; errors: number }> | null }>('/billing/import/supabase',
        { workspace_id: ws, supabase_url: fd.get('supabase_url'), anon_key: fd.get('anon_key'), email: fd.get('email'), password: fd.get('password'), dry_run: dry })
      setImp(r); setError(null)
    } catch (err) { setError(err) } finally { setImpBusy(false) }
  }
  async function saveSource(e: FormEvent) {
    e.preventDefault(); const fd = new FormData(e.target as HTMLFormElement); setSrcBusy(true)
    try {
      await api.put<BlTicketSource>(`/billing/sources?workspace_id=${ws}${editSrc ? `&source_id=${editSrc.id}` : ''}`, { kind: fd.get('kind'), name: fd.get('name'), dsn: fd.get('dsn') || undefined, supplier_name: fd.get('supplier_name'), customer_id: fd.get('customer_id'), employee_id: fd.get('employee_id') || null, product_id: fd.get('product_id') || null, group_name: fd.get('group_name') || '', enabled: fd.get('enabled') === 'on' })
      setEditSrc(null); (e.target as HTMLFormElement).reset(); setNote('מקור הקריאות נשמר.'); setError(null); load()
    } catch (err) { setError(err) } finally { setSrcBusy(false) }
  }
  async function syncSource(id?: string) {
    setSrcBusy(true)
    try {
      const r = await api.post<NonNullable<BlTicketSource['last_sync']> & { sources?: { name: string; ok: boolean; error?: string }[] }>(`/billing/sources/sync?workspace_id=${ws}${id ? `&source_id=${id}` : ''}`)
      setNote(`סונכרן: ${r?.tickets_created ?? 0} קריאות חדשות, ${r?.tickets_updated ?? 0} עודכנו${r?.linked ? `, ${r.linked} שויכו לקריאות של הלקוח` : ''}${r?.entries_created ? `, ${r.entries_created} רישומי זמן` : ''}${r?.comments_created ? `, ${r.comments_created} עדכונים מהלקוח` : ''}.`); setError(null); load()
    } catch (err) { setError(err) } finally { setSrcBusy(false) }
  }
  async function removeSource(x: BlTicketSource) {
    if (!confirm(`להסיר את המקור "${x.name || x.kind_label}"? הקריאות שכבר נמשכו נשארות.`)) return
    try { await api.del(`/billing/sources/${x.id}?workspace_id=${ws}`); load() } catch (err) { setError(err) }
  }
  async function saveVendors(e: FormEvent) {
    e.preventDefault(); const fd = new FormData(e.target as HTMLFormElement); setVendBusy(true)
    try { setVend({ ...(await api.put<BlVendorPull>(`/billing/vendors?workspace_id=${ws}`, { vercel_connection_id: fd.get('vercel_connection_id') || null })), vercel_connections: vend?.vercel_connections ?? [] }); setNote('הגדרת משיכת החשבוניות נשמרה.'); setError(null) } catch (err) { setError(err) } finally { setVendBusy(false) }
  }
  async function pullVendors() {
    setVendBusy(true)
    try { const r = await api.post<NonNullable<BlVendorPull['vercel_last_pull']>>(`/billing/vendors/pull?workspace_id=${ws}`); setNote(`Vercel: נמשכו ${r.fetched_days} ימים (${r.pending_days} עוד ממתינים), ${r.inserted} שורות חדשות, ${r.updated} עודכנו.${r.errors.length ? ' שגיאה: ' + r.errors[0] : ''}`); setError(null); load() } catch (err) { setError(err) } finally { setVendBusy(false) }
  }
  async function addFx(e: FormEvent) {
    e.preventDefault(); const fd = new FormData(e.target as HTMLFormElement)
    try { await api.post('/billing/fx', { currency: fd.get('currency'), rate_date: fd.get('rate_date'), rate: Number(fd.get('rate')) }); (e.target as HTMLFormElement).reset(); load() } catch (err) { setError(err) }
  }
  return (
    <div className="space-y-4">
      <div><h1 className="text-xl font-bold">הגדרות חיוב</h1><p className="text-sm text-slate-500">מע"מ, תעריף שעה ברירת מחדל, פרטי העסק שמודפסים בחיוב, ושערי מטבע להמרת הוצאות. ההגדרות הן לכל מרחב ({current?.name ?? workspaces[0]?.name}).</p></div>
      <ErrorBox error={error} />
      {note && <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-900" role="status">{note}</div>}
      {!s ? <Spinner /> : (
        <div className="grid gap-4 lg:grid-cols-3">
          <Card title="חיוב" className="lg:col-span-2">
            <form onSubmit={save} className="grid gap-3 md:grid-cols-3">
              <Field label="מע״מ %"><input className="input ltr" name="vat_pct" type="number" step="0.5" min={0} max={100} defaultValue={s.vat_pct} /></Field>
              <Field label="תעריף שעה ברירת מחדל (₪)" hint="כשאין תעריף ללקוח או לעובד"><input className="input ltr" name="hourly_rate" type="number" step="0.01" min={0} defaultValue={s.hourly_rate} /></Field>
              <Field label="קידומת מספר קריאה"><input className="input ltr" name="ticket_prefix" defaultValue={s.ticket_prefix} maxLength={10} /></Field>
              <Field label="שער ברירת מחדל USD"><input className="input ltr" name="usd" type="number" step="0.0001" defaultValue={s.fx_defaults.USD} /></Field>
              <Field label="שער ברירת מחדל EUR"><input className="input ltr" name="eur" type="number" step="0.0001" defaultValue={s.fx_defaults.EUR} /></Field>
              <Field label="קריאות שנפתחו לפני תאריך זה נחשבות סגורות" hint="נסגרות מיד, והסנכרון ממערכות חיצוניות לא יפתח אותן מחדש. ריק = כבוי"><input className="input ltr" name="tickets_closed_before" type="date" defaultValue={s.tickets_closed_before ?? ''} /></Field>
              <div className="md:col-span-3 mt-2 text-sm font-semibold text-slate-700">פרטי העסק (מודפסים בחיוב ובדוחות)</div>
              <Field label="שם העסק"><input className="input" name="b_name" defaultValue={s.business.name ?? ''} /></Field>
              <Field label="ח.פ. / ע.מ."><input className="input ltr" name="b_vat" defaultValue={s.business.vat_id ?? ''} /></Field>
              <Field label="טלפון"><input className="input ltr" name="b_phone" defaultValue={s.business.phone ?? ''} /></Field>
              <Field label="אימייל"><input className="input ltr" name="b_email" defaultValue={s.business.email ?? ''} /></Field>
              <Field label="כתובת"><input className="input" name="b_address" defaultValue={s.business.address ?? ''} /></Field>
              <div className="md:col-span-3"><button className="btn-primary">שמירה</button></div>
            </form>
          </Card>
          <Card title="שערי מטבע">
            <form onSubmit={addFx} className="mb-3 grid grid-cols-3 gap-2">
              <Field label="מטבע"><select className="input" name="currency"><option>USD</option><option>EUR</option></select></Field>
              <Field label="תאריך"><input className="input ltr" name="rate_date" type="date" defaultValue={today()} /></Field>
              <Field label="שער"><input className="input ltr" name="rate" type="number" step="0.0001" required /></Field>
              <div className="col-span-3"><button className="btn-secondary w-full justify-center">הוסף שער</button></div>
            </form>
            {fx.length === 0 ? <Empty>אין שערים. עד שיוזנו, ההמרה לפי ברירת המחדל.</Empty> : (
              <Table head={['תאריך', 'מטבע', 'שער']}>{fx.slice(0, 20).map(r => <tr key={r.id}><td className="px-3 py-1.5 text-xs ltr">{String(r.rate_date).slice(0, 10)}</td><td className="px-3 py-1.5 text-xs">{r.currency}</td><td className="px-3 py-1.5 text-xs ltr">{Number(r.rate)}</td></tr>)}</Table>
            )}
          </Card>
        </div>
      )}
      <Card title="חשבוניות ספקים → הוצאות" actions={vend?.vercel_connection_id && <button className="btn-secondary" disabled={vendBusy} onClick={pullVendors}>{vendBusy ? 'מושך…' : 'משוך עכשיו'}</button>}>
        <p className="mb-3 text-sm text-slate-500">חיובי Vercel נמשכים ישירות מהחשבון (דרך החיבור הקיים במרכז הבקרה) ונכנסים להוצאות כשורה לחודש לכל סוג שירות, עם פירוט השירותים והפרויקטים. הכל מתעדכן אוטומטית כל 15 דקות. חשבוניות Supabase, Claude ו-GitHub מגיעות מהמייל, ראו docs/INVOICES.md.</p>
        <form onSubmit={saveVendors} className="grid gap-3 md:grid-cols-3">
          <Field label="חיבור Vercel"><select className="input" name="vercel_connection_id" defaultValue={vend?.vercel_connection_id ?? ''}><option value="">כבוי</option>{(vend?.vercel_connections ?? []).map(c => <option key={c.id} value={c.id}>{c.account_label || c.id}{c.team_id ? ` · ${c.team_id}` : ''}</option>)}</select></Field>
          <div className="flex items-end"><button className="btn-primary" disabled={vendBusy}>שמירה</button></div>
          {vend?.vercel_last_pull && <div className={`flex items-end pb-2 text-xs ${vend.vercel_last_pull.ok ? 'text-emerald-700' : 'text-rose-700'}`}>משיכה אחרונה {new Date(vend.vercel_last_pull.at).toLocaleString('he-IL')}: {vend.vercel_last_pull.fetched_days} ימים, {vend.vercel_last_pull.pending_days} ממתינים, חודשים {vend.vercel_last_pull.months.join(', ')}{vend.vercel_last_pull.errors.length ? ` · ${vend.vercel_last_pull.errors[0]}` : ''}</div>}
        </form>
      </Card>
      <Card title="מקורות קריאות חיצוניים" actions={srcs.length > 0 && <button className="btn-secondary" disabled={srcBusy} onClick={() => syncSource()}>{srcBusy ? 'מסנכרן…' : 'סנכרן את כולם'}</button>}>
        <p className="mb-3 text-sm text-slate-500">שני סוגי מקורות: <b>מערכת השירות של הלקוח</b> (למשל נווה מיכאל): קריאות שהלקוח פתח ושויכו אליך כספק נמשכות לכאן, ואת הדקות אתה רושם. <b>מערכת סיקסק (קבלן משנה)</b>: קריאות השירות שסיקסק רשמו עבורך (הלקוח "בקמן ניהול פרויקטים" אצלם) נכנסות כזמן טיפול אצל הלקוח שלך: קריאה שמזכירה "קריאה #N מנווה מיכאל" מתחברת לאותה קריאה, והשאר נפתחות כקריאות משלהן, עם דקות הטכנאי. הכל מתעדכן אוטומטית כל 15 דקות, בקריאה בלבד.</p>
        {srcs.length > 0 && (
          <Table head={['מקור', 'סוג', 'שם במערכת המרוחקת', 'לקוח כאן', 'סנכרון אחרון', '']}>
            {srcs.map(x => (
              <tr key={x.id}>
                <td className="px-3 py-2 font-medium">{x.name || x.kind_label}{!x.enabled && <span className="badge mr-2 bg-slate-100 text-slate-500">כבוי</span>}</td>
                <td className="px-3 py-2 text-xs">{x.kind_label ?? x.kind}</td>
                <td className="px-3 py-2 text-xs">{x.supplier_name}</td>
                <td className="px-3 py-2 text-xs">{customers.find(c => c.id === x.customer_id)?.name ?? '—'}</td>
                <td className="px-3 py-2 text-xs">{x.last_sync ? <span className={x.last_sync.ok ? 'text-emerald-700' : 'text-rose-700'}>{new Date(x.last_sync.at).toLocaleString('he-IL')}: {x.last_sync.ok ? `${x.last_sync.fetched_tickets ?? 0} במקור, ${x.last_sync.tickets_created ?? 0} חדשות, ${x.last_sync.tickets_updated ?? 0} עודכנו${x.last_sync.linked ? `, ${x.last_sync.linked} שויכו` : ''}${x.last_sync.entries_created ? `, ${x.last_sync.entries_created} רישומי זמן` : ''}` : x.last_sync.error}</span> : 'טרם סונכרן'}</td>
                <td className="px-3 py-2 text-xs"><div className="flex gap-2"><button className="text-indigo-700" disabled={srcBusy} onClick={() => syncSource(x.id)}>סנכרן</button><button className="text-indigo-700" onClick={() => setEditSrc(x)}>עריכה</button><button className="text-rose-700" onClick={() => removeSource(x)}>הסר</button></div></td>
              </tr>
            ))}
          </Table>
        )}
        <form key={editSrc?.id ?? 'new'} onSubmit={saveSource} className="mt-4 grid gap-3 md:grid-cols-3">
          <div className="md:col-span-3 flex items-center justify-between"><h3 className="text-sm font-semibold">{editSrc ? `עריכת מקור: ${editSrc.name || editSrc.kind_label}` : 'מקור חדש'}</h3>{editSrc && <button type="button" className="text-xs text-slate-500" onClick={() => setEditSrc(null)}>ביטול</button>}</div>
          <Field label="סוג"><select className="input" name="kind" value={editSrc?.kind ?? newKind} onChange={e => { if (!editSrc) setNewKind(e.target.value) }} disabled={!!editSrc}><option value="supabase_pg">מערכת השירות של הלקוח</option><option value="siksak">מערכת סיקסק (קבלן משנה)</option></select></Field>
          <Field label="שם המקור" hint="לתצוגה בלבד"><input className="input" name="name" defaultValue={editSrc?.name ?? ''} placeholder={(editSrc?.kind ?? newKind) === 'siksak' ? 'סיקסק' : 'מערכת השירות של נווה מיכאל'} /></Field>
          <Field label="מחרוזת חיבור (postgres://…)" hint={editSrc?.dsn_masked ? `שמור: ${editSrc.dsn_masked}. השאר ריק כדי לא לשנות.` : 'משתמש לקריאה בלבד'}><input className="input ltr" name="dsn" type="password" autoComplete="off" /></Field>
          <Field label={(editSrc?.kind ?? newKind) === 'siksak' ? 'שם הלקוח שלנו במערכת סיקסק' : 'השם שלנו במערכת הלקוח'} hint={(editSrc?.kind ?? newKind) === 'siksak' ? 'למשל: בקמן ניהול פרויקטים' : 'בדיוק כמו שמופיע שם כספק'}><input className="input" name="supplier_name" defaultValue={editSrc?.supplier_name ?? ((editSrc?.kind ?? newKind) === 'siksak' ? 'בקמן ניהול פרויקטים' : '')} required /></Field>
          <Field label="לקוח כאן" hint={(editSrc?.kind ?? newKind) === 'siksak' ? 'הלקוח שהעבודה נעשתה אצלו (נווה מיכאל)' : undefined}><select className="input" name="customer_id" defaultValue={editSrc?.customer_id ?? ''} required><option value="">בחר</option>{customers.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}</select></Field>
          <Field label="מטפל ברירת מחדל" hint={(editSrc?.kind ?? newKind) === 'siksak' ? 'לקריאות בלי טכנאי; לטכנאים נפתחים עובדים אוטומטית' : undefined}><select className="input" name="employee_id" defaultValue={editSrc?.employee_id ?? ''}><option value="">ללא</option>{employees.map(e => <option key={e.id} value={e.id}>{e.name}</option>)}</select></Field>
          <Field label="מוצר"><select className="input" name="product_id" defaultValue={editSrc?.product_id ?? ''}><option value="">ללא</option>{products.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}</select></Field>
          {(editSrc?.kind ?? newKind) === 'siksak' && <Field label="קטגוריה לקריאות שנפתחות מהמקור"><input className="input" name="group_name" defaultValue={editSrc?.group_name ?? 'סיקסק (קבלן משנה)'} /></Field>}
          <label className="flex items-end gap-2 pb-2 text-sm"><input type="checkbox" name="enabled" defaultChecked={editSrc?.enabled ?? true} /> סנכרון אוטומטי פעיל</label>
          <div className="md:col-span-3"><button className="btn-primary" disabled={srcBusy}>{editSrc ? 'שמירה' : 'הוספת מקור'}</button></div>
        </form>
      </Card>
      <Card title="ייבוא מהמערכת הישנה (Lovable + Supabase)">
        <p className="mb-3 text-sm text-slate-500">כתובת הפרויקט ומפתח ה-anon נמצאים בקוד האפליקציה הישנה (src/integrations/supabase/client.ts). ההתחברות היא במשתמש שלך במערכת הישנה. הפרטים לא נשמרים; אפשר להריץ שוב בכל עת ורק שורות חדשות ייכנסו.</p>
        <form onSubmit={e => importLegacy(e, false)} className="grid gap-3 md:grid-cols-4">
          <Field label="כתובת Supabase"><input className="input ltr" name="supabase_url" placeholder="https://xxxx.supabase.co" required /></Field>
          <Field label="מפתח anon"><input className="input ltr" name="anon_key" required /></Field>
          <Field label="אימייל במערכת הישנה"><input className="input ltr" name="email" type="email" required /></Field>
          <Field label="סיסמה"><input className="input ltr" name="password" type="password" required /></Field>
          <div className="md:col-span-4 flex gap-2">
            <button type="button" className="btn-secondary" disabled={impBusy} onClick={e => importLegacy(e as unknown as FormEvent, true)}>בדיקה (ספירה בלבד)</button>
            <button className="btn-primary" disabled={impBusy}>{impBusy ? 'מייבא…' : 'ייבוא'}</button>
          </div>
        </form>
        {imp && (
          <Table head={['טבלה', 'נמצאו במקור', 'נוספו', 'דולגו (כבר קיימים)', 'שגיאות']}>
            {Object.entries(imp.fetched).map(([k, n]) => <tr key={k}><td className="px-3 py-1.5 text-xs ltr">{k}</td><td className="px-3 py-1.5 text-xs">{n}</td><td className="px-3 py-1.5 text-xs">{imp.report?.[k]?.inserted ?? '—'}</td><td className="px-3 py-1.5 text-xs">{imp.report?.[k]?.skipped ?? '—'}</td><td className="px-3 py-1.5 text-xs">{imp.report?.[k]?.errors ? <span className="text-rose-700">{imp.report[k].errors}</span> : imp.report ? 0 : '—'}</td></tr>)}
          </Table>
        )}
      </Card>
    </div>
  )
}
