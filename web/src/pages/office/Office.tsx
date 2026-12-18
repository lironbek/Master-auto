import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from 'react'
import { Building2, CheckCircle2, FileText, Link2, MessageCircle, Plus, Send, Trash2, X } from 'lucide-react'
import { api, ApiError } from '../../api'
import { useAuth } from '../../auth'
import { ErrorBox, Spinner } from '../../components/ui'
import { COLORS, STATUS_HE, buildingSVG, cronHe, fmt, liveStatus } from './scene'
import type { OfficeAgent, OfficeState } from './types'

const statusTone: Record<string, { dot: string; chip: string }> = {
  running: { dot: 'bg-blue-500', chip: 'bg-blue-50 text-blue-700' },
  done: { dot: 'bg-emerald-500', chip: 'bg-emerald-50 text-emerald-700' },
  error: { dot: 'bg-rose-500', chip: 'bg-rose-50 text-rose-700' },
  idle: { dot: 'bg-slate-300', chip: 'bg-slate-100 text-slate-600' },
}
const initialsOf = (name: string) => (name || '?').trim().split(/\s+/).slice(0, 2).map(w => w[0]).join('')

type Turn = { role: 'user' | 'assistant'; content: string }

export default function Office() {
  const { me } = useAuth()
  const [state, setState] = useState<OfficeState | null>(null)
  const [error, setError] = useState<unknown>(null)
  const [missing, setMissing] = useState(false)
  const [current, setCurrent] = useState<string | null>(null)
  const [selected, setSelected] = useState<string | null>(null)
  const [chats, setChats] = useState<Record<string, Turn[]>>({})
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState('')
  const [toast, setToast] = useState('')
  const [docBusy, setDocBusy] = useState(false)
  const svgRef = useRef<SVGSVGElement>(null)
  const inRef = useRef<HTMLTextAreaElement>(null)
  const fileRef = useRef<HTMLInputElement>(null)
  const admin = !!state?.admin || me?.user.role === 'org_admin'

  const load = useCallback(async () => {
    try { setState(await api.get<OfficeState>('/office/state')); setError(null); setMissing(false) }
    catch (e) { if (e instanceof ApiError && e.status === 404) setMissing(true); else setError(e) }
  }, [])
  useEffect(() => { load(); const id = setInterval(load, 15_000); return () => clearInterval(id) }, [load])

  const floors = useMemo(() => state?.offices ?? [], [state])
  const agentsAll = useMemo(() => state?.agents ?? [], [state])
  const events = state?.events ?? []
  const docs = state?.docs ?? []
  const sel = agentsAll.find(a => a.id === selected)
  const curFloor = current && floors.some(f => f.id === current) ? current : (sel?.office_id ?? floors[0]?.id)
  const scene = useMemo(() => buildingSVG(floors, agentsAll, selected, curFloor), [floors, agentsAll, selected, curFloor])

  useEffect(() => {
    const svg = svgRef.current; if (!svg) return
    const off: (() => void)[] = []
    svg.querySelectorAll<SVGGElement>('.agent').forEach(g => {
      const click = () => setSelected(g.dataset.id ?? null)
      const key = (e: KeyboardEvent) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); click() } }
      g.addEventListener('click', click); g.addEventListener('keydown', key)
      off.push(() => { g.removeEventListener('click', click); g.removeEventListener('keydown', key) })
    })
    svg.querySelectorAll<SVGElement>('.floorTab').forEach(g => {
      const click = () => setCurrent(g.dataset.id ?? null)
      g.addEventListener('click', click); off.push(() => g.removeEventListener('click', click))
    })
    return () => off.forEach(f => f())
  }, [scene])

  const showToast = (t: string) => { setToast(t); setTimeout(() => setToast(''), 2600) }
  const fail = (e: unknown) => showToast('שגיאה: ' + (e instanceof Error ? e.message : String(e)))
  const ask = (label: string, def = '') => { const v = window.prompt(label, def); return v && v.trim() ? v.trim() : null }
  const team = agentsAll.filter(a => !a.is_manager)
  const floorsNoMgmt = floors.filter(f => f.kind !== 'management')
  const dayStart = new Date(); dayStart.setHours(0, 0, 0, 0)
  const running = team.filter(a => liveStatus(a) === 'running').length
  const errors = team.filter(a => liveStatus(a) === 'error').length
  const doneToday = events.filter(e => e.status === 'done' && Number(e.ts) >= dayStart.getTime()).length
  const floorName = (id: string | null) => floors.find(f => f.id === id)?.name ?? ''

  const addFloor = async () => { const name = ask('שם הקומה החדשה', 'קומה חדשה'); if (!name) return; try { const j = await api.post<{ id: string }>('/office/offices', { name }); setCurrent(j.id); await load(); showToast('הקומה נוספה') } catch (e) { fail(e) } }
  const renameFloor = async () => { const f = floors.find(x => x.id === curFloor); if (!f) return; const name = ask('שם חדש לקומה', f.name); if (!name) return; try { await api.patch(`/office/offices/${encodeURIComponent(f.id)}`, { name }); await load() } catch (e) { fail(e) } }
  const deleteFloor = async () => {
    const f = floors.find(x => x.id === curFloor)
    if (!f || f.kind === 'management') { showToast('את קומת ההנהלה אי אפשר למחוק'); return }
    if (floorsNoMgmt.length < 2) { showToast('חייבת להישאר לפחות קומה אחת'); return }
    if (!window.confirm(`למחוק את "${f.name}"? הסוכנים יעברו לקומה אחרת.`)) return
    try { await api.del(`/office/offices/${encodeURIComponent(f.id)}`); setCurrent(null); await load() } catch (e) { fail(e) }
  }
  const addAgent = async () => {
    const name = ask('שם הסוכן'); if (!name) return
    const role = ask('תפקיד (שורה אחת)', '') ?? ''
    const id = ask('מזהה באנגלית לדיווח (למשל sales-bot)', '') ?? undefined
    const officeId = floors.find(x => x.id === curFloor && x.kind !== 'management')?.id ?? floorsNoMgmt[0]?.id
    try { const j = await api.post<{ id: string }>('/office/agents', { name, role, id, officeId }); await load(); setSelected(j.id); showToast('הסוכן נוסף') } catch (e) { fail(e) }
  }
  const patchAgent = async (body: Record<string, unknown>, ok?: string) => { if (!sel) return; try { await api.patch(`/office/agents/${encodeURIComponent(sel.id)}`, body); await load(); if (ok) showToast(ok) } catch (e) { fail(e) } }
  const removeAgent = async () => { if (!sel || sel.is_manager) return; if (!window.confirm(`למחוק את "${sel.name}"?`)) return; try { await api.del(`/office/agents/${encodeURIComponent(sel.id)}`); setSelected(null); await load() } catch (e) { fail(e) } }
  const editSummary = () => { if (!sel) return; const s = window.prompt('מה הסוכן עושה (תיאור חופשי)', sel.summary ?? ''); if (s !== null) patchAgent({ summary: s }) }

  const addLink = async () => {
    if (!sel) return; const url = ask('כתובת הקישור (https://…)'); if (!url) return
    setDocBusy(true)
    try { const j = await api.post<{ title: string; chars: number }>('/office/docs', { agentId: sel.id, url }); await load(); showToast(`נקרא: ${j.title} (${j.chars.toLocaleString('he-IL')} תווים)`) }
    catch (e) { showToast('לא הצלחתי לקרוא: ' + (e instanceof Error ? e.message : '')) } finally { setDocBusy(false) }
  }
  const addFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0]; e.target.value = ''; if (!f || !sel) return
    if (f.size > 3 * 1024 * 1024) { showToast('הקובץ גדול מדי (עד 3MB)'); return }
    setDocBusy(true)
    try {
      const b64 = await new Promise<string>((res, rej) => { const r = new FileReader(); r.onload = () => res(String(r.result).split(',')[1] ?? ''); r.onerror = () => rej(r.error); r.readAsDataURL(f) })
      const j = await api.post<{ title: string; chars: number }>('/office/docs', { agentId: sel.id, file_name: f.name, file_b64: b64 })
      await load(); showToast(`נקרא: ${j.title} (${Number(j.chars).toLocaleString('he-IL')} תווים)`)
    } catch (er) { showToast('לא הצלחתי לקרוא: ' + (er instanceof Error ? er.message : '')) } finally { setDocBusy(false) }
  }
  const removeDoc = async (id: string | number) => { try { await api.del(`/office/docs/${id}`); await load() } catch (e) { fail(e) } }

  const send = async (e: FormEvent) => {
    e.preventDefault()
    const txt = inRef.current?.value.trim() ?? ''
    if (!sel || !txt || busy) return
    if (inRef.current) inRef.current.value = ''
    const turns: Turn[] = [...(chats[sel.id] ?? []), { role: 'user', content: txt }]
    setChats(c => ({ ...c, [sel.id]: turns })); setBusy(true); setNote('')
    try { const j = await api.post<{ text: string }>('/office/chat', { agentId: sel.id, messages: turns }); setChats(c => ({ ...c, [sel.id]: [...turns, { role: 'assistant', content: j.text }] })) }
    catch (er) { setNote(er instanceof ApiError && er.message.includes('no_api_key') ? 'הצ׳אט כבוי: חסר מפתח Anthropic בשרת.' : 'השיחה נכשלה.') }
    finally { setBusy(false) }
  }

  if (missing) return (
    <div className="card flex flex-col items-center gap-3 p-10 text-center">
      <span className="icon-tile h-14 w-14 bg-orange-100 text-orange-600"><Building2 className="h-7 w-7" /></span>
      <h1 className="text-xl font-bold text-slate-900">המשרד עוד לא מחובר לשרת</h1>
      <p className="max-w-md text-sm text-slate-500">המסך מוכן. ברגע שנתוני המשרד יחוברו למרכז הבקרה, הבניין, הסוכנים והצ׳אט יופיעו כאן.</p>
    </div>
  )
  if (!state && error) return <ErrorBox error={error} />
  if (!state) return <Spinner />

  const st = sel ? (sel.is_manager ? 'idle' : liveStatus(sel)) : 'idle'
  const selEvents = sel ? events.filter(e => e.agent_id === sel.id).slice(0, 8) : []
  const selDocs = sel ? docs.filter(d => d.agent_id === sel.id) : []
  const recent = events.slice(0, 10)
  const orderedFloors = [...floors].sort((a, b) => b.ord - a.ord)

  return (
    <div className="space-y-5">
      <ErrorBox error={error} />
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="flex items-center gap-4">
          <span className="grid h-16 w-16 place-items-center rounded-2xl bg-gradient-to-br from-orange-400 via-amber-300 to-rose-300 text-white shadow-lg"><Building2 className="h-9 w-9" /></span>
          <div>
            <h1 className="text-3xl font-extrabold tracking-tight text-slate-900">המשרד</h1>
            <p className="text-sm text-slate-500">{floors.length} קומות · {team.length} סוכנים · {running ? `${running} עובדים עכשיו` : 'שקט כרגע'}</p>
          </div>
        </div>
        {admin && <div className="flex flex-wrap gap-2">
          <button className="btn-primary" onClick={addAgent}><Plus className="h-4 w-4" /> סוכן חדש</button>
          <button className="btn-secondary" onClick={addFloor}><Plus className="h-4 w-4" /> קומה</button>
          <button className="btn-secondary" onClick={renameFloor}>שנה שם קומה</button>
          <button className="btn-secondary" onClick={deleteFloor}><Trash2 className="h-4 w-4" /> מחק קומה</button>
        </div>}
      </div>

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {[
          { label: 'עובדים עכשיו', value: running, tint: 'bg-blue-100 text-blue-700', live: running > 0 },
          { label: 'סיימו היום', value: doneToday, tint: 'bg-emerald-100 text-emerald-700' },
          { label: 'בשגיאה', value: errors, tint: errors ? 'bg-rose-100 text-rose-600' : 'bg-slate-100 text-slate-500' },
          { label: 'מקורות ידע', value: docs.length, tint: 'bg-violet-100 text-violet-700' },
        ].map(x => (
          <div key={x.label} className="tile flex items-center justify-between">
            <div><div className="text-xs text-slate-500">{x.label}</div><div className="text-2xl font-bold text-slate-900">{x.value}</div></div>
            <span className={`icon-tile ${x.tint}`}>{x.live ? <span className="live-dot h-3 w-3 rounded-full bg-blue-500" /> : <CheckCircle2 className="h-5 w-5" />}</span>
          </div>
        ))}
      </div>

      <div className="flex flex-wrap gap-2" role="tablist" aria-label="קומות">
        {orderedFloors.map(f => (
          <button key={f.id} role="tab" aria-selected={f.id === curFloor} onClick={() => setCurrent(f.id)}
            className={`chip px-3 py-1.5 text-sm ring-1 transition ${f.id === curFloor ? 'bg-slate-900 text-white ring-slate-900' : 'bg-white/80 text-slate-700 ring-white hover:bg-white'}`}>
            {f.name} <span className="opacity-60">{agentsAll.filter(a => a.office_id === f.id).length}</span>
          </button>
        ))}
      </div>

      <div className="grid gap-4 xl:grid-cols-[1fr_380px]">
        <div className="card office-scene overflow-hidden p-2">
          <svg ref={svgRef} viewBox={scene.viewBox} xmlns="http://www.w3.org/2000/svg" role="img" aria-label="הבניין" dangerouslySetInnerHTML={{ __html: scene.svg }} />
          <div className="flex flex-wrap gap-3 px-3 py-2 text-xs text-slate-600">
            {(['running', 'done', 'error', 'idle'] as const).map(s => <span key={s} className="flex items-center gap-1.5"><i className={`h-2.5 w-2.5 rounded-full ${statusTone[s].dot}`} />{STATUS_HE[s]}</span>)}
            <span className="ms-auto text-slate-400">לחץ על דמות כדי לפתוח אותה</span>
          </div>
        </div>

        <aside className="card flex flex-col gap-4 p-4 xl:sticky xl:top-4 xl:max-h-[calc(100vh-2rem)] xl:overflow-y-auto">
          {!sel ? <TeamPanel team={team} floors={floorsNoMgmt} recent={recent} agentsAll={agentsAll} onPick={setSelected} /> : <>
            <div className="flex items-center gap-3">
              <span className="grid h-11 w-11 place-items-center rounded-xl text-sm font-bold text-white" style={{ background: sel.color || COLORS[0] }}>{initialsOf(sel.name)}</span>
              <div className="min-w-0 flex-1"><div className="truncate font-bold text-slate-900">{sel.name}</div><div className="truncate text-xs text-slate-500">{sel.role}{floorName(sel.office_id) ? ` · ${floorName(sel.office_id)}` : ''}</div></div>
              <button className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100" aria-label="סגור" onClick={() => setSelected(null)}><X className="h-4 w-4" /></button>
            </div>

            {!sel.is_manager && <>
              <div className={`flex items-center gap-3 rounded-xl px-3 py-2 ${statusTone[st]?.chip ?? statusTone.idle.chip}`}>
                <i className={`h-2.5 w-2.5 rounded-full ${statusTone[st]?.dot ?? statusTone.idle.dot}`} />
                <div className="text-sm"><b>{STATUS_HE[st]}</b>{(sel.task || st === 'idle') && <span className="block text-xs opacity-80">{sel.task || 'ממתין לריצה הבאה'}</span>}</div>
              </div>
              <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1.5 text-sm">
                <dt className="text-slate-500">לו״ז</dt><dd>{cronHe(sel.schedule)}</dd>
                <dt className="text-slate-500">עדכון אחרון</dt><dd>{fmt(sel.updated_at)}</dd>
                <dt className="text-slate-500">קומה</dt>
                <dd><select className="input py-1" value={sel.office_id ?? ''} disabled={!admin} onChange={e => patchAgent({ officeId: e.target.value }, 'הסוכן עבר קומה')}>{floorsNoMgmt.map(o => <option key={o.id} value={o.id}>{o.name}</option>)}</select></dd>
                <dt className="text-slate-500">מזהה</dt><dd><code className="text-xs">{sel.id}</code></dd>
              </dl>
              {admin && <div className="flex flex-wrap gap-2">
                <button className="btn-secondary py-1.5" onClick={() => patchAgent({ status: 'idle', task: '' })}>סמן כממתין</button>
                <button className="btn-secondary py-1.5" onClick={editSummary}>ערוך תיאור</button>
                <button className="btn-secondary py-1.5 text-rose-600" onClick={removeAgent}><Trash2 className="h-4 w-4" /> מחק</button>
              </div>}
              <details className="rounded-xl bg-slate-50 px-3 py-2 text-sm"><summary className="cursor-pointer font-medium">מה הסוכן הזה עושה</summary><p className="mt-2 leading-relaxed text-slate-700">{sel.summary || '—'}</p></details>
              <div>
                <div className="mb-1.5 text-xs font-semibold text-slate-500">יומן אחרון</div>
                {selEvents.length ? <ul className="space-y-1.5 text-sm">{selEvents.map(e => <li key={e.id} className="flex gap-2"><span className={`chip shrink-0 ${statusTone[e.status]?.chip ?? ''}`}>{STATUS_HE[e.status] ?? e.status}</span><span className="min-w-0 flex-1 truncate">{e.task}</span><time className="shrink-0 text-xs text-slate-400">{fmt(e.ts)}</time></li>)}</ul>
                  : <div className="text-xs text-slate-500">עדיין אין דיווחים. הדיווח הראשון יגיע בריצה הבאה.</div>}
              </div>
            </>}
            {sel.is_manager && <TeamPanel team={team} floors={floorsNoMgmt} recent={recent} agentsAll={agentsAll} onPick={setSelected} compact />}

            <div>
              <div className="mb-1.5 text-xs font-semibold text-slate-500">מקורות ידע ({selDocs.length})</div>
              <ul className="space-y-1.5">
                {selDocs.map(d => (
                  <li key={d.id} className="flex items-center gap-2 rounded-lg bg-slate-50 px-2.5 py-1.5 text-sm">
                    {d.kind === 'link' ? <Link2 className="h-3.5 w-3.5 text-blue-500" /> : <FileText className="h-3.5 w-3.5 text-emerald-600" />}
                    {d.url ? <a href={d.url} target="_blank" rel="noreferrer" className="min-w-0 flex-1 truncate hover:underline">{d.title}</a> : <span className="min-w-0 flex-1 truncate">{d.title}</span>}
                    <span className="text-xs text-slate-400">{Number(d.chars).toLocaleString('he-IL')}</span>
                    {admin && <button className="text-slate-400 hover:text-rose-600" aria-label={`הסר ${d.title}`} onClick={() => removeDoc(d.id)}><X className="h-3.5 w-3.5" /></button>}
                  </li>
                ))}
                {!selDocs.length && <li className="text-xs text-slate-500">אין מקורות עדיין.</li>}
              </ul>
              {admin && <div className="mt-2 flex gap-2">
                <button className="btn-secondary py-1.5" onClick={addLink} disabled={docBusy}><Link2 className="h-4 w-4" /> קישור</button>
                <button className="btn-secondary py-1.5" onClick={() => fileRef.current?.click()} disabled={docBusy}><FileText className="h-4 w-4" /> קובץ</button>
                <input ref={fileRef} type="file" className="hidden" accept=".pdf,.txt,.md,.csv,.json,.html,.htm,.tsv,.xml,.yaml,.yml,.log,text/*,application/pdf" onChange={addFile} />
              </div>}
            </div>

            <div className="flex flex-col gap-2 border-t border-slate-100 pt-3">
              <div className="flex items-center gap-2 text-xs font-semibold text-slate-500"><MessageCircle className="h-3.5 w-3.5" /> {sel.is_manager ? 'שאל על מצב הצוות, מה נעשה היום, או מי נתקע' : 'דבר עם הסוכן'}</div>
              <div className="flex max-h-72 flex-col gap-2 overflow-y-auto">
                {(chats[sel.id] ?? []).map((m, i) => <div key={i} className={`max-w-[85%] whitespace-pre-wrap rounded-2xl px-3 py-2 text-sm ${m.role === 'user' ? 'self-start bg-indigo-600 text-white' : 'self-end bg-slate-100 text-slate-800'}`}>{m.content}</div>)}
                {busy && <div className="self-end rounded-2xl bg-slate-100 px-3 py-2 text-sm text-slate-500">חושב…</div>}
              </div>
              <form onSubmit={send} className="flex items-end gap-2">
                <textarea ref={inRef} rows={1} className="input min-h-[40px] resize-none" placeholder="שאל משהו…" onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); e.currentTarget.form?.requestSubmit() } }} />
                <button className="btn-primary" type="submit" disabled={busy || !state.chat} aria-label="שלח"><Send className="h-4 w-4" /></button>
              </form>
              {!state.chat && <div className="text-xs text-slate-500">הצ׳אט ייפתח אחרי שיוגדר מפתח Anthropic בשרת.</div>}
              {note && <div className="text-xs text-rose-600">{note}</div>}
            </div>
          </>}
        </aside>
      </div>

      {toast && <div className="fixed bottom-4 start-4 z-30 rounded-xl bg-slate-900 px-4 py-2 text-sm text-white shadow-lg">{toast}</div>}
    </div>
  )
}

