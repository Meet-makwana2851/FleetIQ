import { useState } from 'react'
import { Activity, ArrowUpRight, LoaderCircle, LockKeyhole } from 'lucide-react'

export function AuthPage({ onSubmit, busy, error }: { onSubmit: (d: FormData, r: boolean) => void; busy: boolean; error: string }) {
  const [register, setRegister] = useState(false)
  return (
    <div className="auth-screen">
      <div className="auth-art">
        <div className="brand light"><span className="brand-mark"><Activity size={19} /></span><span>fleet<span className="brand-iq">IQ</span></span></div>
        <div className="art-copy">
          <div className="eyebrow"><span /> TRANSPORT INTELLIGENCE</div>
          <h1>Make every<br />kilometre <em>count.</em></h1>
          <p>Bring your transport data together. Find the signal behind every trip, cost and customer.</p>
          <div className="art-stats"><div><b>01</b><span>One clear view<br />of your operations</span></div><div><b>02</b><span>Insights built from<br />your own data</span></div></div>
        </div>
        <div className="road-lines"><i /><i /><i /></div>
        <div className="auth-foot">BUILT FOR THE WAY INDIA MOVES <span>© 2026 FleetIQ</span></div>
      </div>
      <div className="auth-form-wrap">
        <form className="auth-form" onSubmit={e => { e.preventDefault(); onSubmit(new FormData(e.currentTarget), register) }}>
          <div className="mobile-brand brand"><span className="brand-mark"><Activity size={19} /></span><span>fleet<span className="brand-iq">IQ</span></span></div>
          <div className="eyebrow green">{register ? 'GET STARTED' : 'WELCOME BACK'}</div>
          <h2>{register ? 'Create your workspace' : 'Sign in to FleetIQ'}</h2>
          <p className="muted">{register ? 'Set up a secure home for your transport data.' : 'Pick up where you left off with your operations.'}</p>
          {error && <div className="alert auth-error">{error}</div>}
          {register && <><label>Company name<input required name="company" placeholder="e.g. ABC Logistics" minLength={2} /></label><label>Your name<input required name="name" placeholder="Full name" /></label></>}
          <label>Work email<input required type="email" name="email" placeholder="you@company.com" /></label>
          <label>Password<input required type="password" name="password" placeholder={register ? 'At least 12 characters' : 'Your password'} minLength={register ? 12 : 1} /></label>
          <button className="primary full" disabled={busy}>{busy ? <LoaderCircle className="spin" size={17} /> : null}{register ? 'Create workspace' : 'Sign in'}<ArrowUpRight size={17} /></button>
          <div className="switch-auth">{register ? 'Already have an account?' : 'New to FleetIQ?'} <button type="button" onClick={() => setRegister(!register)}>{register ? 'Sign in' : 'Create workspace'}</button></div>
          <div className="form-trust"><LockKeyhole size={14} /> Your data is private to your company</div>
        </form>
      </div>
    </div>
  )
}
