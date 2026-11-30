import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api } from '../../api'
import { Card, Empty, ErrorBox, Field, Spinner, Stat, Table } from '../../components/ui'
import { fmtDate, metricLabel, qty, t, usageProvider } from '../../i18n'
import { BrandTile } from '../../components/brand'
import { BrandTile as ProviderTile } from '../../components/brand'
import { chargeStatus, chargeTone, customerStatus, hhmm, ils, periodLabel, ticketStatus, ticketStatusTone, type BlCustomerDetail, type BlFinding, type BlProduct, type BlService } from './types'
import { fmtRel } from '../../i18n'

type Tab = 'subs' | 'projects' | 'tickets' | 'charges' | 'usage' | 'edit'

export default function BlCustomer() {
  const { id } = useParams()
  const [d, setD] = useState<BlCustomerDetail | null>(null)
  const [products, setProducts] = useState<BlProduct[]>([])
  const [services, setServices] = useState<BlService[]>([])
  const [error, setError] = useState<unknown>(null)
  const [tab, setTab] = useState<Tab>('subs')
  const [kind, setKind] = useState<'product' | 'service'>('product')
  const load = useCallback(() => api.get<BlCustomerDetail>(`/billing/customers/${id}/detail`).then(setD).catch(setError), [id])
  useEffect(() => { load() }, [load])
  useEffect(() => {
    if (!d) return
    const ws = `?workspace_id=${d.customer.workspace_id}`
    Promise.all([api.get<BlProduct[]>(`/billing/products${ws}`), api.get<BlService[]>(`/billing/services${ws}`)]).then(([p, s]) => { setProducts(p); setServices(s) }).catch(setError)
  }, [d?.customer.workspace_id])
  if (error && !d) return <ErrorBox error={error} />
  if (!d) return <Spinner />
  const c = d.customer

  async function addSub(e: FormEvent) {
    e.preventDefault(); const fd = new FormData(e.target as HTMLFormElement)
    const body: Record<string, unknown> = { customer_id: id, kind, valid_from: fd.get('valid_from') || undefined, valid_until: fd.get('valid_until') || undefined }
    if (kind === 'product') { body.product_id = fd.get('product_id'); body.user_count = Number(fd.get('user_count') || 0); body.light_user_count = Number(fd.get('light_user_count') || 0) }
    else { body.service_id = fd.get('service_id'); body.quantity = Number(fd.get('quantity') || 1) }
    try { await api.post('/billing/subscriptions', body); (e.target as HTMLFormElement).reset(); load() } catch (err) { setError(err) }
  }
  async function endSub(subId: string) {
    try { await api.patch(`/billing/subscriptions/${subId}`, { valid_until: new Date().toISOString().slice(0, 10) }); load() } catch (err) { setError(err) }
  }
  async function removeSub(subId: string) {
    if (!confirm('למחוק את המנוי? אם כבר חויב, עדיף לסיים אותו עם תאריך.')) return
    try { await api.del(`/billing/subscriptions/${subId}`); load() } catch (err) { setError(err) }
  }
  async function save(e: FormEvent) {
    e.preventDefault(); const fd = new FormData(e.target as HTMLFormElement)
    try {
      await api.patch(`/billing/customers/${id}`, { name: fd.get('name'), contact_person: fd.get('contact_person'), email: fd.get('email'), phone: fd.get('phone'), address: fd.get('address'), status: fd.get('status'), payment_method: fd.get('payment_method'), vat_id: fd.get('vat_id'), notes: fd.get('notes'), bill_hours: fd.get('bill_hours') === 'on', hourly_rate: fd.get('hourly_rate') ? Number(fd.get('hourly_rate')) : undefined })
      setTab('subs'); load()
    } catch (err) { setError(err) }
  }
  async function generate() {
    try { const r = await api.post<{ created: number; updated: number }>('/billing/charges/generate', { workspace_id: c.workspace_id, period: new Date().toISOString().slice(0, 7), customer_id: id }); alert(`נוצרו ${r.created}, עודכנו ${r.updated} חיובים לחודש הנוכחי`); load() } catch (err) { setError(err) }
  }
  const live = d.subscriptions.filter(s => !s.valid_until || s.valid_until >= new Date().toISOString().slice(0, 10))
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <Link to="/billing/customers" className="text-xs text-indigo-600">← לכל הלקוחות</Link>
          <h1 className="flex items-center gap-3 text-xl font-bold">{c.name} <span className="badge bg-slate-100 text-slate-700">{customerStatus[c.status] ?? c.status}</span>{c.bill_hours && <span className="badge bg-sky-100 text-sky-800">חיוב לפי שעות</span>}</h1>
          <p className="text-sm text-slate-500">{c.contact_person}{c.phone ? ` · ${c.phone}` : ''}{c.email ? ` · ${c.email}` : ''}{c.address ? ` · ${c.address}` : ''}</p>
        </div>
        <div className="flex gap-2"><Link to={`/billing/tickets?new=1&customer=${c.id}`} className="btn-secondary">קריאה חדשה</Link><button className="btn-primary" onClick={generate}>הפק חיוב לחודש הנוכחי</button></div>
      </div>
      <ErrorBox error={error} />
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="משתמשים פעילים" value={live.filter(s => s.kind === 'product').reduce((a, s) => a + s.user_count, 0)} hint={`${live.length} מנויים`} />
        <Stat label="קריאות פתוחות" value={c.open_tickets ?? 0} tone={c.open_tickets ? 'amber' : 'slate'} />
        <Stat label="שעות טיפול החודש" value={hhmm(d.hours_month)} />
        <Stat label="ממתין לתשלום" value={ils(c.unpaid)} tone={c.unpaid ? 'rose' : 'slate'} />
      </div>
      <InsightsCard d={d} onAction={a => { if (a.kind === 'generate') generate(); else if (a.kind === 'edit') setTab('edit'); else if (a.kind === 'subs') setTab('subs'); else if (a.kind === 'tickets') setTab('tickets'); else if (a.kind === 'charges') setTab('charges'); else if (a.kind === 'ticket' && a.ticket_id) window.location.href = `/billing/tickets/${a.ticket_id}` }} />
      <div className="flex flex-wrap gap-2">{([['subs', 'מנויים'], ['projects', `פרויקטים (${d.projects.length})`], ['tickets', `קריאות (${d.tickets.length})`], ['charges', 'חיובים'], ['usage', 'שימוש API'], ['edit', 'עריכה']] as [Tab, string][]).map(([k, l]) => <button key={k} className={`btn-secondary ${tab === k ? '!bg-slate-800 !text-white' : ''}`} onClick={() => setTab(k)}>{l}</button>)}</div>

      {tab === 'subs' && (
        <div className="grid gap-4 lg:grid-cols-3">
          <Card title="מנויים" className="lg:col-span-2">
            {d.subscriptions.length === 0 ? <Empty>אין מנויים. הוסף מוצר או שירות מהטופס.</Empty> : (
              <Table head={['מוצר / שירות', 'משתמשים', 'Light / כמות', 'מתאריך', 'עד תאריך', '']}>
                {d.subscriptions.map(s => (
                  <tr key={s.id} className={s.valid_until && s.valid_until < new Date().toISOString().slice(0, 10) ? 'opacity-50' : ''}>
                    <td className="px-3 py-2 font-medium">{s.kind === 'product' ? s.product_name : s.service_name}<div className="text-xs text-slate-500">{s.kind === 'product' ? 'מוצר' : 'שירות'}</div></td>
                    <td className="px-3 py-2 text-sm">{s.kind === 'product' ? s.user_count : '—'}</td>
                    <td className="px-3 py-2 text-sm">{s.kind === 'product' ? s.light_user_count : Number(s.quantity)}</td>
                    <td className="px-3 py-2 text-xs ltr">{String(s.valid_from).slice(0, 10)}</td>
                    <td className="px-3 py-2 text-xs ltr">{s.valid_until ? String(s.valid_until).slice(0, 10) : 'פעיל'}</td>
                    <td className="px-3 py-2 text-xs"><div className="flex gap-2">{!s.valid_until && <button className="text-amber-700" onClick={() => endSub(s.id)}>סיים היום</button>}<button className="text-rose-700" onClick={() => removeSub(s.id)}>מחק</button></div></td>
                  </tr>
                ))}
              </Table>
            )}
          </Card>
          <Card title="הוספת מנוי">
            <form onSubmit={addSub} className="space-y-3">
              <div className="flex gap-2">{(['product', 'service'] as const).map(k => <button type="button" key={k} className={`btn-secondary flex-1 ${kind === k ? '!bg-slate-800 !text-white' : ''}`} onClick={() => setKind(k)}>{k === 'product' ? 'מוצר' : 'שירות'}</button>)}</div>
              {kind === 'product' ? (
                <>
                  <Field label="מוצר"><select className="input" name="product_id" required>{products.map(p => <option key={p.id} value={p.id}>{p.name} · {ils(p.price)} למשתמש</option>)}</select></Field>
                  <div className="grid grid-cols-2 gap-2"><Field label="משתמשים"><input className="input ltr" name="user_count" type="number" min={0} defaultValue={1} /></Field><Field label="משתמשי Light"><input className="input ltr" name="light_user_count" type="number" min={0} defaultValue={0} /></Field></div>
                </>
              ) : (
                <>
                  <Field label="שירות"><select className="input" name="service_id" required>{services.map(s => <option key={s.id} value={s.id}>{s.description} · {ils(s.price)}{s.recurring ? ' / חודש' : ' חד-פעמי'}</option>)}</select></Field>
                  <Field label="כמות"><input className="input ltr" name="quantity" type="number" min={0} step="0.5" defaultValue={1} /></Field>
                </>
              )}
              <div className="grid grid-cols-2 gap-2"><Field label="מתאריך"><input className="input ltr" name="valid_from" type="date" defaultValue={new Date().toISOString().slice(0, 10)} /></Field><Field label="עד (אופציונלי)"><input className="input ltr" name="valid_until" type="date" /></Field></div>
              <button className="btn-primary w-full justify-center" disabled={kind === 'product' ? products.length === 0 : services.length === 0}>הוספה</button>
              {(kind === 'product' ? products.length === 0 : services.length === 0) && <p className="text-xs text-slate-500">אין {kind === 'product' ? 'מוצרים' : 'שירותים'} במרחב. <Link to="/billing/catalog" className="text-indigo-600">הוסף בקטלוג</Link>.</p>}
            </form>
          </Card>
        </div>
      )}

      {tab === 'projects' && (
        <Card title="הפרויקטים של הלקוח במרכז הבקרה" actions={<Link to="/projects" className="text-xs text-indigo-600">כל הפרויקטים</Link>}>
          {d.projects.length === 0 ? <Empty>אין פרויקטים משויכים. בדף פרויקט במרכז הבקרה בחר בשדה "לקוח" את הלקוח הזה, או קשר מוצר לפרויקט בקטלוג.</Empty> : (
            <ul className="divide-y divide-slate-100">{d.projects.map(pr => (
              <li key={pr.id} className="flex flex-wrap items-start gap-3 py-3">
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2"><Link to={`/projects/${pr.id}`} className="font-semibold text-indigo-700">{pr.name}</Link>
                    {pr.last_scan_grade && <span className={`badge ${pr.last_scan_grade === 'A' ? 'bg-emerald-100 text-emerald-800' : pr.last_scan_grade === 'B' ? 'bg-amber-100 text-amber-800' : 'bg-rose-100 text-rose-800'}`}>סריקה {pr.last_scan_grade}</span>}
                    {pr.last_failure ? <span className="badge bg-rose-100 text-rose-800">כשל אחרון</span> : <span className="badge bg-emerald-100 text-emerald-800">תקין</span>}
                    <span className="badge bg-slate-100 text-slate-600">{pr.via === 'client' ? 'משויך ללקוח' : 'דרך מוצר'}</span></div>
                  {pr.description && <div className="text-xs text-slate-500">{pr.description}</div>}
                  <div className="mt-1 flex flex-wrap gap-1.5">{pr.assets.map(a => <a key={a.id} href={a.url || '#'} target="_blank" rel="noopener noreferrer" className="flex items-center gap-1 rounded-lg bg-slate-50 px-2 py-1 text-xs text-slate-700 ring-1 ring-slate-100"><ProviderTile name={a.provider} size="sm" /> <bdi>{a.name}</bdi></a>)}</div>
                </div>
                <div className="text-left text-xs text-slate-500"><div>{pr.last_activity_at ? `פעילות ${fmtRel(pr.last_activity_at)}` : 'אין פעילות'}</div><div>עלות החודש {pr.cost_month_usd ? `$${pr.cost_month_usd}` : '—'}</div><div>{pr.assets.length} נכסים</div></div>
              </li>))}</ul>
          )}
        </Card>
      )}

      {tab === 'tickets' && (
        <Card title="קריאות שירות">
          {d.tickets.length === 0 ? <Empty>אין קריאות ללקוח.</Empty> : (
            <Table head={['מספר', 'כותרת', 'מטפל', 'סטטוס', 'נפתחה']}>
              {d.tickets.map(tk => <tr key={tk.id}><td className="px-3 py-2 text-xs ltr">{tk.number_label ?? tk.number}</td><td className="px-3 py-2"><Link to={`/billing/tickets/${tk.id}`} className="font-medium text-indigo-700">{tk.title}</Link></td><td className="px-3 py-2 text-sm">{tk.employee_name || '—'}</td><td className="px-3 py-2"><span className={`badge ${ticketStatusTone[tk.status]}`}>{ticketStatus[tk.status] ?? tk.status}</span></td><td className="px-3 py-2 text-xs">{fmtDate(tk.opened_at)}</td></tr>)}
            </Table>
          )}
        </Card>
      )}

      {tab === 'charges' && (
        <Card title="חיובים">
          {d.charges.length === 0 ? <Empty>אין חיובים. "הפק חיוב לחודש הנוכחי" יוצר טיוטה מהמנויים.</Empty> : (
            <Table head={['תקופה', 'סטטוס', 'לפני מע"מ', 'סה"כ', 'הופק', 'שולם']}>
              {d.charges.map(ch => <tr key={ch.id}><td className="px-3 py-2"><Link to={`/billing/charges/${ch.id}`} className="font-medium text-indigo-700">{periodLabel(ch.period)}</Link></td><td className="px-3 py-2"><span className={`badge ${chargeTone[ch.status]}`}>{chargeStatus[ch.status]}</span></td><td className="px-3 py-2 text-sm"><bdi>{ils(ch.subtotal)}</bdi></td><td className="px-3 py-2 font-semibold"><bdi>{ils(ch.total)}</bdi></td><td className="px-3 py-2 text-xs">{ch.issued_at ? fmtDate(ch.issued_at) : '—'}</td><td className="px-3 py-2 text-xs">{ch.paid_at ? fmtDate(ch.paid_at) : '—'}</td></tr>)}
            </Table>
          )}
        </Card>
      )}

      {tab === 'usage' && (
        <Card title="שימוש ב-API החודש" actions={<Link to="/usage" className="text-xs text-indigo-600">דוח שימוש מלא</Link>}>
          {!d.usage_month ? <Empty>הלקוח לא מקושר ללקוח במדידת השימוש.</Empty> : d.usage_month.by_provider.length === 0 ? <Empty>אין דיווחי שימוש החודש.</Empty> : (
            <ul className="divide-y divide-slate-100 text-sm">{d.usage_month.by_provider.map(p => <li key={p.provider} className="flex flex-wrap items-center gap-2 py-2"><BrandTile name={p.provider} size="sm" /> <span className="w-24 font-medium">{t(usageProvider, p.provider)}</span>{Object.entries(p.metrics).map(([k, v]) => <span key={k} className="badge bg-slate-100 text-slate-700"><bdi>{qty(v)}</bdi> {t(metricLabel, k)}</span>)}</li>)}</ul>
          )}
        </Card>
      )}

      {tab === 'edit' && (
        <Card title="עריכת לקוח">
          <form onSubmit={save} className="grid gap-3 md:grid-cols-3">
            <Field label="שם"><input className="input" name="name" defaultValue={c.name} required /></Field>
            <Field label="איש קשר"><input className="input" name="contact_person" defaultValue={c.contact_person} /></Field>
            <Field label="אימייל"><input className="input ltr" name="email" defaultValue={c.email} /></Field>
            <Field label="טלפון"><input className="input ltr" name="phone" defaultValue={c.phone} /></Field>
            <Field label="כתובת"><input className="input" name="address" defaultValue={c.address} /></Field>
            <Field label="סטטוס"><select className="input" name="status" defaultValue={c.status}>{Object.entries(customerStatus).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></Field>
            <Field label="אמצעי תשלום"><input className="input" name="payment_method" defaultValue={c.payment_method ?? ''} /></Field>
            <Field label="ח.פ. / ע.מ."><input className="input ltr" name="vat_id" defaultValue={c.vat_id ?? ''} /></Field>
            <Field label="תעריף שעה (₪)" hint="ריק = תעריף העובד או ברירת המחדל"><input className="input ltr" name="hourly_rate" type="number" min={0} step="0.01" defaultValue={c.hourly_rate ?? ''} /></Field>
            <label className="flex items-center gap-2 text-sm md:col-span-2"><input type="checkbox" name="bill_hours" defaultChecked={c.bill_hours} /> לחייב שעות טיפול אוטומטית בחיוב החודשי</label>
            <Field label="הערות"><textarea className="input" name="notes" rows={2} defaultValue={c.notes ?? ''} /></Field>
            <div className="md:col-span-3"><button className="btn-primary">שמירה</button></div>
          </form>
        </Card>
      )}
    </div>
  )
}


