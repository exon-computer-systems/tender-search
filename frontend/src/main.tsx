import { SubmitEvent, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import './styles.css'

type Tender = {
  source: string; record_id: string; notice_type?: string; title: string;
  publication_date: string; bid_submission_deadline?: string;
  contracting_authority_name?: string; city?: string; voivodeship?: string;
  cpv_code?: string; cpv_description?: string; notice_url?: string; direct_url?: string;
  has_fallbacks: boolean; is_new: boolean
}
type User = { id: number; email: string; must_change_password?: boolean }
const today = new Date().toISOString().slice(0, 10)
const sevenDaysAgo = new Date(Date.now() - 7 * 86400000).toISOString().slice(0, 10)
const api = 'http://localhost:8000/api'
function formatPublicationDate(date: string): string {
  if (date.startsWith('[')) return date
  const match = date.match(/^\d{4}-\d{2}-\d{2}/)
  return match ? match[0] : date
}

function AuthPanel({ user, onLoggedIn, onLoggedOut }: { user: User | null; onLoggedIn: (user: User) => void; onLoggedOut: () => void }) {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [submitting, setSubmitting] = useState(false)

  async function handleSubmit(event: SubmitEvent) {
    event.preventDefault(); setSubmitting(true); setError('')
    try {
      const loginResponse = await fetch(`${api}/auth/login`, { method: 'POST', credentials: 'include', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ email, password }) })
      const loginPayload = await loginResponse.json()
      if (!loginResponse.ok) throw new Error(loginPayload.detail || 'Nie udało się zalogować')
      onLoggedIn(loginPayload)
      setEmail(''); setPassword('')
    } catch (err) { setError(err instanceof Error ? err.message : 'Nie udało się połączyć z API') }
    finally { setSubmitting(false) }
  }

  async function handleLogout() {
    await fetch(`${api}/auth/logout`, { method: 'POST', credentials: 'include' })
    onLoggedOut()
  }

  if (user) return <div className="auth-panel"><span>Zalogowano jako <strong>{user.email}</strong></span><button type="button" onClick={handleLogout}>Wyloguj</button></div>

  return <div className="auth-panel">
    <form onSubmit={handleSubmit}>
      <input type="email" placeholder="E-mail" value={email} onChange={e => setEmail(e.target.value)} required />
      <input type="password" placeholder="Hasło" value={password} onChange={e => setPassword(e.target.value)} required />
      <button disabled={submitting}>{submitting ? 'Chwila…' : 'Zaloguj'}</button>
    </form>
    {error && <p className="error">{error}</p>}
  </div>
}

function ChangePasswordForm({ email, onChanged }: { email: string; onChanged: () => void }) {
  const [currentPassword, setCurrentPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [error, setError] = useState('')
  const [submitting, setSubmitting] = useState(false)

  async function handleSubmit(event: SubmitEvent) {
    event.preventDefault(); setSubmitting(true); setError('')
    try {
      const response = await fetch(`${api}/auth/change-password`, { method: 'POST', credentials: 'include', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }) })
      const payload = await response.json()
      if (!response.ok) throw new Error(payload.detail || 'Nie udało się zmienić hasła')
      onChanged()
    } catch (err) { setError(err instanceof Error ? err.message : 'Nie udało się połączyć z API') }
    finally { setSubmitting(false) }
  }

  return <div className="auth-panel change-password">
    <form onSubmit={handleSubmit}>
      <p>Konto <strong>{email}</strong> wymaga ustawienia własnego hasła przed dalszym korzystaniem z aplikacji.</p>
      <input type="password" placeholder="Tymczasowe hasło" value={currentPassword} onChange={e => setCurrentPassword(e.target.value)} required />
      <input type="password" placeholder="Nowe hasło" value={newPassword} onChange={e => setNewPassword(e.target.value)} minLength={8} required />
      <button disabled={submitting}>{submitting ? 'Chwila…' : 'Ustaw nowe hasło'}</button>
    </form>
    {error && <p className="error">{error}</p>}
  </div>
}

