import { useCallback, useEffect, useState } from 'react';
import { apiBaseUrl, supabase } from './auth';

type Row = { date: string; course_id: string; enrollments: number; lesson_completions: number; assessment_passes: number; assessment_failures: number; active_actors: number };
type Report = {
  source: string; schema: string; version: string; generated_at: string; as_of: string | null;
  period_days: number; quality: { accepted: number; rejected: number; duplicate_ids: number; feature_rows: number };
  totals: { enrollments: number; lesson_completions: number; assessment_passes: number; assessment_failures: number };
  indicators: { enrolled_students: number; active_students: number; study_hours: number; attempts: number; submitted: number; completed_enrollments: number; completion_percent: number; issued_certificates: number };
  courses: { id: string; title: string }[]; cohorts: { id: string; name: string }[]; rows: Row[];
};

async function authorizedFetch(path: string, signal?: AbortSignal): Promise<Response> {
  const session = (await supabase?.auth.getSession())?.data.session;
  if (!session) throw new Error('La sesión venció. Inicia sesión de nuevo.');
  const response = await fetch(`${apiBaseUrl}/api/v1/analytics${path}`, {
    headers: { Authorization: `Bearer ${session.access_token}` },
    signal: signal ? AbortSignal.any([signal, AbortSignal.timeout(15000)]) : AbortSignal.timeout(15000),
  });
  if (!response.ok) {
    const body = await response.json().catch(() => null) as { detail?: string } | null;
    throw new Error(body?.detail || `No se pudo consultar la analítica (${response.status}).`);
  }
  return response;
}

