import { useCallback, useEffect, useState, type FormEvent } from 'react';
import Markdown from 'react-markdown';
import { apiBaseUrl, supabase, type Profile } from './auth';
import tutorRobot from '../assets/edumaster-robot.webp';

type Suggestion = {
  id: string; course_id: string; course_title: string; kind: string;
  source: string; model_version: null; rationale: string; evidence: string;
  expected_impact: string; priority: number; status: string;
  review_status: string; review_note: string; feedback_useful: boolean | null;
  created_at: string; expires_at: string; student_id?: string;
};
type Answer = { answer: string; explanation: string; source: string; course_id: string | null; model_version: null };
type ResponseList = { recommendations: Suggestion[]; summary?: { total: number; accepted: number; useful: number } };
type TutorStatus = { configured: boolean; provider: string };
type TutorTurn = { question: string; response: Answer };
const tutorExamples = [
  { label: 'Pregunta lo que quieras', question: 'Cuéntame un dato curioso sobre el océano.', mark: '✦' },
  { label: 'Consultar mi avance', question: '¿Cuál es mi progreso en mis cursos?', mark: '◫' },
  { label: 'Aprender algo nuevo', question: 'Explícame qué es una red neuronal con un ejemplo sencillo.', mark: '✓' },
];

async function request<T>(path: string, method = 'GET', body?: unknown, timeoutMs = 15000): Promise<T> {
  const session = (await supabase?.auth.getSession())?.data.session;
  if (!session) throw new Error('Tu sesión venció. Inicia sesión otra vez.');
  const response = await fetch(`${apiBaseUrl}/api/v1/guidance${path}`, {
    method,
    signal: AbortSignal.timeout(timeoutMs),
    headers: { Authorization: `Bearer ${session.access_token}`,
      ...(body ? { 'Content-Type': 'application/json' } : {}) },
    ...(body ? { body: JSON.stringify(body) } : {}),
  });
  if (!response.ok) {
    const problem = await response.json().catch(() => null) as { detail?: string } | null;
    throw new Error(problem?.detail || `No se pudo completar la acción (${response.status}).`);
  }
  return response.json() as Promise<T>;
}

const statusText: Record<string, string> = {
  new: 'Nueva', accepted: 'Aceptada', discarded: 'Descartada',
  completed: 'Completada', expired: 'Expirada',
};
const reviewText: Record<string, string> = {
  pending: 'Pendiente de revisión docente',
  approved: 'Revisada y aprobada',
  rejected: 'Descartada por revisión docente',
};

