import { Activity, Upload } from 'lucide-react'
import { Capability } from '../../api'

export function DataReadinessPage({ capabilities, imports, onData }: { capabilities: Capability[]; imports: any[]; onData: () => void }) {
  const counts = {
    available: capabilities.filter(c => c.status === 'available').length,
    partial: capabilities.filter(c => c.status === 'partial').length,
    unavailable: capabilities.filter(c => c.status === 'unavailable' || c.status === 'blocked').length,
  }
  return (
    <>
      <div className="page-heading"><div><div className="eyebrow green">CAPABILITY ENGINE</div><h1>Data <em>readiness.</em></h1><p>Available, partial, and missing analytics capabilities based on your verified uploads.</p></div><button className="primary" onClick={onData}><Upload size={16} /> Go to Data centre</button></div>
      <div className="metric-grid" style={{ marginBottom: 20 }}>
        <div className="metric-card"><div className="metric-name">Available modules</div><div className="metric-value">{counts.available}</div><div className="metric-definition">All required fields and valid rows present</div></div>
        <div className="metric-card"><div className="metric-name">Partial modules</div><div className="metric-value">{counts.partial}</div><div className="metric-definition">Usable with disclosed data limitations</div></div>
        <div className="metric-card"><div className="metric-name">Unavailable / blocked</div><div className="metric-value">{counts.unavailable}</div><div className="metric-definition">Requires additional dataset uploads</div></div>
      </div>
      <div className="panel"><div className="panel-head"><div><h3>Module capability matrix</h3><span>Each capability is computed per company from mapped &amp; validated rows</span></div></div>
        <div className="cap-list">{capabilities.map(c => <div className="cap-row" key={c.key}><div className={`cap-icon ${c.status}`}><Activity size={15} /></div><div className="cap-main"><b>{c.key.replace(/_/g, ' ')}</b><span>{c.reason} · {c.records} record(s)</span></div><span className={`cap-status ${c.status}`}>{c.status}</span></div>)}</div>
      </div>
      {imports.length ? <div className="panel fleet-panel"><div className="panel-head"><div><h3>Import validation coverage</h3><span>Valid vs invalid rows across uploaded batches</span></div></div><div className="fleet-table"><div className="fleet-head"><span>FILE</span><span>DATASET</span><span>STATUS</span><span>VALID</span><span>INVALID</span><span /><span /></div>{imports.map((b: any) => <div className="fleet-row" key={b.id}><b>{b.filename}</b><span className="capitalize">{b.dataset_type || 'unmapped'}</span><span className="capitalize">{b.status.replace(/_/g, ' ')}</span><span>{b.profile?.mapping_summary?.valid_rows ?? b.profile?.row_count ?? 0}</span><span>{b.profile?.mapping_summary?.invalid_rows ?? 0}</span><span /><span /></div>)}</div></div> : null}
    </>
  )
}