export default function AnalyticsPage() {
  const [days, setDays] = useState(30);
  const [courseId, setCourseId] = useState('');
  const [cohortId, setCohortId] = useState('');
  const [data, setData] = useState<Report | null>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  const [exporting, setExporting] = useState<'xlsx' | 'pdf' | null>(null);
  const path = `?days=${days}${courseId ? `&course_id=${encodeURIComponent(courseId)}` : ''}${cohortId ? `&cohort_id=${encodeURIComponent(cohortId)}` : ''}`;
  const reload = useCallback(async (signal?: AbortSignal) => {
    const response = await authorizedFetch(`/report${path}`, signal);
    const next = await response.json() as Report;
    if (!signal?.aborted) { setData(next); setError(''); }
  }, [path]);
  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    void reload(controller.signal).catch(e => {
      if (!controller.signal.aborted) setError((e as Error).name === 'TimeoutError'
        ? 'La base de datos tardó demasiado en responder.' : (e as Error).message);
    }).finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [reload]);

  const exportData = async (format: 'xlsx' | 'pdf') => {
    setExporting(format); setError('');
    try {
      const response = await authorizedFetch(`/export.${format}${path}`);
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url; link.download = `edumaster-analytics.${format}`; link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (e) { setError((e as Error).message); }
    finally { setExporting(null); }
  };
  const titles = new Map(data?.courses.map(c => [c.id, c.title]) ?? []);
  const byDay = new Map<string, number>();
  for (const row of data?.rows ?? []) byDay.set(row.date, (byDay.get(row.date) ?? 0) + row.enrollments + row.lesson_completions + row.assessment_passes + row.assessment_failures);
  const timeline = [...byDay].sort(([a], [b]) => a.localeCompare(b));
  const peak = Math.max(1, ...timeline.map(([, count]) => count));
  return <div className="analytics-page">
    <section className="analytics-toolbar panel">
      <div className="analytics-toolbar-head"><div><span className="panel-eyebrow">EVENTOS ACADÉMICOS · DATOS REGISTRADOS</span><h2>Explora la actividad académica</h2><p>Filtra el período para ver los movimientos registrados en tus cursos.</p></div><span className="analytics-period-label">Últimos {days} días</span></div>
      <div className="live-filters">
        <label>Período<select value={days} onChange={e => setDays(Number(e.target.value))}><option value={7}>7 días</option><option value={30}>30 días</option><option value={90}>90 días</option></select></label>
        <label>Curso<select value={courseId} onChange={e => setCourseId(e.target.value)}><option value="">Todos los cursos</option>{data?.courses.map(c => <option value={c.id} key={c.id}>{c.title}</option>)}</select></label>
        <label>Cohorte<select value={cohortId} onChange={e => setCohortId(e.target.value)}><option value="">Todas las cohortes</option>{data?.cohorts.map(c => <option value={c.id} key={c.id}>{c.name}</option>)}</select></label>
        <button className="outline-button" disabled={loading} onClick={() => { setLoading(true); void reload().catch(e => setError((e as Error).message)).finally(() => setLoading(false)); }}>Actualizar</button>
      </div>
      <div className="analytics-export"><span>EXPORTAR REPORTE</span><button className="primary-button" disabled={!data || loading || Boolean(exporting) || Boolean(error)} onClick={() => void exportData('xlsx')}>{exporting === 'xlsx' ? 'Preparando Excel…' : 'Excel (.xlsx)'}</button><button className="outline-button" disabled={!data || loading || Boolean(exporting) || Boolean(error)} onClick={() => void exportData('pdf')}>{exporting === 'pdf' ? 'Preparando PDF…' : 'PDF'}</button></div>
      {loading && <p role="status">Cargando analítica…</p>}
      {error && <p role="alert" className="academic-message academic-error">{error}</p>}
    </section>
    {data && !error && <>
      <div className="analytics-key-metrics" aria-label="Indicadores principales">{[
        ['Matrículas', data.totals.enrollments, 'En el período'],
        ['Lecciones completadas', data.totals.lesson_completions, 'En el período'],
        ['Evaluaciones aprobadas', data.totals.assessment_passes, 'En el período'],
        ['Estudiantes activos', data.indicators.active_students, 'Participaron en eventos'],
      ].map(([label, value, context], index) => <div className="analytics-key-card" key={label}><div className="analytics-key-top"><span>{label}</span><i>{String(index + 1).padStart(2, '0')}</i></div><strong>{value}</strong><small>{context}</small></div>)}</div>
      <section className="analytics-trend panel"><div className="analytics-section-heading"><div><span className="panel-eyebrow">EVOLUCIÓN · UTC</span><h2>Movimiento del período</h2></div><span>{timeline.length} {timeline.length === 1 ? 'día con actividad' : 'días con actividad'}</span></div>
        {timeline.length ? <div className="analytics-bars" role="img" aria-label={`Actividad en ${timeline.length} días: ${timeline.map(([day, count]) => `${day}, ${count} eventos`).join('; ')}`}>
          {timeline.map(([day, count]) => <div className="analytics-bar" key={day} title={`${day}: ${count} eventos`}><span>{count}</span><i style={{ height: `${Math.max(12, count / peak * 100)}%` }}/><small>{day.slice(5)}</small></div>)}
        </div> : <div className="analytics-no-events">Todavía no hay eventos para los filtros elegidos.</div>}
        <p>Eventos de matrícula, lecciones y evaluaciones. Los días sin actividad no se representan como eventos.</p>
      </section>
      <section className="analytics-activity panel"><div className="analytics-section-heading"><div><span className="panel-eyebrow">DESGLOSE · DÍA Y CURSO</span><h2>Actividad registrada</h2></div><span>{data.rows.length} {data.rows.length === 1 ? 'fila' : 'filas'}</span></div>
        {data.rows.length ? <div className="table-wrap"><table><thead><tr><th>Fecha</th><th>Curso</th><th>Matrículas</th><th>Lecciones</th><th>Aprobadas</th><th>Sin aprobar</th><th>Participantes activos</th></tr></thead><tbody>{data.rows.map(row => <tr key={row.date + row.course_id}><td>{row.date}</td><td>{titles.get(row.course_id) || row.course_id}</td><td>{row.enrollments}</td><td>{row.lesson_completions}</td><td>{row.assessment_passes}</td><td>{row.assessment_failures}</td><td>{row.active_actors}</td></tr>)}</tbody></table></div> : <p>No hay acciones académicas registradas en este período.</p>}
      </section>
      <details className="analytics-details panel"><summary>Ver otros indicadores y origen del reporte</summary><div className="analytics-detail-grid">{[
        ['Evaluaciones sin aprobar', data.totals.assessment_failures],
        ['Estudiantes matriculados', data.indicators.enrolled_students],
        ['Horas de estudio registradas', data.indicators.study_hours],
        ['Intentos enviados', data.indicators.attempts],
        ['Entregas pendientes de calificar', data.indicators.submitted],
        ['Matrículas finalizadas', data.indicators.completed_enrollments],
        ['Finalización de matrículas', `${data.indicators.completion_percent}%`],
        ['Certificados vigentes emitidos', data.indicators.issued_certificates],
      ].map(([label, value]) => <div key={label}><span>{label}</span><strong>{value}</strong></div>)}</div><p>Origen: {data.source}. Último evento: {data.as_of ? new Date(data.as_of).toLocaleString('es-PE') : 'sin eventos'} · Versión: <code>{data.version.slice(0, 12)}</code>. Los eventos corresponden al período; matrícula y finalización se calculan sobre matrículas actuales.</p></details>
    </>}
  </div>;
}
