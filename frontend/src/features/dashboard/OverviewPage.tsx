import { Activity, ArrowDownToLine, ArrowUpRight, BarChart3, Check, LoaderCircle, Plus, Sparkles, Upload } from 'lucide-react'
import { Overview } from '../../api'
import { CapabilityRow, MetricCard, TrendChart, exportMetrics } from '../../components/shared/Cards'

function ImportList({ imports }: { imports: any[] }) {
  return imports.length ? (
    <div className="recent-list">
      {imports.slice(0, 3).map((i: any) => (
        <div className="recent-row" key={i.id}>
          <span className="file-icon">▤</span>
          <div><b>{i.filename}</b><small>{new Date(i.created_at).toLocaleDateString('en-IN')} · {i.status}</small></div>
          <Check size={15} />
        </div>
      ))}
    </div>
  ) : (
    <div className="recent-empty"><span className="upload-circle"><Upload size={17} /></span><b>No imports yet</b><small>Your uploaded files will appear here.</small></div>
  )
}

export function OverviewPage({ overview, imports, loading, onUpload, onData, busy }: { overview: Overview | null; imports: any[]; loading: boolean; onUpload: () => void; onData: () => void; busy: boolean }) {
  const metrics = overview?.metrics || []
  const capabilities = overview?.capabilities || []
  const trends = overview?.trends || {}
  const limits = overview?.trend_limitations || {}
  const headlineKeys = ['total_trips', 'total_distance_miles', 'total_distance_km', 'load_revenue_source_units', 'revenue_inr', 'net_profit_after_recorded_costs_inr', 'fuel_purchased_gallons', 'fuel_litres', 'fuel_cost_per_litre_inr', 'fuel_efficiency_km_per_l', 'on_time_delivery_rate', 'maintenance_cost_source_units', 'maintenance_cost_inr', 'safety_incidents', 'average_trip_mpg']
  const headlineMetrics = metrics.filter(metric => headlineKeys.includes(metric.key)).slice(0, 12)
  const overviewMetrics = headlineMetrics.length ? headlineMetrics : metrics.slice(0, 8)
  return (
    <>
      <div className="page-heading"><div><div className="eyebrow green">OPERATIONS OVERVIEW</div><h1>Your operation, <em>in focus.</em></h1><p>A clear view of the data your team has shared with FleetIQ.</p></div><button className="primary" onClick={onUpload}><Upload size={16} />{busy ? 'Uploading…' : 'Upload data'}</button></div>
      {loading ? <div className="loading"><LoaderCircle className="spin" /> Loading your workspace…</div> : (
        <>
          <div className="section-head"><div><h3>At a glance</h3><span>Based on your imported data · all periods</span></div><button className="text-button" onClick={() => exportMetrics(metrics)}><ArrowDownToLine size={15} /> Export</button></div>
          {metrics.length ? (
            <>
              <div className="metric-grid">{overviewMetrics.map((m, i) => <MetricCard key={m.key} metric={m} index={i} />)}</div>
              {metrics.length > overviewMetrics.length && <div className="panel-foot">Showing key operating indicators. Open a module for its full metric set.</div>}
            </>
          ) : (
            <div className="empty-overview"><div className="empty-illustration"><BarChart3 size={28} /><span><Activity size={14} /></span></div><div><b>Your dashboard starts with your data</b><p>Upload a trip, fuel or expense file. FleetIQ will show the metrics its contents support.</p></div><button className="secondary" onClick={onUpload}><Plus size={16} /> Add your first file</button></div>
          )}
          {Object.values(trends).some(s => s.length > 0) && (
            <div className="trend-grid">
              {trends.revenue?.length ? <TrendChart title="Monthly load revenue" data={trends.revenue} unit="₹" source="Load revenue · INR" limitation={limits.revenue} /> : null}
              {trends.trip_volume?.length ? <TrendChart title="Monthly trips" data={trends.trip_volume} unit="" source="Trips grouped by dispatch month" limitation={limits.trip_volume} /> : null}
              {trends.fuel_purchases?.length ? <TrendChart title="Fuel purchased" data={trends.fuel_purchases} unit=" gal" source="Fuel purchase records · gallons" limitation={limits.fuel_purchases} /> : trends.fuel_litres?.length ? <TrendChart title="Fuel consumption" data={trends.fuel_litres} unit=" L" source="Mapped fuel litres" limitation={limits.fuel_litres} /> : null}
              {trends.maintenance_cost?.length ? <TrendChart title="Monthly maintenance cost" data={trends.maintenance_cost} unit="₹" source="Maintenance costs · INR" limitation={limits.maintenance_cost} /> : null}
              {trends.delivery_events?.length ? <TrendChart title="Scheduled delivery events" data={trends.delivery_events} unit="" source="Delivery events grouped by scheduled month" limitation={limits.delivery_events} /> : null}
              {trends.expenses?.length ? <TrendChart title="Listed expenses" data={trends.expenses} unit="₹" source="Mapped expense amounts · INR" limitation={limits.expenses} /> : null}
            </div>
          )}
          <div className="lower-grid">
            <div className="panel readiness"><div className="panel-head"><div><h3>Data readiness</h3><span>Analytics adapt to what you upload</span></div><span className="status-pill"><i />{capabilities.filter(c => c.status === 'available').length} available</span></div><div className="cap-list">{capabilities.map(c => <CapabilityRow key={c.key} capability={c} />)}</div><div className="panel-foot">Metrics with missing data stay hidden. <button onClick={onData}>How it works <ArrowUpRight size={12} /></button></div></div>
            <div className="panel activity-panel"><div className="panel-head"><div><h3>Recent imports</h3><span>Latest files added to your workspace</span></div><button className="icon-button" onClick={onData}><ArrowUpRight size={17} /></button></div><ImportList imports={imports} /><div className="panel-foot">Source files and records stay linked. <button onClick={onData}>View data centre <ArrowUpRight size={12} /></button></div></div>
          </div>
          <div className="insight-banner"><div className="sparkle"><Sparkles size={18} /></div><div><b>Useful insights start with reliable data</b><p>FleetIQ checks quality and coverage before enabling a metric or recommendation.</p></div><span className="coming-tag">INSIGHTS FOLLOW DATA</span></div>
        </>
      )}
    </>
  )
}
