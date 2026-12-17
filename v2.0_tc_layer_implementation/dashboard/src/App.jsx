import { usePiStream, useRules, useNow } from './hooks'
import { MetricCard, SliceDonut } from './components/Widgets'
import DeviceTable from './components/DeviceTable'
import ChatPanel from './components/ChatPanel'

export default function App() {
  const { data, connected } = usePiStream()
  const { rules, error } = useRules()
  const now = useNow()

  const rates = data.live_rates || {}
  const total = rates.total_mbps ?? 15
  const embb = rates.embb_mbps ?? 0
  const urllc = rates.urllc_mbps ?? 0
  const mmtc = rates.mmtc_mbps ?? 0

  // e.g. "10.42.0.16 (MAC)" or "10.42.0.17 (MAC+IP)" so the banner says how each device is blocked
  const blockedIps = Object.entries(rules)
    .filter(([, r]) => r.blocked)
    .map(([id, r]) => {
      const byMac = !!r.blocked_mac
      const byIp = !!r.blocked_ip || !byMac
      return `${id} (${[byMac && 'MAC', byIp && 'IP'].filter(Boolean).join('+')})`
    })

  return (
    <div className={`app ${blockedIps.length ? 'threat' : ''}`}>
      <div className="bg-grid" />
      <div className="bg-glow" />
      <div className="scanline" />

      <header className="top">
        <h1>KAIROS <span>// NETWORK ORCHESTRATOR</span></h1>
        <div className={`link ${connected ? 'up' : 'down'}`}>
          <i /> {connected ? 'PI LINK ONLINE' : 'SEARCHING FOR PI…'}
        </div>
      </header>

      {blockedIps.length > 0 && (
        <div className="alert-banner">
          ⚠ THREAT CONTAINED — {blockedIps.length} DEVICE{blockedIps.length > 1 ? 'S' : ''} BLOCKED:
          <b> {blockedIps.join('  •  ')}</b>
        </div>
      )}

      <main className="grid">
        <section className="panel">
          <h2>Live Network State</h2>
          <div className="panel-body">
            <div className="metrics">
              <MetricCard label="Total Capacity (Mbps)" value={total} color="#00e5ff" />
              <MetricCard label="eMBB (Mbps)" value={embb} color="#00e5b0" />
              <MetricCard label="uRLLC (Mbps)" value={urllc} color="#ff3d6e" />
              <MetricCard label="mMTC (Mbps)" value={mmtc} color="#6c7bff" />
            </div>
            <SliceDonut values={{ embb, urllc, mmtc }} total={total} />
            <h3>Active Connected Devices</h3>
            <DeviceTable
              flows={data.active_flows || []}
              rules={rules}
              now={now}
              connected={connected}
              rulesError={error}
            />
          </div>
        </section>

        <section className="panel">
          <h2>Agent Copilot</h2>
          <div className="panel-body no-pad"><ChatPanel /></div>
        </section>
      </main>
    </div>
  )
}