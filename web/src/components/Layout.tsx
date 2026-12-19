import { useEffect, useState, type ReactNode } from 'react'
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { Activity, BarChart3, Bell, BookOpen, Bot, Boxes, Building2, ChevronDown, Clock, ClipboardList, Coins, Eye, FolderKanban, Inbox, KeyRound, LayoutDashboard, Layers, Link2, LogOut, MessageCircle, Package, Receipt, Search, Settings, Shield, ShieldCheck, Sparkles, UserCog, Users, Vault, Wallet, Wrench } from 'lucide-react'
import { api } from '../api'
import { useAuth } from '../auth'
import { role, t } from '../i18n'
import { useWorkspace } from '../workspace'

type Item = { to: string; label: string; icon: typeof LayoutDashboard; end?: boolean; tint: string }
type Group = { title: string; items: Item[]; more?: boolean }

// Grouped by what Liron looks for, not by module: home, projects, money, customers, the office, and the rest under "עוד".
const groups: Group[] = [
  { title: '', items: [
    { to: '/', label: 'בית', icon: LayoutDashboard, end: true, tint: 'bg-indigo-100 text-indigo-600' },
  ] },
  { title: 'פרויקטים', items: [
    { to: '/projects', label: 'כל הפרויקטים', icon: FolderKanban, tint: 'bg-teal-100 text-teal-700' },
    { to: '/sessions', label: 'סשנים', icon: Activity, tint: 'bg-sky-100 text-sky-700' },
    { to: '/alerts', label: 'התראות', icon: Bell, tint: 'bg-orange-100 text-orange-600' },
    { to: '/inbox', label: 'תיבת מיון', icon: Inbox, tint: 'bg-rose-100 text-rose-600' },
  ] },
  { title: 'כסף', items: [
    { to: '/money', label: 'תמונת כסף', icon: Wallet, tint: 'bg-emerald-100 text-emerald-700' },
    { to: '/billing/charges', label: 'חיובים', icon: Receipt, tint: 'bg-indigo-100 text-indigo-700' },
    { to: '/billing/expenses', label: 'הוצאות', icon: Receipt, tint: 'bg-rose-100 text-rose-600' },
    { to: '/costs', label: 'עלויות ענן ו־AI', icon: Coins, tint: 'bg-amber-100 text-amber-700' },
    { to: '/billing/reports/hours', label: 'דוח שעות', icon: Clock, tint: 'bg-cyan-100 text-cyan-700' },
  ] },
  { title: 'לקוחות ושירות', items: [
    { to: '/billing/customers', label: 'לקוחות', icon: Users, tint: 'bg-teal-100 text-teal-700' },
    { to: '/billing/tickets', label: 'קריאות שירות', icon: Wrench, tint: 'bg-amber-100 text-amber-700' },
    { to: '/billing/activities', label: 'פעילויות', icon: Activity, tint: 'bg-sky-100 text-sky-700' },
    { to: '/billing/knowledge', label: 'מאגר ידע', icon: BookOpen, tint: 'bg-fuchsia-100 text-fuchsia-700' },
  ] },
  { title: 'המשרד וסוכנים', items: [
    { to: '/office', label: 'המשרד', icon: Building2, tint: 'bg-orange-100 text-orange-600' },
    { to: '/agent-chat/telm', label: 'תלם (צ׳אט)', icon: MessageCircle, tint: 'bg-teal-100 text-teal-700' },
    { to: '/agents', label: 'סוכנים ובוטים', icon: Bot, tint: 'bg-cyan-100 text-cyan-700' },
  ] },
  { title: 'עוד', more: true, items: [
    { to: '/billing', label: 'לוח חיוב', icon: LayoutDashboard, end: true, tint: 'bg-emerald-100 text-emerald-700' },
    { to: '/billing/catalog', label: 'מוצרים ושירותים', icon: Package, tint: 'bg-violet-100 text-violet-700' },
    { to: '/billing/employees', label: 'עובדים', icon: UserCog, tint: 'bg-orange-100 text-orange-600' },
    { to: '/billing/settings', label: 'הגדרות חיוב', icon: Settings, tint: 'bg-slate-200 text-slate-700' },
    { to: '/assets', label: 'קטלוג נכסים', icon: Boxes, tint: 'bg-violet-100 text-violet-700' },
    { to: '/usage', label: 'אנליטיקות', icon: BarChart3, tint: 'bg-fuchsia-100 text-fuchsia-700' },
    { to: '/connections', label: 'אינטגרציות', icon: Link2, tint: 'bg-amber-100 text-amber-700' },
    { to: '/workspaces', label: 'תחומים (מרחבים)', icon: Layers, tint: 'bg-indigo-100 text-indigo-700' },
    { to: '/users', label: 'משתמשים', icon: Users, tint: 'bg-emerald-100 text-emerald-700' },
    { to: '/security', label: 'סקרי אבטחה', icon: ShieldCheck, end: true, tint: 'bg-indigo-100 text-indigo-600' },
    { to: '/security/projects', label: 'אבטחה: פרויקטים', icon: FolderKanban, tint: 'bg-teal-100 text-teal-700' },
    { to: '/security/runs', label: 'אבטחה: ריצות', icon: Activity, tint: 'bg-sky-100 text-sky-700' },
    { to: '/security/findings', label: 'אבטחה: ממצאים', icon: ShieldCheck, tint: 'bg-rose-100 text-rose-600' },
    { to: '/security/evidence', label: 'כספת ראיות', icon: Vault, tint: 'bg-violet-100 text-violet-700' },
    { to: '/security/reports', label: 'דוחות אבטחה', icon: ClipboardList, tint: 'bg-amber-100 text-amber-700' },
    { to: '/security/audit', label: 'ביקורת', icon: ClipboardList, tint: 'bg-slate-100 text-slate-600' },
  ] },
]
const allItems = groups.flatMap(g => g.items)

