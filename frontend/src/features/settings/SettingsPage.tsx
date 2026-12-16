import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Check, ShieldCheck } from 'lucide-react'
import { api } from '../../api'

export function SettingsPage({ role }: { role: string }) {
  const qc = useQueryClient()
  const isAdmin = role === 'owner' || role === 'admin'
  const { data: settings } = useQuery({ queryKey: ['tenant-settings', api.tenant], queryFn: () => api.request<any>('/settings') })
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState('')
  const [verifyToken, setVerifyToken] = useState('')

  const saveSettings = async (e: any) => {
    e.preventDefault()
    const f = new FormData(e.currentTarget)
    setBusy(true); setMsg('')
    try {
      await api.request('/settings', {
        method: 'PATCH',
        body: JSON.stringify({
          timezone: String(f.get('timezone')),
          currency: String(f.get('currency')),
          retention_uploads_days: Number(f.get('retention_uploads_days')),
          retention_errors_days: Number(f.get('retention_errors_days')),
          retention_predictions_days: Number(f.get('retention_predictions_days')),
          retention_audit_days: Number(f.get('retention_audit_days')),
          fixed_cost_per_idle_day_inr: Number(f.get('fixed_cost_per_idle_day_inr') || 0),
        }),
      })
      await qc.invalidateQueries({ queryKey: ['tenant-settings', api.tenant] })
      setMsg('Workspace settings saved.')
    } catch (err: any) { setMsg(err.message) } finally { setBusy(false) }
  }

  const verifyEmail = async () => {
    setBusy(true); setMsg('')
    try {
      const res = await api.request<any>('/auth/verify-email/request', { method: 'POST' })
      setMsg(res.message || 'Verification instructions issued.')
    } catch (err: any) { setMsg(err.message) } finally { setBusy(false) }
  }

  const confirmVerifyEmail = async (e: any) => {
    e.preventDefault()
    setBusy(true); setMsg('')
    try {
      await api.request('/auth/verify-email/confirm', { method: 'POST', body: JSON.stringify({ token: verifyToken }) })
      setVerifyToken('')
      await qc.invalidateQueries({ queryKey: ['tenant-settings', api.tenant] })
      setMsg('Email verified.')
    } catch (err: any) { setMsg(err.message) } finally { setBusy(false) }
  }

  const requestReset = async (e: any) => {
    e.preventDefault()
    const f = new FormData(e.currentTarget)
    setBusy(true); setMsg('')
    try {
      const res = await api.request<any>('/auth/password-reset/request', { method: 'POST', body: JSON.stringify({ email: String(f.get('email')) }) })
      setMsg(res.message || 'If an account exists, reset instructions have been issued.')
    } catch (err: any) { setMsg(err.message) } finally { setBusy(false) }
  }

  const confirmReset = async (e: any) => {
    e.preventDefault()
    const f = new FormData(e.currentTarget)
    setBusy(true); setMsg('')
    try {
      await api.request('/auth/password-reset/confirm', { method: 'POST', body: JSON.stringify({ token: String(f.get('token')), new_password: String(f.get('new_password')) }) })
      setMsg('Password updated. Active sessions revoked.')
      e.currentTarget.reset()
    } catch (err: any) { setMsg(err.message) } finally { setBusy(false) }
  }

  return (
    <>
      <div className="page-heading"><div><div className="eyebrow green">WORKSPACE CONFIGURATION</div><h1>Company <em>settings.</em></h1><p>Timezone, currency, data retention policies, and account security.</p></div></div>
      {msg && <div className="advisor-answer" style={{ marginBottom: 18 }}><p>{msg}</p></div>}
      <div className="lower-grid">
        <div className="panel">
          <div className="panel-head"><div><h3>Retention &amp; regional settings</h3><span>Default display timezone is Asia/Kolkata (IST)</span></div><span className="status-pill"><i />{settings?.email_verified ? 'Email verified' : 'Unverified'}</span></div>
          {settings && (
            <form className="quote-form" onSubmit={e => void saveSettings(e)}>
              <div className="quote-grid">
                <label>Timezone<input name="timezone" defaultValue={settings.timezone} disabled={!isAdmin} /></label>
                <label>Currency<input name="currency" defaultValue={settings.currency} disabled={!isAdmin} /></label>
                <label>Raw uploads retention (days)<input type="number" min="30" name="retention_uploads_days" defaultValue={settings.retention_uploads_days} disabled={!isAdmin} /></label>
                <label>Error reports retention (days)<input type="number" min="30" name="retention_errors_days" defaultValue={settings.retention_errors_days} disabled={!isAdmin} /></label>
                <label>Predictions retention (days)<input type="number" min="30" name="retention_predictions_days" defaultValue={settings.retention_predictions_days} disabled={!isAdmin} /></label>
                <label>Audit log retention (days)<input type="number" min="90" name="retention_audit_days" defaultValue={settings.retention_audit_days} disabled={!isAdmin} /></label>
                <label>Fixed cost per idle day (₹)<input type="number" min="0" step="100" name="fixed_cost_per_idle_day_inr" defaultValue={settings.fixed_cost_per_idle_day_inr ?? 0} disabled={!isAdmin} /></label>
              </div>
              <div className="row-actions">
                {!settings.email_verified && <button type="button" className="secondary" disabled={busy} onClick={() => void verifyEmail()}><ShieldCheck size={15} /> Send verification email</button>}
                {isAdmin && <button className="primary" disabled={busy}><Check size={15} /> Save settings</button>}
              </div>
            </form>
          )}
          {settings && !settings.email_verified && (
            <form className="advisor-form" onSubmit={e => void confirmVerifyEmail(e)} style={{ marginTop: 12 }}>
              <input required value={verifyToken} onChange={e => setVerifyToken(e.target.value)} placeholder="Paste email verification token…" />
              <button className="secondary" disabled={busy}>Confirm email</button>
            </form>
          )}
        </div>
        <div className="panel">
          <div className="panel-head"><div><h3>Password reset</h3><span>Issues a 60-minute single-use reset token</span></div></div>
          <form className="advisor-form" onSubmit={e => void requestReset(e)}><input required type="email" name="email" placeholder="Account email for reset token…" /><button className="secondary" disabled={busy}>Request reset</button></form>
          <form className="quote-form" onSubmit={e => void confirmReset(e)} style={{ marginTop: 16 }}>
            <div className="quote-grid"><label>Reset token<input required name="token" placeholder="Paste reset token" /></label><label>New password<input required type="password" minLength={12} name="new_password" placeholder="At least 12 characters" /></label></div>
            <button className="primary" disabled={busy}>Confirm password reset</button>
          </form>
        </div>
      </div>
    </>
  )
}
