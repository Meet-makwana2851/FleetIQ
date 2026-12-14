import { Activity, BarChart3, Boxes, Fuel, Route } from 'lucide-react'
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { Capability, Metric } from '../../api'

export function TrendChart({ title, data, unit, source, limitation }: { title: string; data: { month: string; value: string }[]; unit: string; source: string; limitation?: string }) {
  const chartData = data.map(point => ({ ...point, value: Number(point.value) }))
  const fillId = `trendFill-${title.replace(/ /g, '-')}`
  return (
    <div className="panel trend-card">
      <div className="trend-head"><div><h3>{title}</h3><span>{source}</span></div><span className="trend-range">MONTHLY</span></div>
      <div className="chart-wrap">
        <ResponsiveContainer width="100%" height="100%">
          <AreaChart data={chartData} margin={{ top: 8, right: 6, left: 0, bottom: 0 }}>
            <defs>
              <linearGradient id={fillId} x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="#2a35ff" stopOpacity={0.22} />
                <stop offset="95%" stopColor="#2a35ff" stopOpacity={0} />
              </linearGradient>
            </defs>
            <CartesianGrid stroke="#E4E7EF" strokeDasharray="3 3" vertical={false} />
            <XAxis dataKey="month" tickFormatter={(m: string) => m.slice(2)} tick={{ fontSize: 9, fill: '#9098A6' }} axisLine={false} tickLine={false} />
            <YAxis tick={{ fontSize: 9, fill: '#9098A6' }} axisLine={false} tickLine={false} width={40} />
            <Tooltip formatter={(v: any) => [`${unit}${Number(v).toLocaleString('en-IN')}`, title]} labelFormatter={(m: string) => `Month: ${m}`} />
            <Area type="monotone" dataKey="value" stroke="#0000FF" strokeWidth={2} fill={`url(#${fillId})`} dot={{ r: 2, fill: '#0000FF' }} activeDot={{ r: 4 }} />
          </AreaChart>
        </ResponsiveContainer>
      </div>
      <div className="chart-caption">{limitation || 'Only months with observed records are shown.'}</div>
    </div>
  )
}

export function MetricCard({ metric, index }: { metric: Metric; index: number }) {
  const icons = [BarChart3, Route, Fuel, Boxes]
  const Icon = icons[index % icons.length]
  return (
    <div className="metric-card">
      <div className="metric-top"><span className="metric-icon"><Icon size={17} /></span><span className="dots">···</span></div>
      <div className="metric-name">{metric.key.replace(/_/g, ' ')}</div>
      <div className="metric-value">{typeof metric.value === 'string' && metric.unit === 'INR' ? '₹' : ''}{Number(metric.value).toLocaleString('en-IN')}<small>{metric.unit}</small></div>
      <div className="metric-definition">{metric.definition}</div>
      <div className="metric-source"><span /> {metric.source}</div>
      {metric.limitation && <div className="limitation">{metric.limitation}</div>}
    </div>
  )
}

export function exportMetrics(metrics: Metric[]) {
  if (!metrics.length) return
  const quote = (value: unknown) => {
    let text = String(value ?? '')
    if (/^[=+\-@\t\r]/.test(text.trimStart())) text = "'" + text
    return `"${text.replace(/"/g, '""')}"`
  }
  const rows = [['Metric', 'Value', 'Unit', 'Definition', 'Source', 'Limitation'], ...metrics.map(m => [m.key, m.value, m.unit, m.definition, m.source, m.limitation || ''])]
  const blob = new Blob([rows.map(row => row.map(quote).join(',')).join('\r\n')], { type: 'text/csv;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = 'fleetiq-overview.csv'
  link.click()
  URL.revokeObjectURL(url)
}

export function CapabilityRow({ capability: c }: { capability: Capability }) {
  const label = c.key.replace(/_/g, ' ')
  return (
    <div className="cap-row">
      <div className={`cap-icon ${c.status}`}><Activity size={15} /></div>
      <div className="cap-main"><b>{label}</b><span>{c.reason}</span></div>
      <span className={`cap-status ${c.status}`}>{c.status}</span>
    </div>
  )
}
