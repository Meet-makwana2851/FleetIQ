import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowUpRight, BarChart3, Sparkles } from 'lucide-react'
import { api } from '../../api'

export function InsightsPage({ role }: { role: string }) {
  const qc = useQueryClient()
  const { data: forecasts } = useQuery({ queryKey: ['forecasts', api.tenant], queryFn: () => api.request<any>('/analytics/forecasts') })
  const { data: diagnostics } = useQuery({ queryKey: ['diagnostics', api.tenant], queryFn: () => api.request<any>('/analytics/diagnostics') })
  const { data: recData } = useQuery({ queryKey: ['recommendations', api.tenant], queryFn: () => api.request<any>('/intelligence/recommendations') })
  const { data: bookings = [] } = useQuery({ queryKey: ['bookings', api.tenant], queryFn: () => api.request<any[]>('/optimization/bookings') })

  const [quote, setQuote] = useState<any>(null)
  const [quoteBusy, setQuoteBusy] = useState(false)
  const [whatIf, setWhatIf] = useState<any>(null)
  const [whatIfBusy, setWhatIfBusy] = useState(false)
  const [whatIfAction, setWhatIfAction] = useState<'add_trucks' | 'drop_lane'>('add_trucks')
  const [question, setQuestion] = useState('')
  const [answer, setAnswer] = useState<any>(null)
  const [askBusy, setAskBusy] = useState(false)
  const [alloc, setAlloc] = useState<any>(null)
  const [backhauls, setBackhauls] = useState<any>(null)
  const [optBusy, setOptBusy] = useState(false)

  const recs = recData?.recommendations || []

  const runQuote = async (e: any) => {
    e.preventDefault()
    const f = new FormData(e.currentTarget)
    setQuoteBusy(true)
    try {
      setQuote(await api.request('/optimization/quote', { method: 'POST', body: JSON.stringify({ origin: String(f.get('origin')), destination: String(f.get('destination')), distance_km: Number(f.get('distance_km')), target_margin_pct: Number(f.get('target_margin_pct')), has_return_load: Boolean(f.get('has_return_load')) }) }))
    } finally { setQuoteBusy(false) }
  }
  const runWhatIf = async (e: any) => {
    e.preventDefault()
    const f = new FormData(e.currentTarget)
    setWhatIfBusy(true)
    try {
      const body: Record<string, any> = { action: whatIfAction }
      if (whatIfAction === 'add_trucks') body.truck_count = Number(f.get('truck_count') || 1)
      else {
        body.lane_origin = String(f.get('lane_origin') || '')
        body.lane_destination = String(f.get('lane_destination') || '')
      }
      setWhatIf(await api.request('/analytics/what-if', { method: 'POST', body: JSON.stringify(body) }))
    } finally { setWhatIfBusy(false) }
  }
  const ask = async (qText: string) => {
    if (!qText.trim()) return
    setQuestion(qText)
    setAskBusy(true)
    try { setAnswer(await api.request('/advisor/ask', { method: 'POST', body: JSON.stringify({ question: qText }) })) } finally { setAskBusy(false) }
  }
  const seedBookings = async () => {
    setOptBusy(true)
    try { await api.request('/optimization/bookings/seed-demo', { method: 'POST' }); await qc.invalidateQueries({ queryKey: ['bookings', api.tenant] }) } finally { setOptBusy(false) }
  }
  const runAllocate = async () => { setOptBusy(true); try { setBackhauls(null); setAlloc(await api.request('/optimization/allocate', { method: 'POST' })) } finally { setOptBusy(false) } }
  const runBackhaul = async () => { setOptBusy(true); try { setAlloc(null); setBackhauls(await api.request('/optimization/backhaul', { method: 'POST' })) } finally { setOptBusy(false) } }

  return (
    <>
      <div className="page-heading"><div><div className="eyebrow green">INTELLIGENCE &amp; OPTIMIZATION</div><h1>Predictions, pricing &amp; <em>advisor.</em></h1><p>Sufficiency-gated forecasts, cost-floor freight quotes, and tool-grounded answers.</p></div></div>
      <div className="lower-grid">
        <div className="panel"><div className="panel-head"><div><h3>Forecasting &amp; sufficiency</h3><span>{forecasts?.sufficiency?.reason || 'Evaluating historical coverage…'}</span></div><span className="status-pill"><i />{forecasts?.sufficiency?.tier || 'checking'}</span></div>
          {forecasts?.forecasts?.length ? <div className="cap-list">{forecasts.forecasts.map((fc: any) => <div className="cap-row" key={fc.model_type}><div className="cap-icon"><BarChart3 size={15} /></div><div className="cap-main"><b>{fc.model_type.replace(/_/g, ' ')} · {fc.target_period}</b><span>{fc.method}{fc.lower_bound !== null ? ` · range ${fc.lower_bound}–${fc.upper_bound}` : ''}</span></div><span className="cap-status available">{fc.unit === 'INR' ? '₹' : ''}{Number(fc.predicted_value).toLocaleString('en-IN')}</span></div>)}</div> : <div className="mapping-note" style={{ marginTop: 14 }}>{forecasts?.sufficiency?.reason || 'Upload at least 2 months and 10 trips to unlock forecasts.'}</div>}
        </div>
        <div className="panel"><div className="panel-head"><div><h3>Evidence-backed recommendations</h3><span>Derived from daily vehicle facts &amp; routes</span></div><span className="status-pill"><i />{recs.length} active</span></div>
          <div className="cap-list">{recs.length ? recs.map((r: any, idx: number) => <div className="cap-row" key={idx}><div className="cap-icon"><Sparkles size={15} /></div><div className="cap-main"><b>{r.title}</b><span>{r.summary}</span></div>{r.estimated_contribution_inr ? <span className="cap-status available">₹{Number(r.estimated_contribution_inr).toLocaleString('en-IN')}</span> : null}</div>) : <div className="mapping-note">Import trip and fleet data to generate recommendations.</div>}</div>
        </div>
      </div>
      <div className="lower-grid">
        {role !== 'viewer' && <div className="panel"><div className="panel-head"><div><h3>Freight pricing calculator</h3><span>Cost-floor pricing using reconciled efficiency &amp; fuel rates</span></div></div>
          <form className="quote-form" onSubmit={e => void runQuote(e)}>
            <div className="quote-grid"><label>Origin<input required name="origin" defaultValue="Pune" /></label><label>Destination<input required name="destination" defaultValue="Mumbai" /></label><label>Distance (km)<input required type="number" step="1" min="1" name="distance_km" defaultValue="155" /></label><label>Target margin (%)<input required type="number" step="0.5" min="0" max="80" name="target_margin_pct" defaultValue="18" /></label></div>
            <label className="quote-check"><input type="checkbox" name="has_return_load" /> Return backhaul load available (8% competitive discount)</label>
            <button className="primary" disabled={quoteBusy}>{quoteBusy ? 'Calculating…' : 'Calculate quote'}<ArrowUpRight size={15} /></button>
          </form>
          {quote && <div className="quote-result"><div><small>Minimum viable</small><b>₹{Number(quote.minimum_viable_price_inr).toLocaleString('en-IN')}</b></div><div><small>Competitive</small><b>₹{Number(quote.competitive_quote_inr).toLocaleString('en-IN')}</b></div><div><small>Recommended</small><b className="quote-rec">₹{Number(quote.recommended_quote_inr).toLocaleString('en-IN')}</b></div><div><small>Est. contribution</small><b>₹{Number(quote.expected_contribution_inr).toLocaleString('en-IN')}</b></div></div>}
        </div>}
        <div className="panel"><div className="panel-head"><div><h3>AI Advisor</h3><span>Tool-gated answers from verified tenant records</span></div></div>
          <div className="advisor-chips">{['Which routes generated the highest revenue?', 'How is our fleet utilization?', 'What is our fuel efficiency?', 'How much did we spend on maintenance?'].map(q => <button type="button" className="secondary small-button" key={q} onClick={() => void ask(q)}>{q}</button>)}</div>
          <form className="advisor-form" onSubmit={e => { e.preventDefault(); void ask(question) }}><input value={question} onChange={e => setQuestion(e.target.value)} placeholder="Ask about fleet, routes, fuel, maintenance, or forecasts…" /><button className="primary" disabled={askBusy}>{askBusy ? 'Thinking…' : 'Ask'}</button></form>
          {answer && <div className="advisor-answer"><p>{answer.answer}</p><small>Period: {answer.reporting_period} · Source: {answer.source}</small></div>}
        </div>
      </div>
      {role !== 'viewer' && <div className="panel fleet-panel">
        <div className="panel-head"><div><h3>Backhaul &amp; vehicle allocation optimizer</h3><span>{bookings.length} booking(s) · maximizes total expected contribution and skips unprofitable loads</span></div><div className="row-actions"><button className="secondary small-button" disabled={optBusy} onClick={() => void seedBookings()}>Load sample bookings</button><button className="secondary small-button" disabled={optBusy || !bookings.length} onClick={() => void runBackhaul()}>Match backhauls</button><button className="primary small-button" disabled={optBusy || !bookings.length} onClick={() => void runAllocate()}>Optimize allocation</button></div></div>
        {alloc?.assignments?.length ? <><div className="quote-result"><div><small>Assigned loads</small><b>{alloc.assignments.length}</b></div><div><small>Expected revenue</small><b>₹{Number(alloc.total_expected_revenue_inr).toLocaleString('en-IN')}</b></div><div><small>Estimated cost</small><b>₹{Number(alloc.total_estimated_cost_inr).toLocaleString('en-IN')}</b></div><div><small>Total contribution</small><b className="quote-rec">₹{Number(alloc.total_expected_contribution_inr).toLocaleString('en-IN')}</b></div></div><div className="fleet-table"><div className="fleet-head"><span>BOOKING</span><span>CORRIDOR</span><span>VEHICLE</span><span>TYPE</span><span>OFFERED</span><span>EST COST</span><span>CONTRIBUTION</span></div>{alloc.assignments.map((a: any) => <div className="fleet-row" key={a.booking_code}><b>{a.booking_code}</b><span>{a.origin} → {a.destination}</span><span>{a.vehicle_reg}</span><span className="capitalize">{a.match_type.replace(/_/g, ' ')}</span><span>₹{Number(a.offered_rate_inr).toLocaleString('en-IN')}</span><span>₹{Number(a.estimated_cost_inr).toLocaleString('en-IN')}</span><b>₹{Number(a.expected_contribution_inr).toLocaleString('en-IN')}</b></div>)}</div>{alloc.unassigned_bookings?.length ? <div className="mapping-note" style={{ marginTop: 10 }}>Skipped: {alloc.unassigned_bookings.map((u: any) => `${u.booking_code} (${u.reason})`).join(' · ')}</div> : null}</> : null}
        {backhauls?.matches?.length ? <div className="fleet-table"><div className="fleet-head"><span>BOOKING</span><span>CORRIDOR</span><span>VEHICLE</span><span>LAST LOC</span><span>SCORE</span><span>OFFERED</span><span>CONTRIBUTION</span></div>{backhauls.matches.slice(0, 10).map((m: any, idx: number) => <div className="fleet-row" key={`${m.booking_code}-${m.vehicle_reg}-${idx}`}><b>{m.booking_code}</b><span>{m.origin} → {m.destination}</span><span>{m.vehicle_reg}</span><span>{m.vehicle_last_location || '—'}</span><span>{m.match_score}</span><span>₹{Number(m.offered_rate_inr).toLocaleString('en-IN')}</span><b>₹{Number(m.incremental_contribution_inr).toLocaleString('en-IN')}</b></div>)}</div> : null}
      </div>}

      <div className="lower-grid">
        <div className="panel">
          <div className="panel-head"><div><h3>Cost per km &amp; idle diagnostics</h3><span>{diagnostics?.idle_summary ? `${diagnostics.idle_summary.idle_days} idle day(s) · ${diagnostics.idle_summary.occupied_days} running` : 'Loading diagnostics…'}</span></div></div>
          {diagnostics?.cost_per_km ? (
            <div className="quote-result">
              <div><small>Total cost / km</small><b>₹{diagnostics.cost_per_km.cost_per_km_inr}</b></div>
              <div><small>Fuel / km</small><b>₹{diagnostics.cost_per_km.fuel_per_km_inr}</b></div>
              <div><small>Expenses / km</small><b>₹{diagnostics.cost_per_km.expenses_per_km_inr}</b></div>
              <div><small>Maint / km</small><b>₹{diagnostics.cost_per_km.maintenance_per_km_inr}</b></div>
            </div>
          ) : null}
          {diagnostics?.idle_summary && (
            <div className="mapping-note" style={{ marginTop: 10 }}>
              {diagnostics.idle_summary.estimated_idle_cost_inr > 0
                ? `Estimated fixed idle cost: ₹${Number(diagnostics.idle_summary.estimated_idle_cost_inr).toLocaleString('en-IN')} (${diagnostics.idle_summary.idle_days} idle days × ₹${diagnostics.idle_summary.fixed_cost_per_idle_day_inr}/day).`
                : diagnostics.idle_summary.note}
            </div>
          )}
          {diagnostics?.idle_patterns?.length ? (
            <div className="cap-list" style={{ marginTop: 10 }}>
              {diagnostics.idle_patterns.slice(0, 5).map((p: any, i: number) => (
                <div className="cap-row" key={i}><div className="cap-main"><b>{p.vehicle_reg} after {p.after_destination}</b><span>{p.summary}</span></div><span className="cap-status partial">{p.avg_idle_days}d avg</span></div>
              ))}
            </div>
          ) : null}
        </div>

        <div className="panel">
          <div className="panel-head"><div><h3>What-if simulator &amp; churn risk</h3><span>Historical pattern simulation (no bidding)</span></div></div>
          {role !== 'viewer' && (
            <form className="quote-form" onSubmit={e => void runWhatIf(e)}>
              <div className="quote-grid">
                <label>Scenario
                  <select value={whatIfAction} onChange={e => setWhatIfAction(e.target.value as any)}>
                    <option value="add_trucks">Add trucks</option>
                    <option value="drop_lane">Drop a lane</option>
                  </select>
                </label>
                {whatIfAction === 'add_trucks' ? (
                  <label>Trucks to add<input type="number" min="1" max="50" name="truck_count" defaultValue="2" /></label>
                ) : (
                  <>
                    <label>Lane origin<input name="lane_origin" placeholder="e.g. Pune" required /></label>
                    <label>Lane destination<input name="lane_destination" placeholder="e.g. Mumbai" required /></label>
                  </>
                )}
              </div>
              <button className="primary" disabled={whatIfBusy}>{whatIfBusy ? 'Simulating…' : 'Run simulation'}</button>
            </form>
          )}
          {whatIf && (
            <div className="advisor-answer" style={{ marginTop: 12 }}>
              <p>Projected monthly trips: {whatIf.projected_monthly_trips} (baseline {whatIf.baseline_monthly_trips}){whatIf.projected_monthly_contribution_inr !== undefined ? ` · Est. monthly contribution: ₹${Number(whatIf.projected_monthly_contribution_inr).toLocaleString('en-IN')}` : ''}</p>
              <small>{whatIf.assumptions}</small>
            </div>
          )}
          {forecasts?.shipper_churn_risk?.length ? (
            <div className="cap-list" style={{ marginTop: 12 }}>
              {forecasts.shipper_churn_risk.slice(0, 5).map((s: any) => (
                <div className="cap-row" key={s.shipper}><div className="cap-main"><b>{s.shipper}</b><span>Last trip: {s.last_trip_date} ({s.days_since_last_trip}d ago) · {s.frequency_change_pct > 0 ? '+' : ''}{s.frequency_change_pct}%</span></div><span className={`cap-status ${s.risk_level === 'high' ? 'blocked' : s.risk_level === 'medium' ? 'partial' : 'available'}`}>{s.risk_level} risk</span></div>
              ))}
            </div>
          ) : null}
        </div>
      </div>

      {(diagnostics?.anomalies?.length || forecasts?.lane_forecasts?.length) ? (
        <div className="lower-grid">
          <div className="panel">
            <div className="panel-head"><div><h3>Expense &amp; fuel anomalies</h3><span>Records exceeding 2× fleet median</span></div><span className="status-pill"><i />{diagnostics?.anomalies?.length || 0} flagged</span></div>
            <div className="cap-list">
              {diagnostics?.anomalies?.slice(0, 6).map((a: any, i: number) => (
                <div className="cap-row" key={i}><div className="cap-main"><b>{a.subject} · {a.category}</b><span>{a.message}</span></div><span className="cap-status blocked">₹{Number(a.amount_inr).toLocaleString('en-IN')}</span></div>
              ))}
            </div>
          </div>
          <div className="panel">
            <div className="panel-head"><div><h3>Lane demand forecasts</h3><span>Projected next-month trips per corridor</span></div></div>
            <div className="fleet-table">
              <div className="fleet-head"><span>LANE</span><span>MONTHS</span><span>LAST MONTH</span><span>PROJECTED</span></div>
              {(forecasts?.lane_forecasts || []).slice(0, 8).map((lf: any) => (
                <div className="fleet-row" key={lf.lane}><b>{lf.lane}</b><span>{lf.observed_months}</span><span>{lf.last_month_trips}</span><b>{lf.predicted_next_month_trips} trips</b></div>
              ))}
            </div>
          </div>
        </div>
      ) : null}
    </>
  )
}
