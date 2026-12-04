import { reactive } from 'vue'

const KEY = 'lampo_token'

function load() {
  try { return localStorage.getItem(KEY) } catch { return null }
}

export const auth = reactive({ token: load() })

// A simple "event bus": App.vue refreshes the alert badge when this changes
export const bus = reactive({ alertsChanged: 0 })

export function setToken(token) {
  auth.token = token
  try {
    if (token) localStorage.setItem(KEY, token)
    else localStorage.removeItem(KEY)
  } catch { /* private browsing etc. – the token is kept in memory only */ }
}

export class ApiError extends Error {
  constructor(status, message) {
    super(message)
    this.status = status
  }
}

export async function api(path, { method = 'GET', body } = {}) {
  const headers = { Accept: 'application/json' }
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  if (auth.token) headers.Authorization = `Bearer ${auth.token}`

  // BASE_URL = '/' in development, '/lampo/' when built for a sub-path (VITE_BASE=/lampo/)
  const res = await fetch(`${import.meta.env.BASE_URL}api${path}`, {
    method,
    headers,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  })
  if (res.status === 401 && path !== '/auth/login') {
    setToken(null)
    window.location.assign(`${import.meta.env.BASE_URL}login`)
    throw new ApiError(401, 'Kirjaudu uudelleen')
  }
  const data = res.headers.get('content-type')?.includes('json') ? await res.json() : null
  if (!res.ok) {
    let msg = data?.detail ?? res.statusText
    if (Array.isArray(msg)) msg = msg.map((d) => d.msg).join(', ')
    throw new ApiError(res.status, msg)
  }
  return data
}

export async function login(password) {
  const data = await api('/auth/login', { method: 'POST', body: { password, client: 'web' } })
  setToken(data.token)
}

export function logout() {
  setToken(null)
}

// Shared formatting (Finnish locale)
export const fmtTemp = (v, digits = 1) => (v === null || v === undefined ? '–' : `${Number(v).toFixed(digits)} °C`)

export function fmtTime(iso) {
  if (!iso) return '–'
  return new Date(iso).toLocaleString('fi-FI', { day: 'numeric', month: 'numeric', hour: '2-digit', minute: '2-digit' })
}

export const STATUS_LABELS = {
  Stop: 'Seis',
  HotWater: 'Lämmittää käyttövettä',
  Heating: 'Lämmittää',
  Cooling: 'Jäähdyttää',
  Defrost: 'Sulatus',
  FrostProtect: 'Jäätymissuojaus',
  Legionella: 'Legionellasuojaus',
  Idle: 'Lepotila',
}
