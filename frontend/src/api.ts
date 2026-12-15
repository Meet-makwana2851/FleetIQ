const BASE = import.meta.env.VITE_API_URL || `http://${window.location.hostname}:8000`
export type Company = { id: string; name: string; role: string }
export type Capability = { key: string; status: 'available'|'partial'|'unavailable'|'blocked'; reason: string; records: number }
export type Metric = { key: string; value: string|number; unit: string; definition: string; source: string; limitation?: string }
export type TrendPoint = { month: string; value: string }
export type Overview = { reporting_period: string; timezone: string; metrics: Metric[]; capabilities: Capability[]; trends?: Record<string,TrendPoint[]>; trend_limitations?: Record<string,string> }
export class Api {
  token = localStorage.getItem('fleetiq_token') || ''
  refreshToken = localStorage.getItem('fleetiq_refresh') || ''
  tenant = localStorage.getItem('fleetiq_tenant') || ''
  async request<T>(path: string, init: RequestInit = {}, retry = true): Promise<T> {
    const headers = new Headers(init.headers)
    if (this.token) headers.set('Authorization', `Bearer ${this.token}`)
    if (this.tenant) headers.set('X-Tenant-ID', this.tenant)
    if (init.body && !(init.body instanceof FormData)) headers.set('Content-Type', 'application/json')
    const response = await fetch(BASE + path, { ...init, headers, credentials: 'include' })
    if (response.status === 401 && retry && this.refreshToken && !path.startsWith('/auth/')) {
      const ref = await fetch(BASE + '/auth/refresh', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ refresh_token: this.refreshToken }), credentials: 'include' })
      if (ref.ok) {
        const tokens = await ref.json()
        this.setTokens(tokens.access_token, tokens.refresh_token)
        return this.request<T>(path, init, false)
      }
    }
    if (!response.ok) { const body = await response.json().catch(() => ({})); throw new Error(body.detail || `Request failed (${response.status})`) }
    return response.status === 204 ? undefined as T : response.json()
  }
  setTokens(access: string, refresh?: string) {
    this.token = access; localStorage.setItem('fleetiq_token', access)
    if (refresh) { this.refreshToken = refresh; localStorage.setItem('fleetiq_refresh', refresh) }
  }
  async login(email: string, password: string, company?: string) {
    const t = await this.request<{access_token:string;refresh_token?:string}>('/auth/login', {method:'POST', body:JSON.stringify({email,password})})
    this.setTokens(t.access_token, t.refresh_token)
    const companies = await this.request<Company[]>('/auth/companies')
    const active = companies.find(c => c.id === company) || companies[0]
    if (!active) throw new Error('This account does not belong to a company yet')
    this.select(active.id)
    return active
  }
  async register(company_name:string, full_name:string, email:string, password:string) {
    const t = await this.request<{access_token:string;refresh_token?:string}>('/auth/register', {method:'POST', body:JSON.stringify({company_name,full_name,email,password})})
    this.setTokens(t.access_token, t.refresh_token)
    const companies=await this.request<Company[]>('/auth/companies'); this.select(companies[0].id); return companies[0]
  }
  select(id:string) { this.tenant=id; localStorage.setItem('fleetiq_tenant',id) }
  logout() {
    if (this.refreshToken) void fetch(BASE + '/auth/logout', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ refresh_token: this.refreshToken }), credentials: 'include' }).catch(() => {})
    this.token=''; this.refreshToken=''; this.tenant=''; localStorage.removeItem('fleetiq_token'); localStorage.removeItem('fleetiq_refresh'); localStorage.removeItem('fleetiq_tenant')
  }
}
export const api = new Api()