function Nav({ items }: { items: Item[] }) {
  return <>{items.map(({ to, label, icon: Icon, end, tint }) => (
    <NavLink key={to} to={to} end={end} className={({ isActive }) => `nav-item ${isActive ? 'nav-item-active' : ''}`}>
      <span className={`grid h-8 w-8 place-items-center rounded-lg ${tint}`}><Icon className="h-4 w-4" /></span> {label}
    </NavLink>))}</>
}

function SideNav() {
  const { pathname } = useLocation()
  const moreItems = groups.find(g => g.more)?.items ?? []
  const inMore = moreItems.some(i => i.end ? pathname === i.to : pathname === i.to || pathname.startsWith(i.to + '/'))
    && !allItems.filter(i => !moreItems.includes(i)).some(i => i.end ? pathname === i.to : pathname === i.to || pathname.startsWith(i.to + '/'))
  const [open, setOpen] = useState(inMore)
  return <>{groups.map(g => g.more ? (
    <div key={g.title}>
      <button type="button" onClick={() => setOpen(o => !o)} aria-expanded={open || inMore} className="flex w-full items-center justify-between px-3 pb-1 pt-4 text-[11px] font-semibold uppercase tracking-wide text-slate-400 hover:text-slate-600">
        {g.title} <ChevronDown className={`h-3.5 w-3.5 transition ${open || inMore ? 'rotate-180' : ''}`} />
      </button>
      {(open || inMore) && <Nav items={g.items} />}
    </div>
  ) : (
    <div key={g.title || 'home'}>
      {g.title && <div className="px-3 pb-1 pt-4 text-[11px] font-semibold uppercase tracking-wide text-slate-400">{g.title}</div>}
      <Nav items={g.items} />
    </div>
  ))}</>
}

const areaTint: Record<string, string> = { work: 'bg-sky-500', client: 'bg-violet-500', personal: 'bg-emerald-500' }

/** The area switcher: every screen filters by the area picked here (areas are the workspaces). */
function AreaSwitcher() {
  const { workspaces, current, setCurrent } = useWorkspace()
  const areas = workspaces.filter(w => w.kind !== 'trash' && !w.archived_at)
  if (!areas.length) return null
  const chip = (active: boolean) => `inline-flex shrink-0 items-center gap-1.5 rounded-full px-3 py-1.5 text-sm transition ${active ? 'bg-slate-900 font-semibold text-white shadow-sm' : 'bg-white/80 text-slate-600 ring-1 ring-white hover:bg-white'}`
  return (
    <div className="flex items-center gap-2 overflow-x-auto px-4 pb-1 md:px-6" role="radiogroup" aria-label="תחום">
      <span className="shrink-0 text-xs font-semibold text-slate-400">תחום:</span>
      <button type="button" role="radio" aria-checked={!current} className={chip(!current)} onClick={() => setCurrent(null)}>הכל</button>
      {areas.map(w => (
        <button key={w.id} type="button" role="radio" aria-checked={current?.id === w.id} className={chip(current?.id === w.id)} onClick={() => setCurrent(w.id)}>
          <span className={`h-2 w-2 rounded-full ${areaTint[w.kind] ?? 'bg-slate-400'}`} aria-hidden="true" />{w.name}
        </button>
      ))}
    </div>
  )
}

function initials(name: string): string {
  return name.split(/[\s@._-]+/).filter(Boolean).slice(0, 2).map(s => s[0]?.toUpperCase() ?? '').join('') || '?'
}

