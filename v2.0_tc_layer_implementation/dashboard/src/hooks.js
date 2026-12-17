import { useEffect, useState } from 'react'

export const WS_URI = 'ws://192.168.137.175:8765'

// Live stream from the Pi, auto-reconnect every 3s
export function usePiStream() {
  const [data, setData] = useState({ active_flows: [], live_rates: {} })
  const [connected, setConnected] = useState(false)

  useEffect(() => {
    let ws, timer
    let stopped = false
    const connect = () => {
      ws = new WebSocket(WS_URI)
      ws.onopen = () => setConnected(true)
      ws.onmessage = (e) => {
        try { setData(JSON.parse(e.data)) } catch { /* ignore bad frame */ }
      }
      ws.onclose = () => {
        if (stopped) return
        setConnected(false)
        timer = setTimeout(connect, 3000)
      }
      ws.onerror = () => ws.close()
    }
    connect()
    return () => { stopped = true; clearTimeout(timer); ws && ws.close() }
  }, [])

  return { data, connected }
}

// Applied rules per IP from api_server.py, refreshed every 2s (keeps last good copy on failure)
export function useRules(intervalMs = 2000) {
  const [rules, setRules] = useState({})
  const [error, setError] = useState(null)

  useEffect(() => {
    let alive = true
    const load = async () => {
      try {
        const r = await fetch('/api/rules')
        if (!r.ok) throw new Error(`HTTP ${r.status}`)
        const json = await r.json()
        if (alive) { setRules(json); setError(null) }
      } catch (e) {
        if (alive) setError(e.message)
      }
    }
    load()
    const id = setInterval(load, intervalMs)
    return () => { alive = false; clearInterval(id) }
  }, [intervalMs])

  return { rules, error }
}

// Current time in seconds, ticking every second (drives the "Ns left" countdown)
export function useNow() {
  const [now, setNow] = useState(Date.now() / 1000)
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now() / 1000), 1000)
    return () => clearInterval(id)
  }, [])
  return now
}

// Same rules as status_text() in ui.py. IP blocks and MAC blocks are shown as separate tags.
export function statusParts(rule, now) {
  if (!rule) return []
  const parts = []
  const byMac = !!rule.blocked_mac
  const byIp = !!rule.blocked_ip || (!!rule.blocked && !byMac)   // old entries only had "blocked" (an IP block)
  if (byMac) parts.push({ type: 'blocked', kind: 'mac', label: 'MAC BLOCKED', title: rule.blocked_mac })
  if (byIp) parts.push({ type: 'blocked', kind: 'ip', label: 'IP BLOCKED' })
  if (rule.cap_mbps) parts.push({ type: 'capped', label: `CAPPED ${rule.cap_mbps} Mbps` })
  const remaining = (rule.slice_until || 0) - now
  if (rule.slice && remaining > 0) {
    parts.push({
      type: 'forced',
      label: `FORCED → ${rule.slice.toUpperCase()} (${Math.ceil(remaining)}s left)`,
    })
  }
  return parts
}