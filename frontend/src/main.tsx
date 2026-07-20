import { FormEvent, useMemo, useState } from 'react' // Change FormEvent for something else, as it's deprecated. SubmitEvent is allegedly the replacement.
import { createRoot } from 'react-dom/client'
import './styles.css'

type Tender = {
  source: string; record_id: string; notice_type?: string; title?: string;
  publication_date?: string; bid_submission_deadline?: string;
  contracting_authority_name?: string; city?: string; voivodeship?: string;
  cpv_codes: string[]; industry_categories: string[]; notice_url?: string; direct_url?: string // cpv_codes should contain only one code.
}
const today = new Date().toISOString().slice(0, 10)
const sevenDaysAgo = new Date(Date.now() - 7 * 86400000).toISOString().slice(0, 10)
const api = 'http://localhost:8000/api'
const categoryLabels: Record<string, string> = { // This mapping is redundant, as the CPV codes already contain the category name in Polish.
  'Agriculture & food': 'Rolnictwo i żywność', 'Energy & fuels': 'Energia i paliwa', 'Mining materials': 'Materiały wydobywcze',
  'Food & beverages': 'Żywność i napoje', 'Clothing & textiles': 'Odzież i tekstylia', 'Printing': 'Druk',
  'Chemicals': 'Chemia', 'IT equipment': 'Sprzęt informatyczny', 'Electrical equipment': 'Sprzęt elektryczny',
  'Telecommunications': 'Telekomunikacja', 'Medical equipment': 'Sprzęt medyczny', 'Transport equipment': 'Sprzęt transportowy',
  'Security & defence': 'Bezpieczeństwo i obrona', 'Sports & leisure': 'Sport i rekreacja', 'Laboratory equipment': 'Sprzęt laboratoryjny',
  'Furniture & cleaning': 'Meble i sprzątanie', 'Water': 'Gospodarka wodna', 'Industrial machinery': 'Maszyny przemysłowe',
  'Mining machinery': 'Maszyny górnicze', 'Construction materials': 'Materiały budowlane', 'Construction work': 'Roboty budowlane',
  'Software & information systems': 'Oprogramowanie i systemy informacyjne', 'Repair & maintenance': 'Naprawy i konserwacja',
  'Installation services': 'Usługi instalacyjne', 'Hospitality': 'Hotelarstwo', 'Transport services': 'Usługi transportowe',
  'Travel & logistics': 'Podróże i logistyka', 'Postal & telecom services': 'Usługi pocztowe i telekomunikacyjne', 'Utilities': 'Usługi komunalne',
  'Financial services': 'Usługi finansowe', 'Real-estate services': 'Usługi nieruchomości', 'Architecture & engineering': 'Architektura i inżynieria',
  'IT services': 'Usługi informatyczne', 'Research & development': 'Badania i rozwój', 'Public administration': 'Administracja publiczna',
  'Business & legal services': 'Usługi biznesowe i prawne', 'Education': 'Edukacja', 'Health & social work': 'Zdrowie i pomoc społeczna',
  'Waste & environmental': 'Odpady i środowisko', 'Recreation & culture': 'Rekreacja i kultura', 'Other community services': 'Pozostałe usługi społeczne', Other: 'Inne'
}

function App() {
  const [tenders, setTenders] = useState<Tender[]>([])
  const [query, setQuery] = useState('')
  const [dateFrom, setDateFrom] = useState(sevenDaysAgo)
  const [dateTo, setDateTo] = useState(today)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase()
    return q ? tenders.filter(t => [t.title, t.contracting_authority_name, t.city, ...t.cpv_codes].filter(Boolean).join(' ').toLowerCase().includes(q)) : tenders // This filtering already appears in the backend, so why does it appear here?
  }, [query, tenders])

  async function load(event: FormEvent) {
    event.preventDefault(); setLoading(true); setError('')
    try {
      const response = await fetch(`${api}/fetch`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ date_from: `${dateFrom}T00:00:00Z`, date_to: `${dateTo}T23:59:59Z`, active_only: true }) })
      const payload = await response.json()
      if (!response.ok) throw new Error(payload.detail || 'Nie udało się pobrać ogłoszeń BZP')
      setTenders(payload.records)
    } catch (err) { setError(err instanceof Error ? err.message : 'Nie udało się połączyć z API') }
    finally { setLoading(false) }
  }
  return <main>
    <header><h1>Wyszukiwarka przetargów</h1></header>
    <section className="controls"><form onSubmit={load}><label>Data publikacji od<input type="date" value={dateFrom} onChange={e => setDateFrom(e.target.value)} required /></label><label>do<input type="date" value={dateTo} onChange={e => setDateTo(e.target.value)} required /></label><button disabled={loading}>{loading ? 'Pobieranie…' : 'Pobierz ogłoszenia BZP'}</button></form>{error && <p className="error">{error}</p>}</section>
    <section className="results"><div className="result-head"><div><p className="eyebrow">WYNIKI</p><h2>Liczba postępowań: {filtered.length}</h2></div><input className="search" placeholder="Szukaj po tytule, zamawiającym, mieście lub CPV…" value={query} onChange={e => setQuery(e.target.value)} /></div>
      {filtered.length === 0 ? <div className="empty">Wybierz zakres dat i pobierz ogłoszenia, aby rozpocząć.</div> /* This condition doesn't take into account a situation, where there's just no available notices in selected date range. */ : <div className="cards">{filtered.map(t => <article key={`${t.source}-${t.record_id}`}><div className="card-top"><span className="badge">{t.source}</span><span>{t.notice_type || 'Ogłoszenie'}</span></div><h3>{t.title || 'Postępowanie bez tytułu'}</h3><p className="authority">{t.contracting_authority_name || 'Brak danych o zamawiającym'}</p><dl><div><dt>Termin składania ofert</dt><dd>{t.bid_submission_deadline ? new Date(t.bid_submission_deadline).toLocaleString('pl-PL') : 'Brak danych'}</dd></div><div><dt>Lokalizacja</dt><dd>{[t.city, t.voivodeship].filter(Boolean).join(', ') || 'Brak danych'}</dd></div></dl>{(t.industry_categories.length > 0 || t.cpv_codes.length > 0) && <div className="cpv-section"><p>Kategoria / Kod CPV</p><div className="tags">{t.industry_categories.map(c => <span key={c}>{categoryLabels[c] /* Adjust this code after removing categoryLabels. */ || c}</span>)}{t.cpv_codes.map(c => <span key={c}>{c}</span>)}</div></div>}<div className="links">{t.notice_url && <a href={t.notice_url} target="_blank">Ogłoszenie ↗</a>}{t.direct_url && <a href={t.direct_url} /* add noopener and noreferer to notice_url and direct_url */ target="_blank">Postępowanie ↗</a>}</div></article>)}</div>} /* Adjust code using cpv_codes and industry_categories in this line after making changes of these variables in the backend. */
    </section>
  </main>
}
createRoot(document.getElementById('root')!).render(<App />)
