import { useEffect, useRef, useState } from 'react'

export default function ChatPanel() {
  const [messages, setMessages] = useState([])
  const [input, setInput] = useState('')
  const [busy, setBusy] = useState(false)
  const endRef = useRef(null)

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [messages, busy])

  const send = async () => {
    const prompt = input.trim()
    if (!prompt || busy) return
    const history = messages.map(({ role, content }) => ({ role, content }))
    setMessages((m) => [...m, { role: 'user', content: prompt }])
    setInput('')
    setBusy(true)

    let answer
    let thinking = ''
    try {
      const r = await fetch('/agent/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message: prompt, history }),
      })
      if (!r.ok) throw new Error(`HTTP ${r.status}`)
      const data = await r.json()
      answer = data.reply
      thinking = data.thinking || ''
    } catch (e) {
      answer = `⚠️ Ollama Error: ${e.message}`
    }
    setMessages((m) => [...m, { role: 'assistant', content: answer, thinking }])
    setBusy(false)
  }

  return (
    <div className="chat">
      <div className="chat-log">
        {messages.length === 0 && <div className="empty">Ask the copilot about your network…</div>}
        {messages.map((m, i) => (
          <div key={i} className={`bubble ${m.role}`}>
            <span className="who">{m.role === 'user' ? 'YOU' : 'AGENT'}</span>
            {m.thinking && (
              <details className="think">
                <summary>🧠 Thinking</summary>
                <pre>{m.thinking}</pre>
              </details>
            )}
            <p>{m.content}</p>
          </div>
        ))}
        {busy && (
          <div className="bubble assistant">
            <span className="who">AGENT</span>
            <p className="thinking">Agent is thinking <i /><i /><i /></p>
          </div>
        )}
        <div ref={endRef} />
      </div>
      <div className="chat-input">
        <input
          value={input}
          disabled={busy}
          placeholder="Ask the agent..."
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => e.key === 'Enter' && send()}
        />
        <button onClick={send} disabled={busy || !input.trim()}>SEND ➤</button>
      </div>
    </div>
  )
}