function App() {
  const [user, setUser] = useState<User | null>(null)
  const [authChecked, setAuthChecked] = useState(false)
  const [tenders, setTenders] = useState<Tender[]>([])
  const [filtered, setFiltered] = useState<Tender[]>([])
  const [query, setQuery] = useState('')
  const [dateFrom, setDateFrom] = useState(sevenDaysAgo)
  const [dateTo, setDateTo] = useState(today)
  const [loading, setLoading] = useState(false)
  const [searchLoading, setSearchLoading] = useState(false)
  const [error, setError] = useState('')
  const [hasFetched, setHasFetched] = useState(false)
  const [showSearchTooltip, setShowSearchTooltip] = useState(false)

  useEffect(() => {
    fetch(`${api}/auth/me`, { credentials: 'include' })
      .then(response => response.ok ? response.json() : null)
      .then(setUser)
      .finally(() => setAuthChecked(true))
  }, [])

  const handleSearchKeyDown = async (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key !== 'Enter') return
    if (!query.trim()) {
      setFiltered(tenders)
      return
    }
    setSearchLoading(true)
    try {
      const response = await fetch(`${api}/tenders?q=${encodeURIComponent(query)}`, { credentials: 'include' })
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
      const response = await fetch(`${api}/fetch`, { method: 'POST', credentials: 'include', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ date_from: `${dateFrom}T00:00:00Z`, date_to: `${dateTo}T23:59:59Z`, active_only: true }) })
      const payload = await response.json()
      if (!response.ok) throw new Error(payload.detail || 'Nie udało się pobrać ogłoszeń BZP')
      setTenders(payload.records)
      setFiltered(payload.records)
      setQuery('')
    } catch (err) { setError(err instanceof Error ? err.message : 'Nie udało się połączyć z API') }
    finally { setLoading(false); setHasFetched(true) }
  }

  if (user?.must_change_password) return <main>
    <header><h1>Wyszukiwarka przetargów</h1></header>
    <ChangePasswordForm email={user.email} onChanged={() => setUser({ ...user, must_change_password: false })} />
  </main>

  return <main>
    <header><h1>Wyszukiwarka przetargów</h1>{authChecked && <AuthPanel user={user} onLoggedIn={setUser} onLoggedOut={() => setUser(null)} />}</header>
    <section className="controls"><form onSubmit={load}><label>Data publikacji od<input type="date" value={dateFrom} onChange={e => setDateFrom(e.target.value)} required /></label><label>do<input type="date" value={dateTo} onChange={e => setDateTo(e.target.value)} required /></label><button disabled={loading}>{loading ? 'Pobieranie…' : 'Pobierz ogłoszenia BZP'}</button></form>{error && <p className="error">{error}</p>}</section>
    <section className="results"><div className="result-head"><div><p className="eyebrow">WYNIKI</p><h2>Liczba ogłoszeń: {filtered.length}{searchLoading && ' (szukanie…)'}</h2></div><div className="search-container"><input className="search" value={query} onChange={e => setQuery(e.target.value)} onKeyDown={handleSearchKeyDown} disabled={searchLoading} /><button className="search-info" type="button" onClick={() => setShowSearchTooltip(!showSearchTooltip)} title="Informacje o wyszukiwaniu">i</button>{showSearchTooltip && <div className="search-tooltip">Szukaj po tytule, zamawiającym, mieście lub CPV</div>}</div></div>
      {filtered.length === 0 ? <div className="empty">{hasFetched ? 'Brak ogłoszeń w wybranym zakresie dat.' : 'Wybierz zakres dat i pobierz ogłoszenia, aby rozpocząć.'}</div> : <div className="cards">{filtered.map(t => <article key={`${t.source}-${t.record_id}`} className={t.has_fallbacks ? 'has-fallbacks' : ''}><div className="card-top"><span className="notice-type-group">{t.is_new && <span className="badge new">Nowe</span>}</span>{t.has_fallbacks && <span className="badge incomplete">Niekompletne dane</span>}</div><h3>{t.title}</h3><p className="authority">{t.contracting_authority_name || 'Brak danych o zamawiającym'}</p><dl><div><dt>Data publikacji</dt><dd className={t.publication_date.startsWith('[') ? 'fallback' : ''}>{formatPublicationDate(t.publication_date)}</dd></div><div><dt>Termin składania ofert</dt><dd>{t.bid_submission_deadline ? new Date(t.bid_submission_deadline).toLocaleString('pl-PL') : 'Brak danych'}</dd></div><div><dt>Lokalizacja</dt><dd>{[t.city, t.voivodeship].filter(Boolean).join(', ') || 'Brak danych'}</dd></div></dl>{(t.cpv_description || t.cpv_code) && <div className="cpv-section"><p>Kategoria / Kod CPV</p><div className="tags">{t.cpv_description && <span>{t.cpv_description}</span>}{t.cpv_code && <span>{t.cpv_code}</span>}</div></div>}<div className="links">{t.notice_url && <a href={t.notice_url} target="_blank" rel="noopener noreferrer">Ogłoszenie ↗</a>}{!t.notice_url && <span className="no-link">Link do ogłoszenia niedostępny</span>}{t.direct_url && <a href={t.direct_url} target="_blank" rel="noopener noreferrer">Postępowanie ↗</a>}{!t.direct_url && <span className="no-link">Link do postępowania niedostępny</span>}</div></article>)}</div>}
    </section>
  </main>
}
createRoot(document.getElementById('root')!).render(<App />)
