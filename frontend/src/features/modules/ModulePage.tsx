import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { BarChart3, Fuel, Route, Users, Wrench } from 'lucide-react'
import { api, Capability, Metric } from '../../api'
import { CapabilityRow, MetricCard } from '../../components/shared/Cards'

export function ModulePage({ page, capabilities, metrics, dateQuery }: { page: string; capabilities: Capability[]; metrics: Metric[]; dateQuery: string }) {
  const [vpFilter, setVpFilter] = useState<'all' | 'profitable' | 'loss' | 'incomplete'>('all')
  const endpoint = page === 'Fleet' ? '/analytics/fleet' : page === 'Customers' ? '/analytics/customers' : page === 'Drivers' ? '/analytics/drivers' : page === 'Routes' ? '/analytics/routes' : page === 'Maintenance' ? '/analytics/maintenance' : page === 'Finance' ? '/analytics/diagnostics' : null
  const { data: detail } = useQuery({ queryKey: ['module-detail', api.tenant, page, dateQuery], queryFn: () => api.request<any>(`${endpoint!}${dateQuery}`), enabled: Boolean(endpoint) })

  const keys: Record<string, string[]> = {
    Trips: ['total_trips', 'total_distance_miles', 'total_distance_km', 'fuel_efficiency_km_per_l', 'average_trip_mpg', 'fleet_fuel_efficiency_mpg', 'trip_fuel_gallons'],
    Fuel: ['fuel_litres', 'fuel_spend_inr', 'fuel_cost_per_litre_inr', 'fuel_efficiency_km_per_l', 'fuel_purchased_gallons', 'fuel_purchase_cost_source_units', 'fuel_cost_per_gallon_source_units'],
    Maintenance: ['maintenance_events', 'maintenance_cost_inr', 'maintenance_cost_source_units', 'maintenance_downtime_hours'],
    Delivery: ['on_time_delivery_rate', 'average_detention_minutes'],
    Safety: ['safety_incidents', 'preventable_incident_rate', 'incident_claim_amount_source_units'],
    Fleet: ['active_vehicles', 'fleet_utilization_pct', 'average_utilization_ratio', 'utilization_truck_months', 'utilization_average_mpg'],
    Drivers: ['driver_count', 'driver_month_summaries', 'driver_average_mpg', 'driver_on_time_rate_source'],
    Customers: ['customer_count'],
    Routes: ['route_count', 'average_route_distance_miles', 'average_route_transit_days'],
    Finance: ['load_revenue_source_units', 'fuel_purchase_cost_source_units', 'maintenance_cost_source_units', 'revenue_inr', 'listed_expenses_inr', 'fuel_spend_inr', 'maintenance_cost_inr', 'contribution_after_listed_costs_inr', 'net_profit_after_recorded_costs_inr'],
  }
  const metricKeys = keys[page] || []
  const shown = metrics.filter(m => metricKeys.includes(m.key))
  const prefixes: Record<string, string> = { Trips: 'trip_', Fuel: 'fuel_', Finance: 'financial_', Maintenance: 'maintenance_', Delivery: 'delivery_', Safety: 'safety_', Fleet: 'fleet_', Drivers: 'driver_', Customers: 'customer_', Routes: 'route_' }
  const matching = capabilities.filter(c => c.key.startsWith(prefixes[page] || '__'))
  const fleetData = page === 'Fleet' ? detail : null

  return (
    <div className="module-placeholder">
      <div className="module-icon">{page === 'Fuel' ? <Fuel size={20} /> : page === 'Trips' || page === 'Routes' ? <Route size={20} /> : page === 'Drivers' || page === 'Customers' ? <Users size={20} /> : page === 'Maintenance' ? <Wrench size={20} /> : <BarChart3 size={20} />}</div>
      <div className="eyebrow green">{page.toUpperCase()} ANALYTICS</div>
      <h1>{page} from <em>your data.</em></h1>
      <p>Metrics include their definitions and source. Values use all imported records.</p>
      {shown.length > 0 ? <div className="metric-grid module-metrics">{shown.map((m, i) => <MetricCard key={m.key} metric={m} index={i} />)}</div> : <div className="panel module-panel">{matching.map(c => <CapabilityRow key={c.key} capability={c} />)}</div>}
      {fleetData?.vehicles?.length ? <div className="panel fleet-panel"><div className="panel-head"><div><h3>Vehicle utilization &amp; idle-time breakdown</h3><span>Occupied: {fleetData.occupied_days}d · Idle: {fleetData.idle_days}d · Maintenance: {fleetData.maintenance_days}d · Master: {fleetData.master_counts?.vehicles || 0} vehicles, {fleetData.master_counts?.drivers || 0} drivers, {fleetData.master_counts?.customers || 0} customers</span></div><span className="status-pill"><i />{fleetData.fleet_utilization_pct}% utilization</span></div><div className="fleet-table"><div className="fleet-head"><span>VEHICLE</span><span>OCCUPIED</span><span>IDLE</span><span>MAINT</span><span>UTIL %</span><span>TRIPS</span><span>DISTANCE</span></div>{fleetData.vehicles.map((v: any) => <div className="fleet-row" key={v.vehicle_reg}><b>{v.vehicle_reg}</b><span>{v.occupied_days}d</span><span>{v.idle_days}d</span><span>{v.maintenance_days}d</span><span>{v.utilization_pct}%</span><span>{v.trips}</span><span>{Number(v.total_distance_km).toLocaleString('en-IN')} km</span></div>)}</div></div> : null}
      {page === 'Customers' && detail?.customers?.length ? <div className="panel fleet-panel"><div className="panel-head"><div><h3>Customer performance breakdown</h3><span>{detail.customer_count} distinct customers · {detail.omitted_rows} rows omitted</span></div></div><div className="fleet-table"><div className="fleet-head"><span>CUSTOMER</span><span>TRIPS</span><span>ROUTES</span><span>DISTANCE</span><span>REVENUE</span><span>SHARE</span><span /></div>{detail.customers.map((c: any) => <div className="fleet-row" key={c.customer_id}><b>{c.customer_id}</b><span>{c.trips}</span><span>{c.routes_served}</span><span>{c.total_distance_km ? `${Number(c.total_distance_km).toLocaleString('en-IN')} km` : '—'}</span><span>{c.revenue_inr ? `₹${Number(c.revenue_inr).toLocaleString('en-IN')}` : 'Restricted'}</span><span>{c.revenue_share_pct !== undefined ? `${c.revenue_share_pct}%` : '—'}</span><span /></div>)}</div></div> : null}
      {page === 'Drivers' && detail?.drivers?.length ? <div className="panel fleet-panel"><div className="panel-head"><div><h3>Driver performance breakdown</h3><span>{detail.driver_count} distinct drivers · {detail.omitted_rows} rows omitted</span></div></div><div className="fleet-table"><div className="fleet-head"><span>DRIVER</span><span>TRIPS</span><span>VEHICLES</span><span>AVG DIST</span><span>DISTANCE</span><span>REVENUE</span><span /></div>{detail.drivers.map((d: any) => <div className="fleet-row" key={d.driver_id}><b>{d.driver_id}</b><span>{d.trips}</span><span>{d.vehicles_driven}</span><span>{d.avg_distance_km ? `${Number(d.avg_distance_km).toLocaleString('en-IN')} km` : '—'}</span><span>{d.total_distance_km ? `${Number(d.total_distance_km).toLocaleString('en-IN')} km` : '—'}</span><span>{d.revenue_inr ? `₹${Number(d.revenue_inr).toLocaleString('en-IN')}` : 'Restricted'}</span><span /></div>)}</div></div> : null}
      {page === 'Routes' && detail?.routes?.length ? <div className="panel fleet-panel"><div className="panel-head"><div><h3>Route corridor comparison</h3><span>{detail.route_count} distinct corridors · {detail.omitted_rows} rows omitted</span></div></div><div className="fleet-table"><div className="fleet-head"><span>CORRIDOR</span><span>TRIPS</span><span>DISTANCE</span><span>REVENUE</span><span /><span /><span /></div>{detail.routes.map((r: any) => <div className="fleet-row" key={`${r.origin}-${r.destination}`}><b>{r.origin} → {r.destination}</b><span>{r.trips}</span><span>{r.total_distance_km ? `${Number(r.total_distance_km).toLocaleString('en-IN')} km` : '—'}</span><span>{r.revenue_inr ? `₹${Number(r.revenue_inr).toLocaleString('en-IN')}` : 'Restricted'}</span><span /><span /><span /></div>)}</div></div> : null}
      {page === 'Maintenance' && detail?.by_category?.length ? <div className="panel fleet-panel"><div className="panel-head"><div><h3>Maintenance category breakdown</h3><span>{detail.events} total events{detail.total_cost_inr ? ` · ₹${Number(detail.total_cost_inr).toLocaleString('en-IN')} total` : ''}</span></div></div><div className="fleet-table"><div className="fleet-head"><span>CATEGORY</span><span>EVENTS</span><span>TOTAL COST</span><span /><span /><span /><span /></div>{detail.by_category.map((m: any) => <div className="fleet-row" key={m.category}><b>{m.category}</b><span>{m.events}</span><span>{m.total_cost_inr ? `₹${Number(m.total_cost_inr).toLocaleString('en-IN')}` : 'Restricted'}</span><span /><span /><span /><span /></div>)}</div></div> : null}
      {page === 'Finance' && detail?.vehicle_profitability?.length ? (() => {
        const rows: any[] = detail.vehicle_profitability
        const filtered = rows.filter(v => {
          if (vpFilter === 'profitable') return !v.loss_making
          if (vpFilter === 'loss') return v.loss_making
          if (vpFilter === 'incomplete') return v.data_quality?.coverage_status !== 'complete'
          return true
        })
        return (
          <div className="panel fleet-panel">
            <div className="panel-head">
              <div>
                <h3>Vehicle profitability (profit after recorded costs)</h3>
                <span>Revenue minus matched fuel, operational expenses, and maintenance. Excludes depreciation, insurance, financing, and taxes.</span>
              </div>
              <div className="row-actions">
                {(['all', 'profitable', 'loss', 'incomplete'] as const).map(f => (
                  <button
                    key={f}
                    type="button"
                    className={`${vpFilter === f ? 'primary' : 'secondary'} small-button`}
                    onClick={() => setVpFilter(f)}
                  >
                    {f === 'all' ? `All (${rows.length})` : f === 'profitable' ? 'Profitable' : f === 'loss' ? 'Loss-making' : 'Incomplete data'}
                  </button>
                ))}
              </div>
            </div>
            <div className="fleet-table">
              <div className="fleet-head">
                <span>VEHICLE</span><span>REVENUE</span><span>FUEL</span><span>EXPENSES</span><span>MAINT</span><span>RECORDED COST</span><span>PROFIT AFTER COSTS</span><span>PROFIT / KM</span><span>MARGIN</span><span>COVERAGE</span>
              </div>
              {filtered.map((v: any) => (
                <div className="fleet-row" key={v.vehicle_reg} title={(v.data_quality?.notes || []).join(' · ')}>
                  <b>{v.vehicle_reg}</b>
                  <span>₹{Number(v.revenue_inr).toLocaleString('en-IN')}</span>
                  <span>{v.data_quality?.has_fuel_records ? `₹${Number(v.fuel_cost_inr).toLocaleString('en-IN')}` : 'Missing'}</span>
                  <span>{v.data_quality?.has_expense_records ? `₹${Number(v.expense_cost_inr).toLocaleString('en-IN')}` : 'Missing'}</span>
                  <span>{v.data_quality?.has_maintenance_records ? `₹${Number(v.maintenance_cost_inr).toLocaleString('en-IN')}` : 'Missing'}</span>
                  <span>₹{Number(v.recorded_cost_inr).toLocaleString('en-IN')}</span>
                  <b style={{ color: v.loss_making ? '#b91c1c' : 'inherit' }}>₹{Number(v.profit_inr).toLocaleString('en-IN')}</b>
                  <span>{v.profit_per_km_inr !== null ? `₹${v.profit_per_km_inr}` : '—'}</span>
                  <span>{v.margin_pct !== null ? `${v.margin_pct}%` : '—'}</span>
                  <span className={`cap-status ${v.data_quality?.coverage_status === 'complete' ? 'available' : 'partial'}`}>
                    {v.data_quality?.coverage_status || 'partial'}
                  </span>
                </div>
              ))}
            </div>
          </div>
        )
      })() : null}
    </div>
  )
}
