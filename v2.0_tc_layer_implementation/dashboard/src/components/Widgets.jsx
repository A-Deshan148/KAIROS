import { useEffect, useRef, useState } from 'react'

export function AnimatedNumber({ value, decimals = 1 }) {
  const target = Number(value) || 0
  const [shown, setShown] = useState(target)
  const from = useRef(target)

  useEffect(() => {
    const begin = from.current
    const start = performance.now()
    let raf
    const tick = (t) => {
      const p = Math.min(1, (t - start) / 600)
      const v = begin + (target - begin) * (1 - Math.pow(1 - p, 3))
      from.current = v
      setShown(v)
      if (p < 1) raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(raf)
  }, [target])

  return <>{shown.toFixed(decimals)}</>
}

export function MetricCard({ label, value, color }) {
  return (
    <div className="metric" style={{ '--accent': color }}>
      <span className="metric-label">{label}</span>
      <span className="metric-value"><AnimatedNumber value={value} /></span>
      <i className="metric-bar" />
    </div>
  )
}

export const SLICES = [
  { key: 'embb', label: 'eMBB', color: '#00e5b0' },
  { key: 'urllc', label: 'uRLLC', color: '#ff3d6e' },
  { key: 'mmtc', label: 'mMTC', color: '#6c7bff' },
]

export function SliceDonut({ values, total }) {
  const R = 78
  const C = 2 * Math.PI * R
  const sum = SLICES.reduce((s, x) => s + (Number(values[x.key]) || 0), 0)
  let offset = 0

  return (
    <div className="donut-wrap">
      <svg viewBox="0 0 220 220" className="donut">
        <defs>
          <filter id="glow" x="-30%" y="-30%" width="160%" height="160%">
            <feGaussianBlur stdDeviation="3.5" result="b" />
            <feMerge><feMergeNode in="b" /><feMergeNode in="SourceGraphic" /></feMerge>
          </filter>
        </defs>
        <circle className="ring ring-a" cx="110" cy="110" r="104" />
        <circle className="ring ring-b" cx="110" cy="110" r="96" />
        <g transform="rotate(-90 110 110)">
          <circle cx="110" cy="110" r={R} fill="none" stroke="rgba(255,255,255,.07)" strokeWidth="18" />
          {sum > 0 && SLICES.map((s) => {
            const len = ((Number(values[s.key]) || 0) / sum) * C
            const el = (
              <circle
                key={s.key} cx="110" cy="110" r={R} fill="none"
                stroke={s.color} strokeWidth="18" filter="url(#glow)"
                strokeDasharray={`${Math.max(len - 2, 0)} ${C}`}
                strokeDashoffset={-offset}
                style={{ transition: 'stroke-dasharray .8s ease, stroke-dashoffset .8s ease' }}
              />
            )
            offset += len
            return el
          })}
        </g>
        <text x="110" y="104" textAnchor="middle" className="donut-label">TOTAL</text>
        <text x="110" y="128" textAnchor="middle" className="donut-total">{Number(total).toFixed(1)}</text>
        <text x="110" y="144" textAnchor="middle" className="donut-label">Mbps</text>
      </svg>
      <ul className="legend">
        {SLICES.map((s) => (
          <li key={s.key}><i style={{ background: s.color, boxShadow: `0 0 8px ${s.color}` }} />{s.label}</li>
        ))}
      </ul>
    </div>
  )
}