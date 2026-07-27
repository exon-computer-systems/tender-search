import { SubmitEvent, useState } from 'react'
import { createRoot } from 'react-dom/client'
import './styles.css'

type Tender = {
  source: string; record_id: string; notice_type?: string; title: string;
  publication_date: string; bid_submission_deadline?: string;
  contracting_authority_name?: string; city?: string; voivodeship?: string;
  cpv_code?: string; cpv_description?: string; notice_url?: string; direct_url?: string;
  has_fallbacks: boolean
}
const today = new Date().toISOString().slice(0, 10)
const sevenDaysAgo = new Date(Date.now() - 7 * 86400000).toISOString().slice(0, 10)
const api = 'http://localhost:8000/api'

function App() {
  const [tenders, setTenders] = useState<Tender[]>([])
  const [filtered, setFiltered] = useState<Tender[]>([])
  const [query, setQuery] = useState('')
  const [dateFrom, setDateFrom] = useState(sevenDaysAgo)
  const [dateTo, setDateTo] = useState(today)
  const [loading, setLoading] = useState(false)
  const [searchLoading, setSearchLoading] = useState(false)
  const [error, setError] = useState('')
  const [hasFetched, setHasFetched] = useState(false)

  const handleSearchKeyDown = async (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key !== 'Enter') return
    if (!query.trim()) {
      setFiltered(tenders)
      return
    }
    setSearchLoading(true)
    try {
      const response = await fetch(`${api}/tenders?q=${encodeURIComponent(query)}`)
      if (!response.ok) throw new Error('Search failed')
      const results = await response.json()
      setFiltered(results)
    } catch (err) {
      console.error('Search error:', err)
      setFiltered([])
    } finally {
      setSearchLoading(false)
    }
  }

  async function load(event: SubmitEvent) {
    event.preventDefault(); setLoading(true); setError('')
    try {
      const response = await fetch(`${api}/fetch`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ date_from: `${dateFrom}T00:00:00Z`, date_to: `${dateTo}T23:59:59Z`, active_only: true }) })
      const payload = await response.json()
      if (!response.ok) throw new Error(payload.detail || 'Nie udało się pobrać ogłoszeń BZP')
      setTenders(payload.records)
      setFiltered(payload.records)
      setQuery('')
    } catch (err) { setError(err instanceof Error ? err.message : 'Nie udało się połączyć z API') }
    finally { setLoading(false); setHasFetched(true) }
  }

  return <main>
    <header><h1>Wyszukiwarka przetargów</h1></header>
    <section className="controls"><form onSubmit={load}><label>Data publikacji od<input type="date" value={dateFrom} onChange={e => setDateFrom(e.target.value)} required /></label><label>do<input type="date" value={dateTo} onChange={e => setDateTo(e.target.value)} required /></label><button disabled={loading}>{loading ? 'Pobieranie…' : 'Pobierz ogłoszenia BZP'}</button></form>{error && <p className="error">{error}</p>}</section>
    <section className="results"><div className="result-head"><div><p className="eyebrow">WYNIKI</p><h2>Liczba postępowań: {filtered.length}{searchLoading && ' (szukanie…)'}</h2></div><input className="search" placeholder="Szukaj po tytule, zamawiającym, mieście lub CPV…" value={query} onChange={e => setQuery(e.target.value)} onKeyDown={handleSearchKeyDown} disabled={searchLoading} /></div>
      {filtered.length === 0 ? <div className="empty">{hasFetched ? 'Brak ogłoszeń w wybranym zakresie dat.' : 'Wybierz zakres dat i pobierz ogłoszenia, aby rozpocząć.'}</div> : <div className="cards">{filtered.map(t => <article key={`${t.source}-${t.record_id}`} className={t.has_fallbacks ? 'has-fallbacks' : ''}><div className="card-top"><span className="badge">{t.source}</span><span>{t.notice_type || 'Ogłoszenie'}</span>{t.has_fallbacks && <span className="badge incomplete">Niekompletne dane</span>}</div><h3>{t.title}</h3><p className="authority">{t.contracting_authority_name || 'Brak danych o zamawiającym'}</p><dl><div><dt>Data publikacji</dt><dd className={t.publication_date.startsWith('[') ? 'fallback' : ''}>{t.publication_date}</dd></div><div><dt>Termin składania ofert</dt><dd>{t.bid_submission_deadline ? new Date(t.bid_submission_deadline).toLocaleString('pl-PL') : 'Brak danych'}</dd></div><div><dt>Lokalizacja</dt><dd>{[t.city, t.voivodeship].filter(Boolean).join(', ') || 'Brak danych'}</dd></div></dl>{(t.cpv_description || t.cpv_code) && <div className="cpv-section"><p>Kategoria / Kod CPV</p><div className="tags">{t.cpv_description && <span>{t.cpv_description}</span>}{t.cpv_code && <span>{t.cpv_code}</span>}</div></div>}<div className="links">{t.notice_url && <a href={t.notice_url} target="_blank" rel="noopener noreferrer">Ogłoszenie ↗</a>}{!t.notice_url && <span className="no-link">Link do ogłoszenia niedostępny</span>}{t.direct_url && <a href={t.direct_url} target="_blank" rel="noopener noreferrer">Postępowanie ↗</a>}{!t.direct_url && <span className="no-link">Link do postępowania niedostępny</span>}</div></article>)}</div>}
    </section>
  </main>
}
createRoot(document.getElementById('root')!).render(<App />)