export default function Layout({ children }: { children?: ReactNode } = {}) {
  const { me, logout } = useAuth()
  const { current } = useWorkspace()
  const nav = useNavigate()
  const [q, setQ] = useState('')
  const [alertCount, setAlertCount] = useState(0)
  useEffect(() => {
    let alive = true
    api.get<{ id: string; status: string }[]>('/cc/alerts').then(rows => alive && setAlertCount(rows.filter(a => a.status === 'open').length)).catch(() => {})
    return () => { alive = false }
  }, [current?.id])
  const viewer = me?.user.role === 'auditor' || me?.user.role === 'client' || me?.user.role === 'executive'
  const name = me?.user.display_name || me?.user.email || ''
  return (
    <div className="flex min-h-screen">
      <aside className="hidden w-64 shrink-0 flex-col border-l border-white/60 bg-white/60 backdrop-blur md:flex">
        <div className="flex items-center gap-3 px-5 py-5">
          <span className="grid h-10 w-10 place-items-center rounded-xl bg-gradient-to-br from-indigo-500 to-teal-400 text-white shadow-md"><Shield className="h-5 w-5" /></span>
          <div><div className="text-base font-bold">מרכז הבקרה</div><div className="text-xs text-slate-500">כל הפרויקטים במקום אחד</div></div>
        </div>
        <nav className="flex-1 space-y-1 overflow-y-auto px-3">
          <SideNav />
        </nav>
        <div className="m-3 rounded-2xl bg-gradient-to-br from-indigo-50 to-teal-50 p-4 ring-1 ring-white">
          <div className="flex items-center gap-2 text-sm font-semibold text-slate-800"><Sparkles className="h-4 w-4 text-indigo-500" /> צריכים עזרה?</div>
          <p className="mt-1 text-xs text-slate-500">הסוכנים יכולים לסכם, לסרוק ולהציע פעולות על כל פרויקט.</p>
          <NavLink to="/agents" className="mt-2 inline-block text-xs font-semibold text-indigo-600">← לסוכנים</NavLink>
        </div>
        <div className="border-t border-white/70 p-4 text-xs">
          <div className="font-medium text-slate-800">{name}</div>
          <div className="text-slate-500">{t(role, me?.user.role)} · {me?.organization.name}</div>
          <NavLink to="/account/password" className="mt-3 flex items-center gap-2 text-slate-600 hover:text-indigo-700"><KeyRound className="h-4 w-4" /> סיסמה וכניסה בוואטסאפ</NavLink>
          <button onClick={logout} className="mt-2 flex items-center gap-2 text-slate-600 hover:text-rose-700"><LogOut className="h-4 w-4" /> יציאה</button>
        </div>
      </aside>
      <main className="min-w-0 flex-1">
        <header className="flex items-center justify-between gap-3 px-4 py-3 md:px-6">
          <div className="flex items-center gap-2 font-bold md:hidden"><Shield className="h-5 w-5 text-indigo-600" /> מרכז הבקרה</div>
          <form className="relative hidden w-full max-w-md md:block" onSubmit={e => { e.preventDefault(); if (q.trim()) nav(`/assets?q=${encodeURIComponent(q.trim())}`) }}>
            <Search className="pointer-events-none absolute right-3 top-2.5 h-4 w-4 text-slate-400" />
            <input className="input rounded-xl border-white/70 bg-white/80 pr-9" placeholder="חיפוש פרויקט, ריפו או שירות…" value={q} onChange={e => setQ(e.target.value)} aria-label="חיפוש" />
          </form>
          <div className="flex items-center gap-2">
            {viewer && <span className="chip hidden bg-white/80 text-slate-600 ring-1 ring-white md:inline-flex"><Eye className="h-3.5 w-3.5" /> צפייה בלבד</span>}
            <NavLink to="/alerts" className="relative grid h-10 w-10 place-items-center rounded-xl bg-white/80 text-slate-600 ring-1 ring-white" aria-label="התראות">
              <Bell className="h-4 w-4" />
              {alertCount > 0 && <span className="absolute right-2 top-2 h-2 w-2 rounded-full bg-rose-500 ring-2 ring-white" />}
            </NavLink>
            <span className="hidden h-10 w-10 place-items-center rounded-full bg-gradient-to-br from-violet-400 to-indigo-500 text-sm font-bold text-white md:grid" title={name}>{initials(name)}</span>
            <button onClick={logout} className="text-sm text-slate-600 md:hidden">יציאה</button>
          </div>
        </header>
        <AreaSwitcher />
        <nav className="flex gap-1 overflow-x-auto px-2 py-1 md:hidden">
          {allItems.map(({ to, label, end }) => (
            <NavLink key={to} to={to} end={end} className={({ isActive }) => `whitespace-nowrap rounded-lg px-2 py-1 text-xs ${isActive ? 'bg-white font-semibold text-indigo-700 shadow-sm' : 'text-slate-600'}`}>{label}</NavLink>
          ))}
        </nav>
        <div className="mx-auto max-w-7xl p-4 md:p-6">{children ?? <Outlet />}</div>
      </main>
    </div>
  )
}
