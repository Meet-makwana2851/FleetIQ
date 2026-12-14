import { useEffect, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Activity, ArrowDownToLine, BarChart3, Boxes, BusFront, Check, ChevronDown, CircleHelp, Fuel, LayoutDashboard, LockKeyhole, LogOut, Menu, Route, ShieldCheck, Sparkles, Users, Wrench, X } from 'lucide-react'
import { api, Company, Overview } from './api'
import { AuthPage } from './features/auth/AuthPage'
import { OverviewPage } from './features/dashboard/OverviewPage'
import { DataPage } from './features/imports/DataPage'
import { DataReadinessPage } from './features/data-readiness/DataReadinessPage'
import { ReportsPage } from './features/reports/ReportsPage'
import { InsightsPage } from './features/insights/InsightsPage'
import { MasterPage } from './features/master/MasterPage'
import { TeamSecurityPage } from './features/team/TeamSecurityPage'
import { ModulePage } from './features/modules/ModulePage'
import { SettingsPage } from './features/settings/SettingsPage'
import { MarketPage } from './features/market/MarketPage'
import { DemandPage } from './features/demand/DemandPage'

function App() {
  const qc = useQueryClient()
  const [token, setToken] = useState(api.token)
  const [company, setCompany] = useState<Company | null>(null)
  const [companies, setCompanies] = useState<Company[]>([])
  const [page, setPage] = useState('Overview')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [menu, setMenu] = useState(false)
  const [switchOpen, setSwitchOpen] = useState(false)
  const [startDate, setStartDate] = useState('')
  const [endDate, setEndDate] = useState('')
  const dateParams = new URLSearchParams()
  if (startDate) dateParams.set('start_date', startDate)
  if (endDate) dateParams.set('end_date', endDate)
  const dateQuery = dateParams.toString() ? `?${dateParams.toString()}` : ''

  useEffect(() => {
    if (api.token && api.tenant) {
      setToken(api.token)
      void api.request<Company[]>('/auth/companies').then(cs => {
        setCompanies(cs)
        const active = cs.find(c => c.id === api.tenant)
        if (active) setCompany(active)
        else { api.logout(); setToken('') }
      }).catch(() => { api.logout(); setToken('') })
    }
  }, [])

  const { data: overview } = useQuery({
    queryKey: ['overview', company?.id, dateQuery],
    queryFn: () => api.request<Overview>(`/analytics/overview${dateQuery}`),
    enabled: Boolean(token && company),
  })
  const { data: imports = [] } = useQuery({
    queryKey: ['imports', company?.id],
    queryFn: () => api.request<any[]>('/imports'),
    enabled: Boolean(token && company),
  })

  const invalidateWorkspace = async () => {
    await qc.invalidateQueries({ queryKey: ['overview', company?.id] })
    await qc.invalidateQueries({ queryKey: ['imports', company?.id] })
    await qc.invalidateQueries({ queryKey: ['module-detail'] })
    await qc.invalidateQueries({ queryKey: ['master-vehicles'] })
    await qc.invalidateQueries({ queryKey: ['master-drivers'] })
    await qc.invalidateQueries({ queryKey: ['master-alerts'] })
  }

  const signIn = async (form: FormData, register: boolean) => {
    setBusy(true); setError('')
    try {
      const c = register
        ? await api.register(String(form.get('company')), String(form.get('name')), String(form.get('email')), String(form.get('password')))
        : await api.login(String(form.get('email')), String(form.get('password')))
      const cs = await api.request<Company[]>('/auth/companies')
      setCompanies(cs); setCompany(c); setToken(api.token)
      await qc.invalidateQueries()
    } catch (e: any) { setError(e.message) } finally { setBusy(false) }
  }

  const switchCompany = async (c: Company) => {
    api.select(c.id); setCompany(c); setSwitchOpen(false); setError('')
    await qc.invalidateQueries()
  }

  if (!token || !company) return <AuthPage onSubmit={signIn} busy={busy} error={error} />

  const capabilities = overview?.capabilities || []
  const moduleDefinitions: [string, string, string[]][] = [
    ['trip_analytics', 'Trips', ['total_trips', 'total_distance_km', 'total_distance_miles', 'fuel_efficiency_km_per_l', 'average_trip_mpg', 'fleet_fuel_efficiency_mpg']],
    ['fuel_analytics', 'Fuel', ['fuel_litres', 'fuel_spend_inr', 'fuel_cost_per_litre_inr', 'fuel_efficiency_km_per_l', 'fuel_purchased_gallons', 'fuel_purchase_cost_source_units']],
    ['maintenance_analytics', 'Maintenance', ['maintenance_events', 'maintenance_cost_inr', 'maintenance_cost_source_units', 'maintenance_downtime_hours']],
    ['delivery_performance', 'Delivery', ['on_time_delivery_rate', 'average_detention_minutes']],
    ['safety_analytics', 'Safety', ['safety_incidents', 'preventable_incident_rate', 'incident_claim_amount_source_units']],
    ['fleet_utilization', 'Fleet', ['active_vehicles', 'fleet_utilization_pct', 'average_utilization_ratio', 'utilization_truck_months', 'utilization_average_mpg']],
    ['driver_performance', 'Drivers', ['driver_count', 'driver_month_summaries', 'driver_average_mpg', 'driver_on_time_rate_source']],
    ['customer_analytics', 'Customers', ['customer_count']],
    ['route_analytics', 'Routes', ['route_count', 'average_route_distance_miles', 'average_route_transit_days']],
    ['financial_contribution', 'Finance', ['load_revenue_source_units', 'fuel_purchase_cost_source_units', 'maintenance_cost_source_units', 'revenue_inr', 'listed_expenses_inr', 'contribution_after_listed_costs_inr', 'net_profit_after_recorded_costs_inr']],
  ]

  const nav = [
    { name: 'Overview', icon: LayoutDashboard },
    { name: 'Data centre', icon: Boxes },
    { name: 'Data readiness', icon: ShieldCheck },
    ...(overview?.metrics.length ? [{ name: 'Demand & Traffic', icon: Activity }, { name: 'AI Insights', icon: Sparkles }] : []),
    ...moduleDefinitions
      .filter(([key, , metricKeys]) => capabilities.some(c => c.key === key && (c.status === 'available' || c.status === 'partial')) && (overview?.metrics.some(m => metricKeys.includes(m.key)) ?? false))
      .map(([, name]) => ({ name, icon: name === 'Fuel' ? Fuel : name === 'Maintenance' ? Wrench : name === 'Delivery' ? BusFront : name === 'Safety' ? ShieldCheck : name === 'Fleet' ? Boxes : name === 'Drivers' || name === 'Customers' ? Users : name === 'Routes' || name === 'Trips' ? Route : BarChart3 })),
    { name: 'Master & Alerts', icon: Boxes },
    { name: 'Market Intel', icon: Route },
    { name: 'Reports', icon: ArrowDownToLine },
    { name: 'Team & Security', icon: LockKeyhole },
    { name: 'Settings', icon: ShieldCheck },
  ]

  const upload = async (file: File) => {
    setBusy(true); setError('')
    try {
      const f = new FormData(); f.append('file', file)
      await api.request('/imports', { method: 'POST', body: f })
      await invalidateWorkspace()
      setPage('Data centre')
    } catch (e: any) { setError(e.message) } finally { setBusy(false) }
  }

  return (
    <div className="app-shell">
      <aside className={`sidebar ${menu ? 'open' : ''}`}>
        <div className="brand"><span className="brand-mark"><Activity size={19} /></span><span>fleet<span className="brand-iq">IQ</span></span><button className="mobile-close" onClick={() => setMenu(false)}><X /></button></div>
        <button className="workspace" onClick={() => setSwitchOpen(!switchOpen)}><div className="workspace-avatar">{company.name.slice(0, 1).toUpperCase()}</div><div><b>{company.name}</b><small>Transport workspace</small></div><ChevronDown size={16} /></button>
        {switchOpen && <div className="workspace-list">{companies.map(c => <button key={c.id} className={c.id === company.id ? 'selected' : ''} onClick={() => void switchCompany(c)}><span className="workspace-avatar">{c.name.slice(0, 1).toUpperCase()}</span><span><b>{c.name}</b><small>{c.role}</small></span>{c.id === company.id ? <Check size={14} /> : null}</button>)}</div>}
        <div className="nav-label">WORKSPACE</div>
        <nav>{nav.map(({ name, icon: Icon }) => <button key={name} className={`nav-item ${page === name ? 'active' : ''}`} onClick={() => { setPage(name); setMenu(false) }}><Icon size={17} />{name}{name === 'Data centre' && imports.length > 0 ? <span className="nav-count">{imports.length}</span> : null}</button>)}</nav>
        <div className="sidebar-bottom"><div className="secure-note"><ShieldCheck size={17} /><span>Company data stays isolated</span></div><button className="nav-item" onClick={() => { api.logout(); qc.clear(); setToken(''); setCompany(null); setCompanies([]) }}><LogOut size={17} />Sign out</button><div className="user-mini"><div className="user-avatar">{company.name.slice(0, 1)}</div><div><b>{company.role}</b><small>FleetIQ account</small></div><CircleHelp size={17} /></div></div>
      </aside>
      {menu && <div className="scrim" onClick={() => setMenu(false)} />}
      <main className="main">
        <header className="topbar"><button className="menu-button" onClick={() => setMenu(true)}><Menu /></button><div className="crumb">Workspace <span>/</span> <b>{page}</b></div><div className="top-actions"><div className="date-filter"><input type="date" aria-label="Start date" value={startDate} onChange={e => setStartDate(e.target.value)} /><span>–</span><input type="date" aria-label="End date" value={endDate} onChange={e => setEndDate(e.target.value)} />{(startDate || endDate) && <button className="text-button" onClick={() => { setStartDate(''); setEndDate('') }}>Clear</button>}</div><button className="help-button"><CircleHelp size={17} /> Help</button><div className="user-avatar small">{company.name.slice(0, 1)}</div></div></header>
        <div className="content">
          {error && <div className="alert"><span>{error}</span><button onClick={() => setError('')}><X size={16} /></button></div>}
          {page === 'Overview' ? <OverviewPage overview={overview || null} imports={imports} loading={!overview} onUpload={() => document.getElementById('quick-upload')?.click()} onData={() => setPage('Data centre')} busy={busy} /> : null}
          {page === 'Data centre' ? <DataPage imports={imports} onUpload={upload} busy={busy} onMap={async (batch: any, dataset: string, column_map: any, units: any) => { setBusy(true); try { await api.request(`/imports/${batch.id}/map`, { method: 'POST', body: JSON.stringify({ dataset_type: dataset, column_map, units }) }); await invalidateWorkspace() } catch (e: any) { setError(e.message) } finally { setBusy(false) } }} /> : null}
          {page === 'Data readiness' ? <DataReadinessPage capabilities={capabilities} imports={imports} onData={() => setPage('Data centre')} /> : null}
          {page === 'Demand & Traffic' ? <DemandPage dateQuery={dateQuery} role={company.role} /> : null}
          {page === 'AI Insights' ? <InsightsPage role={company.role} /> : null}
          {page === 'Master & Alerts' ? <MasterPage role={company.role} /> : null}
          {page === 'Market Intel' ? <MarketPage role={company.role} /> : null}
          {page === 'Reports' ? <ReportsPage role={company.role} metrics={overview?.metrics || []} dateQuery={dateQuery} /> : null}
          {page === 'Team & Security' ? <TeamSecurityPage role={company.role} /> : null}
          {page === 'Settings' ? <SettingsPage role={company.role} /> : null}
          {!['Overview', 'Data centre', 'Data readiness', 'Demand & Traffic', 'AI Insights', 'Master & Alerts', 'Market Intel', 'Reports', 'Team & Security', 'Settings'].includes(page) ? <ModulePage page={page} capabilities={capabilities} metrics={overview?.metrics || []} dateQuery={dateQuery} /> : null}
        </div>
        <input id="quick-upload" className="hidden" type="file" accept=".csv,.xlsx,.xls,.pdf,.png,.jpg,.jpeg,.xml" onChange={e => e.target.files?.[0] && upload(e.target.files[0])} />
      </main>
    </div>
  )
}

export default App
