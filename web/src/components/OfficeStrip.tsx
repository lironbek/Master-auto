import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowLeft, Building2 } from 'lucide-react'
import { api } from '../api'
import { COLORS, STATUS_HE, liveStatus } from '../pages/office/scene'
import type { OfficeState } from '../pages/office/types'

const ring: Record<string, string> = { running: 'ring-blue-500', done: 'ring-emerald-500', error: 'ring-rose-500', idle: 'ring-slate-200' }
const dot: Record<string, string> = { running: 'bg-blue-500 live-dot', done: 'bg-emerald-500', error: 'bg-rose-500', idle: 'bg-slate-300' }

/** "Who is working now": the office team at a glance on the dashboard. Hidden until the office has agents. */
export default function OfficeStrip() {
  const [st, setSt] = useState<OfficeState | null>(null)
  useEffect(() => {
    let alive = true
    const load = () => api.get<OfficeState>('/office/state').then(d => alive && setSt(d)).catch(() => {})
    load(); const id = setInterval(load, 30_000)
    return () => { alive = false; clearInterval(id) }
  }, [])
  const team = (st?.agents ?? []).filter(a => !a.is_manager)
  if (!team.length) return null
  const order = { running: 0, error: 1, done: 2, idle: 3 } as Record<string, number>
  const sorted = [...team].sort((a, b) => (order[liveStatus(a)] ?? 9) - (order[liveStatus(b)] ?? 9))
  const running = team.filter(a => liveStatus(a) === 'running').length
  const errors = team.filter(a => liveStatus(a) === 'error').length
  return (
    <Link to="/office" className="tile flex flex-wrap items-center gap-4 transition hover:shadow-md">
      <div className="flex items-center gap-3">
        <span className="icon-tile bg-orange-100 text-orange-600"><Building2 className="h-5 w-5" /></span>
        <div>
          <div className="text-sm font-bold text-slate-900">מי עובד עכשיו</div>
          <div className="text-xs text-slate-500">{running ? `${running} עובדים` : 'שקט כרגע'}{errors ? ` · ${errors} בשגיאה` : ''} · {team.length} סוכנים במשרד</div>
        </div>
      </div>
      <div className="flex flex-1 flex-wrap items-center gap-2">
        {sorted.slice(0, 12).map((a, i) => { const s = liveStatus(a); return (
          <span key={a.id} className="flex items-center gap-2 rounded-full bg-white/90 py-1 pe-3 ps-1 shadow-sm ring-1 ring-white" title={`${a.name}: ${STATUS_HE[s]}${a.task ? ` · ${a.task}` : ''}`}>
            <span className={`grid h-7 w-7 place-items-center rounded-full text-[11px] font-bold text-white ring-2 ${ring[s]}`} style={{ background: a.color || COLORS[i % COLORS.length] }}>
              {a.name.trim().split(/\s+/).slice(0, 2).map(w => w[0]).join('')}
            </span>
            <span className="text-xs font-medium text-slate-700">{a.name}</span>
            <i className={`h-2 w-2 rounded-full ${dot[s]}`} />
          </span>) })}
      </div>
      <span className="flex items-center gap-1 text-xs font-semibold text-indigo-600">למשרד <ArrowLeft className="h-3.5 w-3.5" /></span>
    </Link>
  )
}
