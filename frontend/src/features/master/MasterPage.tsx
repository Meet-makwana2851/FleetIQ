import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ShieldCheck } from 'lucide-react'
import { api } from '../../api'

export function MasterPage({ role }: { role: string }) {
  const qc = useQueryClient()
  const [busy, setBusy] = useState(false)
  const canEdit = role === 'owner' || role === 'admin' || role === 'manager'

  const { data: vehicles = [] } = useQuery({ queryKey: ['master-vehicles', api.tenant], queryFn: () => api.request<any[]>('/master/vehicles') })
  const { data: drivers = [] } = useQuery({ queryKey: ['master-drivers', api.tenant], queryFn: () => api.request<any[]>('/master/drivers') })
  const { data: alertData } = useQuery({ queryKey: ['master-alerts', api.tenant], queryFn: () => api.request<any>('/master/alerts') })
  const alerts = alertData?.alerts || []

  const updateVehicle = async (id: string, body: Record<string, any>) => {
    setBusy(true)
    try {
      await api.request(`/master/vehicles/${id}`, { method: 'PATCH', body: JSON.stringify(body) })
      await Promise.all([
        qc.invalidateQueries({ queryKey: ['master-vehicles', api.tenant] }),
        qc.invalidateQueries({ queryKey: ['master-alerts', api.tenant] }),
      ])
    } finally { setBusy(false) }
  }

  const updateDriver = async (id: string, body: Record<string, any>) => {
    setBusy(true)
    try {
      await api.request(`/master/drivers/${id}`, { method: 'PATCH', body: JSON.stringify(body) })
      await Promise.all([
        qc.invalidateQueries({ queryKey: ['master-drivers', api.tenant] }),
        qc.invalidateQueries({ queryKey: ['master-alerts', api.tenant] }),
      ])
    } finally { setBusy(false) }
  }

  return (
    <>
      <div className="page-heading"><div><div className="eyebrow green">MASTER REGISTRY &amp; COMPLIANCE</div><h1>Vehicles, drivers &amp; <em>alerts.</em></h1><p>Manage master fleet profiles, service baselines, and deterministic maintenance/license alerts.</p></div></div>
      <div className="panel" style={{ marginBottom: 20 }}>
        <div className="panel-head"><div><h3>Maintenance &amp; expiry alerts</h3><span>Deterministic checks from service history, distance, and license dates</span></div><span className="status-pill"><i />{alerts.length} alert(s)</span></div>
        <div className="cap-list">
          {alerts.length ? alerts.map((a: any, idx: number) => <div className="cap-row" key={idx}><div className={`cap-icon ${a.severity === 'high' ? 'blocked' : 'partial'}`}><ShieldCheck size={15} /></div><div className="cap-main"><b>{a.subject} · {a.alert_type.replace(/_/g, ' ')}</b><span>{a.message}</span></div><span className={`cap-status ${a.severity === 'high' ? 'blocked' : 'partial'}`}>{a.severity}</span></div>) : <div className="mapping-note">No maintenance or license expiry alerts right now.</div>}
        </div>
      </div>
      <div className="panel" style={{ marginBottom: 20 }}>
        <div className="panel-head"><div><h3>Master vehicles</h3><span>{vehicles.length} normalized vehicle(s)</span></div></div>
        <div className="fleet-table" style={{ marginTop: 14 }}>
          <div className="fleet-head"><span>REGISTRATION</span><span>TYPE</span><span>CAPACITY (KG)</span><span>LAST SERVICE</span><span>INSURANCE</span><span>FITNESS</span><span>PERMIT / PUC</span><span>STATUS</span></div>
          {vehicles.map((v: any) => (
            <div className="fleet-row" key={v.id}>
              <b>{v.registration_number}</b>
              {canEdit ? <input className="inline-input" defaultValue={v.vehicle_type || ''} placeholder="e.g. 32ft MXL" onBlur={e => { if (e.target.value !== (v.vehicle_type || '')) void updateVehicle(v.id, { vehicle_type: e.target.value }) }} /> : <span>{v.vehicle_type || '—'}</span>}
              {canEdit ? <input className="inline-input" type="number" defaultValue={v.capacity_kg || ''} placeholder="15000" onBlur={e => { if (e.target.value && e.target.value !== String(v.capacity_kg || '')) void updateVehicle(v.id, { capacity_kg: Number(e.target.value) }) }} /> : <span>{v.capacity_kg || '—'}</span>}
              {canEdit ? <input className="inline-input" type="date" defaultValue={v.last_service_date || ''} onBlur={e => { if (e.target.value && e.target.value !== (v.last_service_date || '')) void updateVehicle(v.id, { last_service_date: e.target.value }) }} /> : <span>{v.last_service_date || '—'}</span>}
              {canEdit ? <input className="inline-input" type="date" title="Insurance expiry" defaultValue={v.insurance_expiry || ''} onBlur={e => { if (e.target.value && e.target.value !== (v.insurance_expiry || '')) void updateVehicle(v.id, { insurance_expiry: e.target.value }) }} /> : <span>{v.insurance_expiry || '—'}</span>}
              {canEdit ? <input className="inline-input" type="date" title="Fitness expiry" defaultValue={v.fitness_expiry || ''} onBlur={e => { if (e.target.value && e.target.value !== (v.fitness_expiry || '')) void updateVehicle(v.id, { fitness_expiry: e.target.value }) }} /> : <span>{v.fitness_expiry || '—'}</span>}
              {canEdit ? (
                <div style={{ display: 'flex', gap: 4 }}>
                  <input className="inline-input" type="date" title="Permit expiry" defaultValue={v.permit_expiry || ''} onBlur={e => { if (e.target.value && e.target.value !== (v.permit_expiry || '')) void updateVehicle(v.id, { permit_expiry: e.target.value }) }} />
                  <input className="inline-input" type="date" title="PUC expiry" defaultValue={v.puc_expiry || ''} onBlur={e => { if (e.target.value && e.target.value !== (v.puc_expiry || '')) void updateVehicle(v.id, { puc_expiry: e.target.value }) }} />
                </div>
              ) : <span>{v.permit_expiry || '—'} / {v.puc_expiry || '—'}</span>}
              {canEdit ? <select value={v.status} disabled={busy} onChange={e => void updateVehicle(v.id, { status: e.target.value })}><option value="active">active</option><option value="maintenance">maintenance</option><option value="inactive">inactive</option></select> : <span className="capitalize">{v.status}</span>}
            </div>
          ))}
        </div>
      </div>
      <div className="panel">
        <div className="panel-head"><div><h3>Master drivers</h3><span>{drivers.length} driver(s)</span></div></div>
        <div className="fleet-table" style={{ marginTop: 14 }}>
          <div className="fleet-head"><span>DRIVER</span><span>PHONE</span><span>LICENSE NO</span><span>EXPIRY</span><span>STATUS</span><span /><span /></div>
          {drivers.map((d: any) => (
            <div className="fleet-row" key={d.id}>
              <b>{d.full_name}</b>
              {canEdit ? <input className="inline-input" defaultValue={d.phone || ''} placeholder="+91…" onBlur={e => { if (e.target.value !== (d.phone || '')) void updateDriver(d.id, { phone: e.target.value }) }} /> : <span>{d.phone || '—'}</span>}
              {canEdit ? <input className="inline-input" defaultValue={d.license_number || ''} placeholder="DL-…" onBlur={e => { if (e.target.value !== (d.license_number || '')) void updateDriver(d.id, { license_number: e.target.value }) }} /> : <span>{d.license_number || '—'}</span>}
              {canEdit ? <input className="inline-input" type="date" defaultValue={d.license_expiry || ''} onBlur={e => { if (e.target.value && e.target.value !== (d.license_expiry || '')) void updateDriver(d.id, { license_expiry: e.target.value }) }} /> : <span>{d.license_expiry || '—'}</span>}
              {canEdit ? <select value={d.employment_status} disabled={busy} onChange={e => void updateDriver(d.id, { employment_status: e.target.value })}><option value="active">active</option><option value="on_leave">on_leave</option><option value="inactive">inactive</option></select> : <span className="capitalize">{d.employment_status}</span>}
              <span /><span />
            </div>
          ))}
        </div>
      </div>
    </>
  )
}