export default function GuidancePage({ section, profile, onNavigate }: {
  section: 'tutor' | 'recommendations'; profile: Profile; onNavigate: (id: string) => void;
}) {
  const student = profile.role === 'student';
  const [items, setItems] = useState<Suggestion[]>([]);
  const [summary, setSummary] = useState<ResponseList['summary']>();
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [question, setQuestion] = useState('');
  const [reviewNotes, setReviewNotes] = useState<Record<string, string>>({});
  const [recommendationView, setRecommendationView] = useState<'active' | 'history'>('active');
  const [turns, setTurns] = useState<TutorTurn[]>([]);
  const [tutorStatus, setTutorStatus] = useState<'checking' | 'configured' | 'disabled' | 'unavailable'>('checking');
  const reload = useCallback(async () => {
    const result = await request<ResponseList>(student ? '/recommendations' : '/reviews');
    setItems(result.recommendations); setSummary(result.summary);
  }, [student]);
  useEffect(() => {
    if (section !== 'recommendations') { setLoading(false); return; }
    let active = true;
    setLoading(true);
    void reload().catch(e => { if (active) setError((e as Error).message); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [reload, section]);
  useEffect(() => {
    if (section !== 'tutor' || !student) return;
    let active = true;
    void request<TutorStatus>('/tutor/status').then(result => {
      if (active) setTutorStatus(result.configured ? 'configured' : 'disabled');
    }).catch(() => { if (active) setTutorStatus('unavailable'); });
    return () => { active = false; };
  }, [section, student]);

  const run = async (action: () => Promise<unknown>) => {
    setBusy(true); setError('');
    try { await action(); await reload(); }
    catch (e) { setError((e as Error).name === 'TimeoutError'
      ? 'La API tardó demasiado en responder.' : (e as Error).message); }
    finally { setBusy(false); }
  };
  const ask = (event: FormEvent) => {
    event.preventDefault();
    const submitted = question.trim();
    if (!submitted || busy) return;
    setBusy(true); setError('');
    const history = turns.filter(turn => turn.response.source === 'cloudflare-workers-ai').slice(-3)
      .map(turn => ({ question: turn.question, answer: turn.response.answer.slice(0, 1000) }));
    void request<Answer>('/tutor', 'POST', { question: submitted, history }, 45000)
      .then(response => { setTurns(previous => [...previous, { question: submitted, response }]); setQuestion(''); })
      .catch(e => setError((e as Error).name === 'TimeoutError'
        ? 'La API tardó demasiado en responder. Inténtalo de nuevo.' : (e as Error).message))
      .finally(() => setBusy(false));
  };
  const activeItems = items.filter(item => ['new', 'accepted'].includes(item.status) && new Date(item.expires_at).getTime() > Date.now());
  const historyItems = items.filter(item => !activeItems.includes(item));
  const visibleItems = recommendationView === 'active' ? activeItems : historyItems;
  const waitingCount = activeItems.filter(item => item.review_status === 'pending').length;
  const approvedCount = activeItems.filter(item => item.review_status === 'approved').length;
  if (!student && !['teacher', 'coordinator', 'admin', 'superadmin'].includes(profile.role)) {
    return <p role="alert">Esta sección requiere una cuenta académica autorizada.</p>;
  }
  if (section === 'tutor') return <div className="tutor-page">
    <header className="tutor-hero">
      <div className="tutor-hero-copy">
        <span className="tutor-kicker"><span className="tutor-kicker-dot"/> EDUMASTER INTELLIGENCE</span>
        <h2>Una idea, una duda, <em>una conversación.</em></h2>
        <p>Conversa sobre cualquier tema con la IA o consulta tu avance académico con datos reales de EduMaster. Cada respuesta muestra su origen.</p>
        <div className="tutor-hero-tags"><span>✦ Conversación con Cloudflare</span><span>◫ Progreso desde EduMaster</span></div>
      </div>
      <div className="tutor-orbit" aria-hidden="true"><div className="tutor-orbit-ring"/><img className="tutor-robot tutor-robot--hero" src={tutorRobot} alt=""/><span className="tutor-orbit-label tutor-orbit-label--top">PREGUNTA</span><span className="tutor-orbit-label tutor-orbit-label--bottom">EXPLORA</span></div>
    </header>
    <div className="tutor-layout">
      <section className="panel tutor-workspace" aria-label="Conversación con IA Tutor">
        <div className="tutor-workspace-head"><div><span className="panel-eyebrow">TU ESPACIO DE APRENDIZAJE</span><h2>Conversa con IA Tutor</h2></div>
          {student && <span className={`tutor-status tutor-status--${tutorStatus}`}><i/>{tutorStatus === 'configured' ? 'Credenciales cargadas' : tutorStatus === 'checking' ? 'Comprobando configuración' : tutorStatus === 'disabled' ? 'IA no configurada' : 'Estado no disponible'}</span>}
        </div>
        {!student ? <div className="tutor-empty"><span className="tutor-empty-symbol">◈</span><h3>Orientación para estudiantes</h3><p>Los docentes pueden revisar y aprobar sugerencias académicas desde Recomendaciones.</p><button className="outline-button" onClick={() => onNavigate('recommendations')}>Revisar sugerencias →</button></div>
          : <>
          <div className="tutor-conversation" aria-live="polite">
            {turns.length === 0 && <div className="tutor-empty"><img className="tutor-robot tutor-robot--empty" src={tutorRobot} alt="Mascota robot de EduMaster"/><h3>¿De qué te gustaría hablar hoy?</h3><p>Pregúntame sobre cualquier tema o consulta cómo avanzas en tus cursos.</p>
              <div className="tutor-examples">{tutorExamples.map(example => <button type="button" key={example.label} onClick={() => setQuestion(example.question)}><span>{example.mark}</span><strong>{example.label}</strong><small>{example.question}</small></button>)}</div>
            </div>}
            {turns.map((turn, index) => <div className="tutor-turn" key={index}>
              <div className="tutor-user-message"><span>Tú</span><p>{turn.question}</p></div>
              <article className="tutor-ai-message"><div className="tutor-message-heading"><span className="tutor-message-avatar"><img src={tutorRobot} alt=""/></span><strong>IA Tutor</strong><span className="tutor-source">{turn.response.source === 'cloudflare-workers-ai' ? '✦ Cloudflare Workers AI' : '◫ Guía de EduMaster'}</span></div>
                <div className="tutor-markdown"><Markdown skipHtml allowedElements={['p','strong','em','ul','ol','li','h2','h3','h4','blockquote','code','pre','br']}>{turn.response.answer}</Markdown></div><small>{turn.response.explanation}</small>
                {turn.response.course_id && <button className="text-link" onClick={() => onNavigate('courses')}>Ir al curso →</button>}
              </article>
            </div>)}
            {busy && <div className="tutor-thinking" role="status"><span className="tutor-thinking-dots" aria-hidden="true">✦</span>Preparando tu respuesta…</div>}
          </div>
          <form className="tutor-composer" onSubmit={ask}><label htmlFor="tutor-question">Escribe tu pregunta</label><div className="tutor-composer-row"><textarea id="tutor-question" value={question} minLength={2} maxLength={500} rows={2} onChange={e => setQuestion(e.target.value)} onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); e.currentTarget.form?.requestSubmit(); } }} placeholder="Pregúntame lo que quieras…" required/><button className="primary-button" type="submit" disabled={busy || question.trim().length < 2}>Enviar <span aria-hidden="true">↗</span></button></div><small>Enter para enviar · Shift + Enter para una nueva línea · Máximo 500 caracteres</small></form>
          </>}
        {error && <div role="alert" className="academic-message academic-error tutor-error">{error}</div>}
      </section>
      <aside className="tutor-aside" aria-label="Información del tutor">
        <section className="panel tutor-aside-card"><span className="panel-eyebrow">DOS FORMAS DE AYUDARTE</span><h3>Una respuesta con origen claro.</h3><div className="tutor-method"><span className="tutor-method-icon tutor-method-icon--ai">✦</span><div><strong>Conversación abierta</strong><p>Cloudflare responde a preguntas generales, creativas y de aprendizaje.</p></div></div><div className="tutor-method"><span className="tutor-method-icon tutor-method-icon--data">◫</span><div><strong>Tu avance académico</strong><p>EduMaster consulta tus cursos, lecciones y evaluaciones guardadas.</p></div></div></section>
        <section className="panel tutor-aside-card tutor-privacy"><span className="panel-eyebrow">PRIVACIDAD Y ALCANCE</span><h3>Tu información académica permanece aquí.</h3><p>En las preguntas generales se envía el texto y hasta tres intercambios previos con la IA a Cloudflare. No se envían tus notas, perfil ni progreso; evita escribir datos personales en tu pregunta.</p><p>Las respuestas generadas pueden equivocarse. Las recomendaciones de cursos requieren revisión docente.</p><button className="text-link" onClick={() => onNavigate('recommendations')}>Ver recomendaciones →</button></section>
      </aside>
    </div>
  </div>;
  return <div className="guidance-page">
    <section className="guidance-hero" aria-labelledby="guidance-title">
      <div className="guidance-hero-copy">
        <span className="panel-eyebrow">ORIENTACIÓN ACADÉMICA · {student ? 'ESTUDIANTE' : 'REVISIÓN DOCENTE'}</span>
        <h2 id="guidance-title">{student ? 'Tu siguiente paso, con contexto.' : 'Sugerencias para revisar.'}</h2>
        <p>{student ? 'Revisa oportunidades basadas en tus cursos y tu avance registrado. Un docente valida las sugerencias antes de que puedas aceptarlas.' : 'Evalúa las sugerencias generadas a partir de matrículas, lecciones y evaluaciones registradas antes de que lleguen al estudiante.'}</p>
        <div className="guidance-hero-actions">
          {student && <button className="primary-button" disabled={busy || loading} onClick={() => void run(() => request('/recommendations/refresh', 'POST'))}>{busy ? 'Actualizando…' : 'Actualizar sugerencias'}</button>}
          <span>Basado en datos académicos · Revisión humana</span>
        </div>
      </div>
      <div className="guidance-hero-visual" aria-hidden="true"><span>01</span><i/><span>02</span><i/><span>03</span><small>DATOS · SUGERENCIA · REVISIÓN</small></div>
    </section>
    {error && <div role="alert" className="academic-message academic-error">{error}</div>}
    <section className="guidance-overview" aria-label="Resumen de recomendaciones">
      <div><span>Vigentes</span><strong>{activeItems.length}</strong><small>Opciones actuales</small></div>
      <div><span>{student ? 'En revisión' : 'Por revisar'}</span><strong>{waitingCount}</strong><small>Esperan validación</small></div>
      <div><span>Aprobadas</span><strong>{approvedCount}</strong><small>Validadas por docente</small></div>
      {!student && summary && <div><span>Marcadas útiles</span><strong>{summary.useful}</strong><small>Opiniones recibidas</small></div>}
    </section>
    <section className="guidance-collection" aria-labelledby="guidance-list-title">
      <div className="guidance-collection-head"><div><span className="panel-eyebrow">PLAN DE APRENDIZAJE</span><h3 id="guidance-list-title">{recommendationView === 'active' ? 'Sugerencias vigentes' : 'Historial de sugerencias'}</h3><p>{recommendationView === 'active' ? 'Cada tarjeta explica el motivo y el próximo paso disponible.' : 'Sugerencias completadas, descartadas o vencidas.'}</p></div>
        <div className="guidance-tabs" role="group" aria-label="Filtrar sugerencias"><button type="button" aria-pressed={recommendationView === 'active'} onClick={() => setRecommendationView('active')}>Vigentes <span>{activeItems.length}</span></button><button type="button" aria-pressed={recommendationView === 'history'} onClick={() => setRecommendationView('history')}>Historial <span>{historyItems.length}</span></button></div>
      </div>
      {loading ? <div className="guidance-empty" role="status">Cargando sugerencias…</div> : visibleItems.length ? <div className="guidance-list">
        {visibleItems.map((item, index) => {
          const active = recommendationView === 'active';
          const expired = item.status === 'expired' || (['new', 'accepted'].includes(item.status) && new Date(item.expires_at).getTime() <= Date.now());
          const status = expired ? 'Vencida' : ['completed', 'discarded'].includes(item.status) ? statusText[item.status] : reviewText[item.review_status] || item.review_status;
          return <article className={`guidance-card${active ? '' : ' guidance-card--history'}`} key={item.id}>
            <div className="guidance-card-rail"><span>{String(index + 1).padStart(2, '0')}</span><i/></div>
            <div className="guidance-card-content">
              <div className="guidance-card-top"><span className="guidance-course">{item.course_title}</span><span className={`guidance-state guidance-state--${expired ? 'expired' : item.review_status}`}>{status}</span></div>
              <h4>{item.rationale}</h4>
              <div className="guidance-facts"><div><span>POR QUÉ APARECE</span><p>{item.evidence}</p></div><div><span>QUÉ PODRÍAS CONSEGUIR</span><p>{item.expected_impact}</p></div></div>
              {item.review_note && <p className="guidance-note"><strong>Nota docente:</strong> {item.review_note}</p>}
              <div className="guidance-card-bottom"><div className="guidance-meta"><span>{statusText[item.status] || item.status}</span><span>{expired ? 'Venció' : 'Vence'} el {new Date(item.expires_at).toLocaleDateString('es-PE')}</span>{!student && <span>Estudiante {item.student_id?.slice(0, 8)}…</span>}</div>
                {active && student && <button type="button" className="text-link" onClick={() => onNavigate('courses')}>Ver cursos →</button>}
              </div>
              {(active || student && item.status === 'completed' && item.review_status === 'approved') && <div className="guidance-actions">
                {!student && item.review_status === 'pending' && item.status === 'new' && <>
                  <label className="guidance-review-note">Nota de revisión (opcional)<textarea value={reviewNotes[item.id] || ''} maxLength={500} onChange={e => setReviewNotes(old => ({ ...old, [item.id]: e.target.value }))}/></label>
                  <button className="primary-button" disabled={busy} onClick={() => void run(() => request(`/reviews/${item.id}`, 'POST', { decision: 'approve', note: reviewNotes[item.id] || '' }))}>Aprobar</button>
                  <button className="outline-button" disabled={busy} onClick={() => void run(() => request(`/reviews/${item.id}`, 'POST', { decision: 'reject', note: reviewNotes[item.id] || '' }))}>Descartar</button>
                </>}
                {student && item.review_status === 'approved' && item.status === 'new' && <>
                  <button className="primary-button" disabled={busy} onClick={() => void run(() => request(`/recommendations/${item.id}/action`, 'POST', { action: 'accept' }))}>Aceptar sugerencia</button>
                  <button className="outline-button" disabled={busy} onClick={() => void run(() => request(`/recommendations/${item.id}/action`, 'POST', { action: 'discard' }))}>Descartar</button>
                </>}
                {student && item.status === 'accepted' && <button className="outline-button" disabled={busy} onClick={() => void run(() => request(`/recommendations/${item.id}/action`, 'POST', { action: 'complete' }))}>Marcar realizada</button>}
                {student && ['accepted', 'completed'].includes(item.status) && item.review_status === 'approved' && <><span className="guidance-feedback-label">¿Te sirvió?</span><button className="text-link" disabled={busy} aria-pressed={item.feedback_useful === true} onClick={() => void run(() => request(`/recommendations/${item.id}/feedback`, 'POST', { useful: true }))}>Sí</button><button className="text-link" disabled={busy} aria-pressed={item.feedback_useful === false} onClick={() => void run(() => request(`/recommendations/${item.id}/feedback`, 'POST', { useful: false }))}>No</button></>}
              </div>}
            </div>
          </article>;
        })}
      </div> : <div className="guidance-empty"><span aria-hidden="true">✦</span><strong>{recommendationView === 'history' ? 'Todavía no hay historial' : 'No hay sugerencias vigentes'}</strong><p>{recommendationView === 'history' ? 'Aquí aparecerán las sugerencias completadas, descartadas y vencidas.' : student ? 'Actualiza tus sugerencias para consultar tus próximos pasos.' : 'Las nuevas sugerencias pendientes de revisión aparecerán aquí.'}</p></div>}
    </section>
    <p className="guidance-disclaimer">Las sugerencias se basan en reglas y actividad académica registrada. El modelo neuronal externo no interviene en estas decisiones.</p>
  </div>;
}
