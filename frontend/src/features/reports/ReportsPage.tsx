import { useState } from 'react'
import { ArrowDownToLine, X } from 'lucide-react'
import { api, Metric } from '../../api'
import { exportMetrics } from '../../components/shared/Cards'

export function ReportsPage({ role, metrics, dateQuery }: { role: string; metrics: Metric[]; dateQuery: string }) {
  const [busy, setBusy] = useState('')
  const [err, setErr] = useState('')
  const canExport = role !== 'viewer'

  const downloadCsv = async (dataset: string) => {
    setBusy(dataset)
    setErr('')
    try {
      const base = import.meta.env.VITE_API_URL || 'http://localhost:8000'
      const res = await fetch(`${base}/exports/${dataset}.csv${dateQuery}`, { headers: { Authorization: `Bearer ${api.token}`, 'X-Tenant-ID': api.tenant }, credentials: 'include' })
      if (!res.ok) { const body = await res.json().catch(() => ({})); throw new Error(body.detail || `Export failed (${res.status})`) }
      const blob = await res.blob()
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `fleetiq-${dataset}.csv`
      a.click()
      URL.revokeObjectURL(url)
    } catch (e: any) { setErr(e.message) } finally { setBusy('') }
  }

  const datasets = [
    { key: 'trips', label: 'Trips Register', desc: 'Canonical trips with route, distance, vehicle, driver, and revenue' },
    { key: 'fuel', label: 'Fuel Transactions', desc: 'Fuel litres, spend, and trip/vehicle attribution' },
    { key: 'expenses', label: 'Trip & Operating Expenses', desc: 'Categorized expense records with source lineage' },
    { key: 'maintenance', label: 'Maintenance Records', desc: 'Service events, categories, and costs' },
    { key: 'fleet_daily', label: 'Daily Vehicle Utilization Facts', desc: 'Per-vehicle daily occupied, idle, and maintenance records' },
  ]

  return (
    <>
      <div className="page-heading"><div><div className="eyebrow green">EXPORTS &amp; REPORTING</div><h1>Business <em>reports.</em></h1><p>Tenant-isolated CSV exports with formula-injection protection and source lineage.</p></div><button className="secondary" disabled={!metrics.length} onClick={() => exportMetrics(metrics)}><ArrowDownToLine size={15} /> Export overview KPIs</button></div>
      {err && <div className="alert"><span>{err}</span><button onClick={() => setErr('')}><X size={16} /></button></div>}
      {!canExport ? <div className="mapping-note">Viewer accounts have read-only dashboard access and cannot export company datasets.</div> : <div className="panel"><div className="panel-head"><div><h3>Dataset exports</h3><span>Every export is audited and scoped to your active workspace</span></div></div><div className="cap-list">{datasets.map(d => <div className="cap-row" key={d.key}><div className="cap-icon"><ArrowDownToLine size={15} /></div><div className="cap-main"><b>{d.label}</b><span>{d.desc}</span></div><button className="secondary small-button" disabled={busy === d.key} onClick={() => void downloadCsv(d.key)}>{busy === d.key ? 'Exporting…' : 'Download CSV'}</button></div>)}</div></div>}
    </>
  )
}