const levelTone: Record<string, string> = { warn: 'border-amber-200 bg-amber-50 text-amber-900', info: 'border-sky-200 bg-sky-50 text-sky-900', good: 'border-emerald-200 bg-emerald-50 text-emerald-900' }
function InsightsCard({ d, onAction }: { d: BlCustomerDetail; onAction: (a: NonNullable<BlFinding['action']>) => void }) {
  const m = d.insights.metrics
  const maxMin = Math.max(1, ...m.minutes_by_month.map(x => x.minutes))
  return (
    <Card title="תובנות והמלצות">
      <div className="grid gap-4 lg:grid-cols-3">
        <ul className="space-y-2 lg:col-span-2">{d.insights.findings.map((f, i) => (
          <li key={i} className={`rounded-xl border px-3 py-2 text-sm ${levelTone[f.level]}`}>
            <div className="flex flex-wrap items-center justify-between gap-2"><span className="font-semibold">{f.title}</span>{f.action && <button className="text-xs font-semibold underline" onClick={() => onAction(f.action!)}>{f.action.label}</button>}</div>
            <div className="text-xs opacity-90">{f.detail}</div>
          </li>))}</ul>
        <div className="space-y-3 text-sm">
          <div className="grid grid-cols-2 gap-2">
            <div className="rounded-xl bg-slate-50 p-2"><div className="text-[11px] text-slate-500">שעות לא מחויבות</div><div className="font-bold">{hhmm(m.unbilled_minutes)}{m.unbilled_value != null && <span className="mr-1 text-xs font-normal text-slate-500">≈ {ils(m.unbilled_value)}</span>}</div></div>
            <div className="rounded-xl bg-slate-50 p-2"><div className="text-[11px] text-slate-500">ממוצע שעות/חודש</div><div className="font-bold">{hhmm(m.avg_minutes_month)}</div></div>
            <div className="rounded-xl bg-slate-50 p-2"><div className="text-[11px] text-slate-500">זמן פתרון ממוצע</div><div className="font-bold">{m.avg_resolution_days != null ? `${m.avg_resolution_days} ימים` : '—'}</div></div>
            <div className="rounded-xl bg-slate-50 p-2"><div className="text-[11px] text-slate-500">הכנסה 6 חודשים</div><div className="font-bold">{ils(m.revenue_6m)}{m.cost_6m ? <span className="mr-1 text-xs font-normal text-slate-500">עלות {ils(m.cost_6m)}</span> : null}</div></div>
          </div>
          {m.minutes_by_month.length > 0 && <div><div className="mb-1 text-[11px] text-slate-500">שעות טיפול לפי חודש</div><div className="flex items-end gap-1" style={{ height: 48 }}>{m.minutes_by_month.map(x => <div key={x.month} className="flex-1 rounded-t bg-sky-300" style={{ height: Math.max(3, (x.minutes / maxMin) * 44) }} title={`${periodLabel(x.month)}: ${hhmm(x.minutes)}`} />)}</div></div>}
          {m.topics.length > 0 && <div><div className="mb-1 text-[11px] text-slate-500">על מה הקריאות</div><div className="flex flex-wrap gap-1">{m.topics.map(t => <span key={t.name} className="badge bg-indigo-50 text-indigo-700">{t.name} · {t.tickets}</span>)}</div></div>}
          {m.departments.length > 0 && <div><div className="mb-1 text-[11px] text-slate-500">מחלקות שפותחות הכי הרבה</div><div className="flex flex-wrap gap-1">{m.departments.slice(0, 4).map(t => <span key={t.name} className="badge bg-slate-100 text-slate-700">{t.name} · {t.tickets}</span>)}</div></div>}
        </div>
      </div>
    </Card>
  )
}