function TeamPanel({ team, floors, recent, agentsAll, onPick, compact = false }: {
  team: OfficeAgent[]; floors: { id: string; name: string }[]; recent: OfficeState['events']; agentsAll: OfficeAgent[]; onPick: (id: string) => void; compact?: boolean
}) {
  return <>
    {!compact && <div><div className="font-bold text-slate-900">הצוות</div><div className="text-xs text-slate-500">בחר סוכן כדי לראות מה הוא עושה ולדבר איתו.</div></div>}
    <div className="space-y-3">
      {floors.map(f => {
        const people = team.filter(a => a.office_id === f.id)
        if (!people.length) return null
        return <div key={f.id}>
          <div className="mb-1 text-xs font-semibold text-slate-500">{f.name}</div>
          <ul className="space-y-1">{people.map(a => { const s = liveStatus(a); return (
            <li key={a.id}><button className="flex w-full items-center gap-2 rounded-lg bg-slate-50 px-2.5 py-1.5 text-start text-sm hover:bg-slate-100" onClick={() => onPick(a.id)}>
              <i className={`h-2.5 w-2.5 shrink-0 rounded-full ${statusTone[s]?.dot ?? statusTone.idle.dot}`} />
              <span className="min-w-0 flex-1 truncate">{a.name}</span>
              <span className="truncate text-xs text-slate-400">{s === 'running' && a.task ? a.task : STATUS_HE[s]}</span>
            </button></li>) })}</ul>
        </div>
      })}
    </div>
    <div>
      <div className="mb-1.5 text-xs font-semibold text-slate-500">מה קרה לאחרונה</div>
      {recent.length ? <ul className="space-y-1.5 text-sm">{recent.map(e => (
        <li key={e.id} className="flex gap-2"><i className={`mt-1.5 h-2 w-2 shrink-0 rounded-full ${statusTone[e.status]?.dot ?? ''}`} />
          <span className="min-w-0 flex-1"><b>{agentsAll.find(a => a.id === e.agent_id)?.name ?? e.agent_id}</b> {STATUS_HE[e.status] ?? e.status}{e.task ? ` · ${e.task}` : ''}</span>
          <time className="shrink-0 text-xs text-slate-400">{fmt(e.ts)}</time></li>))}</ul>
        : <div className="text-xs text-slate-500">עדיין אין דיווחים.</div>}
    </div>
  </>
}
