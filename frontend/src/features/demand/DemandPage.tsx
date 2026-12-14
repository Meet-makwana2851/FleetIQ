import { useQuery } from '@tanstack/react-query'
import { CalendarDays, TrendingDown, TrendingUp } from 'lucide-react'
import { api } from '../../api'

export function DemandPage({ dateQuery, role }: { dateQuery: string; role: string }) {
  const { data } = useQuery({
    queryKey: ['demand-patterns', api.tenant, dateQuery],
    queryFn: () => api.request<any>(`/analytics/demand-patterns${dateQuery}`),
  })

  const dom: any[] = data?.by_day_of_month || []
  const dow: any[] = data?.by_day_of_week || []
  const wom: any[] = data?.by_week_of_month || []
  const lanes: any[] = data?.lane_trends || []
  const shippers: any[] = data?.shipper_trends || []
  const vtypes: any[] = data?.vehicle_type_demand || []
  const maxDomTrips = Math.max(...dom.map(d => d.trips || 0), 1)
  const maxDowTrips = Math.max(...dow.map(d => d.trips || 0), 1)

  return (
    <>
      <div className="page-heading">
        <div>
          <div className="eyebrow green">TRAFFIC &amp; DEMAND PATTERNS</div>
          <h1>Busy days &amp; <em>seasonality.</em></h1>
          <p>{data?.busy_slow_summary || 'Loading observed dispatch calendar patterns…'}</p>
        </div>
        {data?.date_range && (
          <span className="status-pill"><i />{data.date_range.from} → {data.date_range.to} ({data.total_dated_trips} trips)</span>
        )}
      </div>

      <div className="panel" style={{ marginBottom: 20 }}>
        <div className="panel-head">
          <div>
            <h3>Day-of-month calendar heatmap</h3>
            <span>Trips concentrated by day of month (1–31) to reveal month-end rushes and mid-month lulls</span>
          </div>
          <CalendarDays size={18} />
        </div>
        <div className="heatmap-grid">
          {dom.map(d => {
            const intensity = d.trips ? Math.max(0.18, d.trips / maxDomTrips) : 0
            return (
              <div
                key={d.day}
                className="heatmap-cell"
                style={{
                  background: d.trips ? `rgba(21, 94, 117, ${intensity.toFixed(2)})` : 'var(--bg-soft)',
                  color: intensity > 0.55 ? '#ffffff' : 'var(--ink)',
                }}
                title={`Day ${d.day}: ${d.trips} trips`}
              >
                <small>{d.day}</small>
                <b>{d.trips}</b>
                {role !== 'viewer' && d.revenue_inr > 0 ? <span>₹{(d.revenue_inr / 100000).toFixed(2)}L</span> : null}
              </div>
            )
          })}
        </div>
      </div>

      <div className="lower-grid">
        <div className="panel">
          <div className="panel-head"><div><h3>Day-of-week pattern</h3><span>Dispatch distribution across Mon–Sun</span></div></div>
          <div className="cap-list">
            {dow.map(w => (
              <div className="cap-row" key={w.weekday}>
                <div className="cap-main" style={{ flex: 1 }}>
                  <b>{w.weekday}</b>
                  <div className="bar-track"><div className="bar-fill" style={{ width: `${Math.round((w.trips / maxDowTrips) * 100)}%` }} /></div>
                </div>
                <span className="cap-status available">{w.trips} trips</span>
              </div>
            ))}
          </div>
        </div>

        <div className="panel">
          <div className="panel-head"><div><h3>Week-of-month &amp; vehicle-type demand</h3><span>Demand split by week of month and truck class</span></div></div>
          <div className="cap-list">
            {wom.map(w => (
              <div className="cap-row" key={w.week}>
                <div className="cap-main"><b>{w.week}</b><span>{Math.round(w.distance_km).toLocaleString('en-IN')} km</span></div>
                <span className="cap-status available">{w.trips} trips</span>
              </div>
            ))}
          </div>
          {vtypes.length ? (
            <div className="fleet-table" style={{ marginTop: 14 }}>
              <div className="fleet-head"><span>VEHICLE TYPE</span><span>TRIPS</span><span>DISTANCE</span>{role !== 'viewer' ? <span>REVENUE</span> : <span />}</div>
              {vtypes.map(vt => (
                <div className="fleet-row" key={vt.vehicle_type}>
                  <b>{vt.vehicle_type}</b>
                  <span>{vt.trips}</span>
                  <span>{Math.round(vt.distance_km).toLocaleString('en-IN')} km</span>
                  {role !== 'viewer' ? <b>₹{Number(vt.revenue_inr || 0).toLocaleString('en-IN')}</b> : <span />}
                </div>
              ))}
            </div>
          ) : null}
        </div>
      </div>

      <div className="lower-grid">
        <div className="panel">
          <div className="panel-head"><div><h3>Lane trends</h3><span>Recent half vs earlier half of observed history</span></div></div>
          <div className="fleet-table">
            <div className="fleet-head"><span>LANE</span><span>TRIPS</span><span>EARLY → RECENT</span><span>TREND</span></div>
            {lanes.slice(0, 10).map(l => (
              <div className="fleet-row" key={l.lane}>
                <b>{l.lane}</b>
                <span>{l.trips}</span>
                <span>{l.early_half_trips} → {l.recent_half_trips}</span>
                <span className={`cap-status ${l.trend === 'growing' ? 'available' : l.trend === 'declining' ? 'blocked' : 'partial'}`}>
                  {l.trend === 'growing' ? <TrendingUp size={12} /> : l.trend === 'declining' ? <TrendingDown size={12} /> : null} {l.trend} ({l.change_pct > 0 ? '+' : ''}{l.change_pct}%)
                </span>
              </div>
            ))}
          </div>
        </div>

        <div className="panel">
          <div className="panel-head"><div><h3>Shipper cadence &amp; trends</h3><span>Regular, seasonal, and dropping shippers</span></div></div>
          <div className="fleet-table">
            <div className="fleet-head"><span>SHIPPER</span><span>TRIPS</span><span>MONTHS</span><span>CADENCE</span></div>
            {shippers.slice(0, 10).map(s => (
              <div className="fleet-row" key={s.shipper}>
                <b>{s.shipper}</b>
                <span>{s.trips}</span>
                <span>{s.months_active}</span>
                <span className={`cap-status ${s.cadence === 'regular' ? 'available' : s.cadence === 'dropping' ? 'blocked' : 'partial'}`}>{s.cadence}</span>
              </div>
            ))}
          </div>
        </div>
      </div>
    </>
  )
}
