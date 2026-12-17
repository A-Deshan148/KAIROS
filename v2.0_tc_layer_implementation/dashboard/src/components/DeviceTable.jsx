import { statusParts } from '../hooks'

export default function DeviceTable({ flows, rules, now, connected, rulesError }) {
  // Devices with a rule but no longer in the Pi's flow list still get a row (e.g. blocked ones)
  const rows = flows.map((f) => ({ ...f }))
  const known = new Set(flows.map((f) => f.ip))
  Object.entries(rules).forEach(([ip, rule]) => {
    if (!known.has(ip) && statusParts(rule, now).length) rows.push({ ip, slice: '—' })
  })

  if (!rows.length) {
    return (
      <div className="empty">
        {connected ? 'Connected. No active devices yet.' : 'Waiting for data from Raspberry Pi...'}
      </div>
    )
  }

  return (
    <div className="devices">
      <div className="dev-head"><span>Device IP</span><span>Assigned Slice</span><span>Status</span></div>
      {rows.map((row) => {
        const parts = statusParts(rules[row.ip], now)
        const blocked = parts.some((p) => p.type === 'blocked')
        return (
          <div key={row.ip} className={`dev-row ${blocked ? 'is-blocked' : ''}`}>
            <span className="dev-ip">
              {blocked
                ? <span className="glitch" data-text={row.ip}>{row.ip}</span>
                : row.ip}
            </span>
            <span>
              <b className={`slice-chip s-${String(row.slice).toLowerCase()}`}>{row.slice}</b>
            </span>
            <span className="dev-status">
              {parts.length === 0 && <em className="none">—</em>}
              {parts.map((p) => (
                <b key={p.label} className={`tag tag-${p.type}${p.kind ? ` tag-${p.kind}` : ''}`} title={p.title}>{p.label}</b>
              ))}
              {blocked && <b className="stamp">ACCESS DENIED</b>}
            </span>
          </div>
        )
      })}
      {rulesError && <p className="warn">⚠️ Could not refresh rules from the API: {rulesError}</p>}
    </div>
  )
}