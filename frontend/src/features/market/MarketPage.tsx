import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../../api'

export function MarketPage({ role }: { role: string }) {
  const qc = useQueryClient()
  const [busy, setBusy] = useState(false)
  const { data } = useQuery({ queryKey: ['market-corridors'], queryFn: () => api.request<any>('/market/corridors') })
  const corridors = data?.corridors || []

  const seed = async () => {
    setBusy(true)
    try { await api.request('/market/corridors/seed-demo', { method: 'POST' }); await qc.invalidateQueries({ queryKey: ['market-corridors'] }) } finally { setBusy(false) }
  }

  return (
    <>
      <div className="page-heading"><div><div className="eyebrow green">EXTERNAL REFERENCE DOMAIN</div><h1>Indian freight <em>market intelligence.</em></h1><p>{data?.note || 'State-to-state freight flow benchmarks kept strictly separate from company records.'}</p></div>{role !== 'viewer' && <button className="secondary" disabled={busy} onClick={() => void seed()}>{busy ? 'Loading…' : 'Load reference dataset'}</button>}</div>
      <div className="panel">
        <div className="panel-head"><div><h3>State-to-state freight flows</h3><span>Normalized to tonnes &amp; INR · publisher &amp; licence retained per observation</span></div><span className="status-pill"><i />{corridors.length} corridors</span></div>
        {corridors.length ? (
          <div className="fleet-table" style={{ marginTop: 14 }}>
            <div className="fleet-head"><span>ORIGIN STATE</span><span>DEST STATE</span><span>PERIOD</span><span>CONSIGNMENTS</span><span>WEIGHT (T)</span><span>DECLARED VALUE</span><span>SOURCE</span></div>
            {corridors.map((c: any, idx: number) => (
              <div className="fleet-row" key={idx}>
                <b>{c.origin_state}</b>
                <b>{c.destination_state}</b>
                <span>{c.reporting_period}</span>
                <span>{Number(c.consignment_count).toLocaleString('en-IN')}</span>
                <span>{Number(c.charged_weight_tonnes).toLocaleString('en-IN')} t</span>
                <span>₹{Number(c.declared_value_inr).toLocaleString('en-IN')}</span>
                <span>{c.publisher || 'Reference'}</span>
              </div>
            ))}
          </div>
        ) : <div className="mapping-note" style={{ marginTop: 14 }}>No external market reference dataset loaded yet. Click Load reference dataset to inspect state-to-state corridor benchmarks.</div>}
      </div>
    </>
  )
}
