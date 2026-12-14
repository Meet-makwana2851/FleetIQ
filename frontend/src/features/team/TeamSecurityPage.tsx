import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { LockKeyhole, X } from 'lucide-react'
import { api } from '../../api'

export function TeamSecurityPage({ role }: { role: string }) {
  const qc = useQueryClient()
  const [inviteToken, setInviteToken] = useState('')
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState('')
  const isAdmin = role === 'owner' || role === 'admin'

  const { data: members = [] } = useQuery({ queryKey: ['team-members', api.tenant], queryFn: () => api.request<any[]>('/team/members') })
  const { data: sessions = [] } = useQuery({ queryKey: ['auth-sessions', api.token], queryFn: () => api.request<any[]>('/auth/sessions') })
  const { data: audits = [] } = useQuery({ queryKey: ['audit-events', api.tenant], queryFn: () => api.request<any[]>('/audit-events'), enabled: isAdmin })

  const invite = async (e: any) => {
    e.preventDefault()
    const f = new FormData(e.currentTarget)
    setBusy(true); setMsg('')
    try {
      const res = await api.request<any>('/team/invitations', { method: 'POST', body: JSON.stringify({ email: String(f.get('email')), role: String(f.get('role')) }) })
      setInviteToken(res.token)
      e.currentTarget.reset()
    } catch (err: any) { setMsg(err.message) } finally { setBusy(false) }
  }
  const changeRole = async (userId: string, nextRole: string) => {
    setBusy(true); setMsg('')
    try { await api.request(`/team/members/${userId}/role`, { method: 'PATCH', body: JSON.stringify({ role: nextRole }) }); await qc.invalidateQueries({ queryKey: ['team-members', api.tenant] }) } catch (err: any) { setMsg(err.message) } finally { setBusy(false) }
  }
  const revoke = async (id: string) => {
    setBusy(true)
    try { await api.request(`/auth/sessions/${id}/revoke`, { method: 'POST' }); await qc.invalidateQueries({ queryKey: ['auth-sessions', api.token] }) } finally { setBusy(false) }
  }

  return (
    <>
      <div className="page-heading"><div><div className="eyebrow green">ACCESS &amp; SECURITY</div><h1>Team, roles &amp; <em>sessions.</em></h1><p>Manage workspace members, active refresh sessions, and tenant audit events.</p></div></div>
      {msg && <div className="alert"><span>{msg}</span><button onClick={() => setMsg('')}><X size={16} /></button></div>}
      <div className="lower-grid">
        <div className="panel"><div className="panel-head"><div><h3>Team members</h3><span>{members.length} member(s) in this workspace</span></div></div>
          <div className="fleet-table" style={{ marginTop: 14 }}><div className="fleet-head"><span>NAME</span><span>EMAIL</span><span>ROLE</span><span /><span /><span /><span /></div>{members.map((m: any) => <div className="fleet-row" key={m.user_id}><b>{m.full_name}</b><span>{m.email}</span>{isAdmin ? <select value={m.role} disabled={busy} onChange={e => void changeRole(m.user_id, e.target.value)}>{['owner', 'admin', 'manager', 'analyst', 'viewer'].map(r => <option key={r} value={r}>{r}</option>)}</select> : <span className="capitalize">{m.role}</span>}<span /><span /><span /><span /></div>)}</div>
          {isAdmin && <form className="advisor-form" onSubmit={e => void invite(e)}><input required type="email" name="email" placeholder="Invite teammate email…" /><select name="role" defaultValue="analyst"><option value="admin">admin</option><option value="manager">manager</option><option value="analyst">analyst</option><option value="viewer">viewer</option></select><button className="primary" disabled={busy}>Invite</button></form>}
          {inviteToken && <div className="advisor-answer"><p>7-day invite token (share with teammate):</p><small style={{ wordBreak: 'break-all' }}>{inviteToken}</small></div>}
        </div>
        <div className="panel"><div className="panel-head"><div><h3>Active refresh sessions</h3><span>Refresh-token rotation with reuse detection</span></div></div>
          <div className="cap-list">{sessions.map((s: any) => <div className="cap-row" key={s.id}><div className={`cap-icon ${s.active ? '' : 'unavailable'}`}><LockKeyhole size={15} /></div><div className="cap-main"><b>{s.active ? 'Active session' : 'Revoked session'}</b><span>Created {new Date(s.created_at).toLocaleString('en-IN')} · Expires {new Date(s.expires_at).toLocaleDateString('en-IN')}</span></div>{s.active ? <button className="secondary small-button" disabled={busy} onClick={() => void revoke(s.id)}>Revoke</button> : <span className="cap-status unavailable">revoked</span>}</div>)}</div>
        </div>
      </div>
      {isAdmin && <div className="panel fleet-panel"><div className="panel-head"><div><h3>Audit log</h3><span>Recent tenant security and data events</span></div><span className="status-pill"><i />{audits.length} events</span></div><div className="fleet-table"><div className="fleet-head"><span>EVENT</span><span>SUBJECT</span><span>TIME (IST)</span><span /><span /><span /><span /></div>{audits.slice(0, 25).map((a: any, idx: number) => <div className="fleet-row" key={idx}><b>{a.event_type}</b><span>{a.subject_id || '—'}</span><span>{new Date(a.created_at).toLocaleString('en-IN')}</span><span /><span /><span /><span /></div>)}</div></div>}
    </>
  )
}
