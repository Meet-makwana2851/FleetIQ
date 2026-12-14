import { useEffect, useState } from 'react'
import { ArrowUpRight, Boxes, Check, Upload, X } from 'lucide-react'
import { api } from '../../api'

export function DataPage({ imports, onUpload, busy, onMap }: { imports: any[]; onUpload: (f: File) => void; busy: boolean; onMap: (b: any, dataset: string, map: any, units: any) => void }) {
  const [selected, setSelected] = useState<any>(null)
  const [dataset, setDataset] = useState('trips')
  const [mapping, setMapping] = useState<Record<string, string>>({})
  const [units, setUnits] = useState<Record<string, string>>({})
  const [entityFields, setEntityFields] = useState<Record<string, { fields: string[]; keys: string[] }>>({})
  const [review, setReview] = useState<any>(null)
  const [reviewBusy, setReviewBusy] = useState(false)

  useEffect(() => {
    void api.request<any[]>('/imports/schema').then(items => setEntityFields(Object.fromEntries(items.map(item => [item.dataset_type, { fields: item.fields, keys: item.keys }])))).catch(() => {})
  }, [])

  const openReview = async (batch: any) => {
    setReviewBusy(true)
    try { setReview(await api.request<any>(`/imports/${batch.id}/review`)) } finally { setReviewBusy(false) }
  }
  const saveRowField = async (rowId: string, field: string, value: string) => {
    if (!review) return
    setReviewBusy(true)
    try {
      await api.request(`/imports/${review.batch_id}/rows/${rowId}`, { method: 'PATCH', body: JSON.stringify({ values: { [field]: value || null } }) })
      await openReview({ id: review.batch_id })
    } finally { setReviewBusy(false) }
  }
  const decideReview = async (decision: 'approved' | 'rejected' | 'returned') => {
    if (!review) return
    setReviewBusy(true)
    try {
      await api.request(`/imports/${review.batch_id}/approve`, { method: 'POST', body: JSON.stringify({ decision, idempotency_key: `${review.batch_id}-${decision}-${Date.now()}` }) })
      await openReview({ id: review.batch_id })
    } finally { setReviewBusy(false) }
  }

  const fields: Record<string, string[]> = {
    trips: ['trip_id', 'vehicle_id', 'driver_id', 'customer_id', 'origin', 'destination', 'trip_date', 'distance_km', 'revenue_inr'],
    fuel: ['transaction_id', 'vehicle_id', 'trip_id', 'fuel_date', 'litres', 'amount_inr', 'odometer_km'],
    expenses: ['expense_id', 'trip_id', 'vehicle_id', 'expense_date', 'category', 'amount_inr'],
    maintenance: ['maintenance_id', 'vehicle_id', 'maintenance_date', 'category', 'amount_inr', 'odometer_km'],
  }
  const open = (batch: any) => {
    setSelected(batch)
    const d = batch.dataset_type || batch.profile.suggested_dataset || 'trips'
    setDataset(d)
    const headers = batch.profile.columns as string[]
    const lower = headers.map(h => h.toLowerCase())
    const next: Record<string, string> = {}
    const hints: Record<string, string[]> = { trip_id: ['trip id', 'trip_id'], vehicle_id: ['vehicle id', 'vehicle_id', 'registration'], driver_id: ['driver'], customer_id: ['customer', 'party'], origin: ['origin', 'from'], destination: ['destination', 'to'], trip_date: ['trip date', 'date'], distance_km: ['distance', 'km'], revenue_inr: ['revenue', 'freight', 'amount'], transaction_id: ['transaction', 'fuel id'], fuel_date: ['date'], litres: ['litre', 'liter', 'fuel volume'], amount_inr: ['amount', 'cost', 'expense'], odometer_km: ['odometer'], expense_id: ['expense id', 'voucher'], expense_date: ['date'], category: ['category', 'type', 'voucher_type'], maintenance_id: ['maintenance id'], maintenance_date: ['maintenance date', 'service date', 'date'] }
    for (const field of (entityFields[d]?.fields || fields[d] || [])) {
      const i = lower.findIndex(h => entityFields[d] ? h === field.toLowerCase() : (hints[field] || [field]).some(x => h.includes(x)))
      if (i >= 0) next[field] = headers[i]
    }
    setMapping(next)
    setUnits({})
  }
  const submit = () => {
    const numeric = ['distance_km', 'revenue_inr', 'litres', 'amount_inr', 'odometer_km']
    const map = Object.fromEntries(Object.entries(mapping).filter(([, v]) => v))
    const u = Object.fromEntries(numeric.filter(f => map[f]).map(f => [f, units[f]]))
    onMap(selected, dataset, map, u)
    setSelected(null)
  }
  const required: Record<string, string[]> = { trips: ['trip_id'], fuel: ['litres'], expenses: ['amount_inr'], maintenance: ['maintenance_date'] }
  const unitOptions: Record<string, string[]> = { distance_km: ['km', 'mile'], odometer_km: ['km', 'mile'], litres: ['litre', 'us_gallon'], revenue_inr: ['inr'], amount_inr: ['inr'] }
  const visibleFields = entityFields[dataset]?.fields || fields[dataset] || []
  const requiredFields = entityFields[dataset]?.keys || required[dataset] || []

  return (
    <>
      <div className="page-heading"><div><div className="eyebrow green">DATA MANAGEMENT</div><h1>Your data, <em>in one place.</em></h1><p>Upload CSV, Excel, PDF invoices, images, or Tally XML exports and review before import.</p></div><label className="primary upload-label"><Upload size={16} />{busy ? 'Processing…' : 'Upload file'}<input type="file" accept=".csv,.xlsx,.xls,.pdf,.png,.jpg,.jpeg,.xml" onChange={e => e.target.files?.[0] && onUpload(e.target.files[0])} /></label></div>
      <div className="upload-drop" onDragOver={e => e.preventDefault()} onDrop={e => { e.preventDefault(); const f = e.dataTransfer.files[0]; if (f) onUpload(f) }}><div className="drop-icon"><Upload size={20} /></div><b>Drop a file to extract &amp; review</b><span>CSV, Excel, PDF invoice, PNG/JPG, or Tally XML · up to 25 MB</span></div>
      <div className="section-head imports-head"><div><h3>Import history</h3><span>{imports.length} {imports.length === 1 ? 'file' : 'files'} in your workspace</span></div></div>
      {imports.length ? (
        <div className="import-table">
          <div className="table-header"><span>FILE</span><span>DETECTED TYPE</span><span>ROWS</span><span>STATUS</span><span /></div>
          {imports.map((item: any) => (
            <div className="table-row" key={item.id}>
              <div className="filename-cell"><span className="file-icon">▤</span><div><b>{item.filename}</b><small>{new Date(item.created_at).toLocaleString('en-IN')}</small></div></div>
              <span className="capitalize">{item.dataset_type || item.profile.suggested_dataset || 'Needs classification'}</span>
              <span>{item.profile.row_count}</span>
              <span className={`table-status ${item.status}`}>{item.status.replace(/_/g, ' ')}</span>
              <div className="row-actions"><button className="secondary small-button" onClick={() => void openReview(item)}>Review</button><button className="secondary small-button" onClick={() => open(item)}>{item.status === 'imported' ? 'Remap' : 'Map'}<ArrowUpRight size={14} /></button></div>
            </div>
          ))}
        </div>
      ) : (
        <div className="table-empty"><Boxes size={23} /><b>Imports will show up here</b><span>Upload your first file to extract, review and confirm mappings.</span></div>
      )}
      {review && (
        <div className="modal-backdrop" onClick={() => setReview(null)}>
          <div className="mapping-modal review-modal" onClick={e => e.stopPropagation()}>
            <div className="modal-head"><div><div className="eyebrow green">REVIEW CENTER · {(review.profile?.extraction_method || 'tabular').toUpperCase()}</div><h2>{review.filename}</h2><p>Status: {review.status.replace(/_/g, ' ')} · Job: {review.job?.status || 'n/a'} · {review.rows.length} staged rows</p></div><button className="icon-button" onClick={() => setReview(null)}><X size={18} /></button></div>
            <div className="mapping-scroll">
              {review.rows.length ? review.rows.slice(0, 15).map((r: any) => (
                <div className="review-row-card" key={r.id}>
                  <div className="review-row-head"><b>Row {r.row_number}</b><span className={`table-status ${r.validation_status}`}>{r.validation_status}</span>{r.corrections?.length ? <small>{r.corrections.length} edit(s)</small> : null}</div>
                  <div className="review-fields">{Object.entries(r.source_values || {}).filter(([k]) => k !== 'raw_excerpt').map(([k, v]: any) => <label key={k}><span>{k.replace(/_/g, ' ')}</span><input defaultValue={v ?? ''} onBlur={e => { if (e.target.value !== String(v ?? '')) void saveRowField(r.id, k, e.target.value) }} /></label>)}</div>
                  {r.source_values?.raw_excerpt ? <div className="review-excerpt">{r.source_values.raw_excerpt}</div> : null}
                </div>
              )) : <div className="mapping-note">Tabular file profiled ({review.profile?.row_count || 0} rows). Click Map to stage and validate rows, or Approve to sign off.</div>}
            </div>
            <div className="modal-actions"><button className="secondary" disabled={reviewBusy} onClick={() => void decideReview('rejected')}>Reject</button><button className="primary" disabled={reviewBusy} onClick={() => void decideReview('approved')}>Approve batch<Check size={15} /></button></div>
          </div>
        </div>
      )}
      {selected && (
        <div className="modal-backdrop" onClick={() => setSelected(null)}>
          <div className="mapping-modal" onClick={e => e.stopPropagation()}>
            <div className="modal-head"><div><div className="eyebrow green">REVIEW IMPORT</div><h2>Confirm your columns</h2><p>{selected.filename} · {selected.profile.row_count} rows</p></div><button className="icon-button" onClick={() => setSelected(null)}><X size={18} /></button></div>
            <label className="map-field">Dataset type<select value={dataset} onChange={e => { const nextType = e.target.value; setDataset(nextType); setMapping(entityFields[nextType] ? Object.fromEntries(entityFields[nextType].fields.filter(f => (selected.profile.columns as string[]).includes(f)).map(f => [f, f])) : {}); setUnits({}) }}><option value="trips">Trips (canonical)</option><option value="fuel">Fuel (canonical)</option><option value="expenses">Expenses (canonical)</option><option value="maintenance">Maintenance (canonical)</option>{Object.entries(entityFields).map(([name]) => <option key={name} value={name}>{name.replace(/^fleet_/, '').replace(/_/g, ' ')} (source schema)</option>)}</select></label>
            <div className="mapping-scroll">{visibleFields.map(field => <div className="mapping-row" key={field}><label>{field.replace(/_/g, ' ')}{requiredFields.includes(field) && <i>required*</i>}</label><select value={mapping[field] || ''} onChange={e => setMapping({ ...mapping, [field]: e.target.value })}><option value="">Skip this field</option>{(selected.profile.columns as string[]).map((h: string) => <option key={h} value={h}>{h} · {selected.profile.column_types?.[h] || 'unknown'} · {selected.profile.null_percentages?.[h] ?? 0}% empty</option>)}</select>{!entityFields[dataset] && unitOptions[field] && mapping[field] && <select value={units[field] || ''} onChange={e => setUnits({ ...units, [field]: e.target.value })}><option value="">Select unit</option>{unitOptions[field].map(u => <option key={u} value={u}>{u}</option>)}</select>}</div>)}</div>
            <div className="mapping-note">Entity imports retain the source value and unit. Canonical imports normalize only units you confirm.</div>
            <div className="modal-actions"><button className="secondary" onClick={() => setSelected(null)}>Cancel</button><button className="primary" disabled={busy || requiredFields.some(f => !mapping[f]) || (!entityFields[dataset] && Object.keys(unitOptions).some(f => mapping[f] && !units[f]))} onClick={submit}>{busy ? 'Importing…' : 'Confirm mapping'}<Check size={15} /></button></div>
          </div>
        </div>
      )}
    </>
  )
}
