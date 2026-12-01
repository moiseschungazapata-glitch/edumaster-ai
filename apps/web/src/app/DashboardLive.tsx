import { useCallback, useEffect, useState } from 'react';
import { apiBaseUrl, supabase, type Profile } from './auth';

export type DashboardData = {
  source: string; generated_at: string; period_days: number; cursor: number;
  metrics: { published_courses: number; enrollments: number; students: number; completed_lessons: number; passed_assessments: number; completion_percent: number; completed_enrollments: number; certificates: number; active_students: number; learning_hours: number };
  comparisons: Record<string, { previous: number; change_percent: number | null }>;
  series: { start: string; enrollments: number; lessons: number; passed_assessments: number }[];
  course_progress: { id: string; title: string; enrollments: number; completed: number; completion_percent: number }[];
  recent_events: { id: number; title: string; kind: string; course_id: string | null; occurred_at: string }[];
};
type Course = { id: string; title: string };
type Cohort = { id: string; name: string };
const apiUrl = apiBaseUrl;
const dateText = (value: string) => new Intl.DateTimeFormat('es-PE', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', timeZone: 'America/Lima' }).format(new Date(value));

export function useDashboard(profile: Profile | null, enabled = true) {
  const [days, setDays] = useState(30);
  const [courseId, setCourseId] = useState('');
  const [cohortId, setCohortId] = useState('');
  const [data, setData] = useState<DashboardData | null>(null);
  const [courses, setCourses] = useState<Course[]>([]);
  const [cohorts, setCohorts] = useState<Cohort[]>([]);
  const [revision, setRevision] = useState(0);
  const [error, setError] = useState('');
  const [connected, setConnected] = useState(false);
  const reload = useCallback(async (signal?: AbortSignal) => {
    if (!profile) return null;
    const session = (await supabase?.auth.getSession())?.data.session;
    if (!session) throw new Error('La sesión venció. Vuelve a iniciar sesión.');
    const headers = { Authorization: `Bearer ${session.access_token}` };
    const requestSignal = signal ? AbortSignal.any([signal, AbortSignal.timeout(15000)]) : AbortSignal.timeout(15000);
    const response = await fetch(`${apiUrl}/api/v1/dashboard?days=${days}${courseId ? `&course_id=${encodeURIComponent(courseId)}` : ''}${cohortId ? `&cohort_id=${encodeURIComponent(cohortId)}` : ''}`, { headers, signal: requestSignal });
    if (!response.ok) throw new Error(`No se pudieron cargar los indicadores (${response.status}).`);
    const next = await response.json() as DashboardData;
    if (!signal?.aborted) { setData(next); setError(''); }
    return next;
  }, [profile, days, courseId, cohortId]);

  useEffect(() => {
    if (!profile) { setData(null); setCourses([]); setCohorts([]); setCourseId(''); setCohortId(''); setDays(30); setRevision(0); setError(''); return; }
    if (!enabled) return;
    const controller = new AbortController();
    void (async () => {
      try {
        const session = (await supabase?.auth.getSession())?.data.session;
        if (!session) return;
        const headers = { Authorization: `Bearer ${session.access_token}` };
        const [courseResponse, cohortResponse] = await Promise.all([
          fetch(`${apiUrl}/api/v1/courses`, { headers, signal: controller.signal }),
          fetch(`${apiUrl}/api/v1/dashboard/cohorts`, { headers, signal: controller.signal }),
        ]);
        if (courseResponse.ok) setCourses(await courseResponse.json() as Course[]);
        if (cohortResponse.ok) setCohorts(await cohortResponse.json() as Cohort[]);
      } catch { /* The dashboard error reports unavailable backend data. */ }
    })();
    return () => controller.abort();
  }, [profile, enabled]);

  useEffect(() => {
    if (!profile || !enabled) return;
    const controller = new AbortController();
    let cursor = 0;
    const load = async () => {
      try { const next = await reload(controller.signal); if (next) cursor = Math.max(cursor, next.cursor); }
      catch (e) { if (!controller.signal.aborted) setError((e as Error).name === 'TimeoutError' ? 'La base de datos tardó demasiado en responder. Intenta actualizar.' : (e as Error).message); }
    };
    const interval = window.setInterval(() => void load(), 60000);
    const stream = async () => {
      let retry = 1000;
      while (!controller.signal.aborted) {
        try {
          const session = (await supabase?.auth.getSession())?.data.session;
          if (!session) throw new Error('Sesión vencida');
          const response = await fetch(`${apiUrl}/api/v1/dashboard/stream?after=${cursor}`, { headers: { Authorization: `Bearer ${session.access_token}`, Accept: 'text/event-stream' }, signal: controller.signal });
          if (!response.ok || !response.body) throw new Error('Canal de eventos no disponible');
          setConnected(true);
          retry = 1000;
          const reader = response.body.getReader();
          const decoder = new TextDecoder();
          let buffer = '';
          while (!controller.signal.aborted) {
            const { done, value } = await reader.read();
            if (done) break;
            buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, '\n');
            let boundary = buffer.indexOf('\n\n');
            while (boundary >= 0) {
              const frame = buffer.slice(0, boundary); buffer = buffer.slice(boundary + 2);
              const id = frame.match(/^id:\s*(\d+)/m);
              const raw = frame.split('\n').find(line => line.startsWith('data: '))?.slice(6);
              let payload: { event_id?: number; schema_version?: number } | null = null;
              try { payload = raw ? JSON.parse(raw) as { event_id?: number; schema_version?: number } : null; } catch { /* Ignore malformed frames. */ }
              if (id && payload?.schema_version === 1 && payload.event_id === Number(id[1]) && Number(id[1]) > cursor) {
                cursor = Number(id[1]); setRevision(value => value + 1); void load();
              }
              boundary = buffer.indexOf('\n\n');
            }
          }
        } catch { /* Reconnect with the last event cursor; periodic refresh remains active. */ }
        setConnected(false);
        if (!controller.signal.aborted) await new Promise<void>(resolve => { const timer = window.setTimeout(resolve, retry); controller.signal.addEventListener('abort', () => { clearTimeout(timer); resolve(); }, { once: true }); });
        retry = Math.min(retry * 2, 30000);
      }
    };
    void (async () => { await load(); if (!controller.signal.aborted) await stream(); })();
    return () => { controller.abort(); clearInterval(interval); setConnected(false); };
  }, [profile, enabled, reload]);
  return { data, courses, cohorts, days, setDays, courseId, setCourseId, cohortId, setCohortId, revision, error, connected, reload };
}

export type DashboardState = ReturnType<typeof useDashboard>;

function AcademicTrendChart({ series }: { series: DashboardData['series'] }) {
  const lines = [
    { key: 'enrollments', label: 'Matrículas', color: 'blue' },
    { key: 'lessons', label: 'Lecciones', color: 'teal' },
    { key: 'passed_assessments', label: 'Evaluaciones aprobadas', color: 'violet' },
  ] as const;
  const maximum = Math.max(1, ...series.flatMap(point => lines.map(line => point[line.key])));
  const left = 42;
  const right = 738;
  const top = 22;
  const bottom = 185;
  const x = (index: number) => series.length === 1 ? (left + right) / 2 : left + (right - left) * index / Math.max(1, series.length - 1);
  const y = (value: number) => bottom - (bottom - top) * value / maximum;
  const date = (value: string) => new Intl.DateTimeFormat('es-PE', { day: 'numeric', month: 'short', timeZone: 'America/Lima' }).format(new Date(value));
  const path = (key: typeof lines[number]['key']) => series.map((point, index) => `${index ? 'L' : 'M'} ${x(index)} ${y(point[key])}`).join(' ');
  const hasActivity = series.some(point => lines.some(line => point[line.key] > 0));
  const ticks = maximum === 1 ? [0, 1] : [0, Math.ceil(maximum / 2), maximum];

  return <>
    <div className="live-legend" aria-label="Series del gráfico">{lines.map(line => <span className={`live-legend-${line.color}`} key={line.key}><i aria-hidden="true" />{line.label}<strong>{series.reduce((total, point) => total + point[line.key], 0)}</strong></span>)}</div>
    <div className="live-line-scroll">
      <svg className="live-line-chart" viewBox="0 0 760 235" role="img" aria-label={`Tendencia académica: ${series.length} tramos. ${lines.map(line => `${line.label}: ${series.reduce((total, point) => total + point[line.key], 0)}`).join('; ')}`}>
        <defs><linearGradient id="live-trend-fill" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#47afff" stopOpacity=".18" /><stop offset="100%" stopColor="#47afff" stopOpacity="0" /></linearGradient></defs>
        {ticks.map(tick => <g key={tick} className={`live-line-grid${tick === 0 ? ' live-line-baseline' : ''}`}><line x1={left} x2={right} y1={y(tick)} y2={y(tick)} /><text x={left - 11} y={y(tick) + 4} textAnchor="end">{tick}</text></g>)}
        {hasActivity && series.length > 1 && <path className="live-line-area" d={`${path('enrollments')} L ${x(series.length - 1)} ${bottom} L ${x(0)} ${bottom} Z`} />}
        {hasActivity && lines.map((line, lineIndex) => <path key={line.key} className={`live-line live-line-${line.color}`} d={path(line.key)} pathLength={1} style={{ animationDelay: `${lineIndex * 150}ms` }} />)}
        {series.map((point, index) => <g className="live-line-point" key={point.start} tabIndex={0} aria-label={`${date(point.start)}: ${point.enrollments} matrículas, ${point.lessons} lecciones, ${point.passed_assessments} evaluaciones aprobadas`}>
          <title>{`${date(point.start)} · ${point.enrollments} matrículas · ${point.lessons} lecciones · ${point.passed_assessments} evaluaciones aprobadas`}</title>
          <line className="live-line-guide" x1={x(index)} x2={x(index)} y1={top} y2={bottom} />
          {hasActivity && lines.map((line, lineIndex) => <circle key={line.key} className={`live-line-dot live-line-dot-${line.color}`} cx={x(index) + (lineIndex - 1) * 5} cy={y(point[line.key])} r="4" style={{ animationDelay: `${450 + index * 65 + lineIndex * 100}ms` }} />)}
          <rect className="live-line-hit" x={x(index) - 18} y={top} width="36" height={bottom - top + 12} />
          <text className="live-line-date" x={x(index)} y="218" textAnchor="middle">{date(point.start)}</text>
        </g>)}
        {!hasActivity && <text className="live-line-empty" x="390" y="104" textAnchor="middle">Sin actividad en este periodo</text>}
      </svg>
    </div>
  </>;
}

export function LiveDashboard({ state, onNavigate }: { state: DashboardState; onNavigate: (section: string) => void }) {
  const { data, courses, cohorts, days, setDays, courseId, setCourseId, cohortId, setCohortId, error, connected, reload } = state;
  const metrics = data?.metrics;
  const cards = [
    { key: 'published_courses', label: 'Cursos publicados', value: metrics?.published_courses },
    { key: 'enrollments', label: 'Matrículas del periodo', value: metrics?.enrollments },
    { key: 'students', label: 'Estudiantes matriculados', value: metrics?.students },
    { key: 'active_students', label: 'Estudiantes activos', value: metrics?.active_students },
    { key: 'learning_hours', label: 'Horas de estudio registradas', value: metrics?.learning_hours },
    { key: 'completed_lessons', label: 'Lecciones completadas', value: metrics?.completed_lessons },
    { key: 'passed_assessments', label: 'Evaluaciones aprobadas', value: metrics?.passed_assessments },
    { key: 'certificates', label: 'Certificados emitidos', value: metrics?.certificates },
    { key: 'completed_enrollments', label: 'Matrículas finalizadas', value: metrics?.completed_enrollments },
  ];
  return <div className="live-dashboard">
    <div className="live-toolbar panel"><div><span className="panel-eyebrow">DATOS ACADÉMICOS</span><h2>Actividad y progreso</h2><small>{connected ? 'Actualización en vivo' : 'Actualización cada minuto'}</small></div>
      <div className="live-filters">
        <label>Periodo<select value={days} onChange={e => setDays(Number(e.target.value))}><option value={7}>7 días</option><option value={30}>30 días</option><option value={90}>90 días</option></select></label>
        <label>Curso<select value={courseId} onChange={e => setCourseId(e.target.value)}><option value="">Todos los cursos</option>{courses.map(course => <option key={course.id} value={course.id}>{course.title}</option>)}</select></label>
        <label>Cohorte<select value={cohortId} onChange={e => setCohortId(e.target.value)}><option value="">Todas las cohortes</option>{cohorts.map(cohort => <option key={cohort.id} value={cohort.id}>{cohort.name}</option>)}</select></label>
        <button className="outline-button" onClick={() => void reload()}>Actualizar</button>
      </div>
    </div>
    {error && <div className="academic-message academic-error" role="alert">{error}</div>}
    {!data && !error && <div role="status" className="panel academic-panel">Cargando indicadores.</div>}
    {data && <>
      <div className="live-kpis">{cards.map(card => {
        const comparison = data.comparisons[card.key];
        return <article className="panel live-kpi" key={card.key}><span>{card.label}</span><strong>{card.value ?? 0}</strong>
          {comparison && <small className="kpi-change">Periodo anterior: {comparison.previous}. {comparison.change_percent === null ? 'Sin base para variación' : `${comparison.change_percent >= 0 ? '+' : ''}${comparison.change_percent}% de variación`}</small>}
          <small>PostgreSQL - {dateText(data.generated_at)}</small></article>;
      })}</div>
      <div className="live-main"><section className="panel academic-panel"><span className="panel-eyebrow">EVENTOS POR PERIODO</span><h2>Tendencia académica</h2><AcademicTrendChart key={`${days}-${courseId}-${cohortId}`} series={data.series} /></section>
      <section className="panel academic-panel"><span className="panel-eyebrow">FINALIZACIÓN</span><h2>{metrics?.completion_percent}% de matrículas finalizadas</h2><div className="progress-track"><span style={{ width: `${metrics?.completion_percent ?? 0}%` }}/></div><p>Una matrícula se completa al terminar todas las lecciones y aprobar todas las actividades. Se calcula sobre las matrículas creadas en el periodo.</p><button className="text-link" onClick={() => onNavigate('courses')}>Ver cursos</button></section></div>
      <section className="panel academic-panel"><span className="panel-eyebrow">CURSOS DEL PERIODO</span><h2>Finalización por curso</h2>
        {data.course_progress.length ? <div className="course-progress-list">{data.course_progress.map(course => <div key={course.id}>
          <div><strong>{course.title}</strong><span>{course.completed}/{course.enrollments} - {course.completion_percent}%</span></div>
          <div className="progress-track"><span style={{ width: `${course.completion_percent}%` }}/></div>
        </div>)}</div> : <p>No hay cursos para estos filtros.</p>}
      </section>
      <section className="panel academic-panel"><div className="live-section-head"><div><span className="panel-eyebrow">ÚLTIMOS EVENTOS</span><h2>Actividad reciente</h2></div><button className="text-link" onClick={() => onNavigate('activity')}>Ver actividad</button></div>{data.recent_events.length ? <ul className="live-events">{data.recent_events.slice(0, 6).map(event => <li key={event.id}><span>{event.title}</span><time>{dateText(event.occurred_at)}</time></li>)}</ul> : <p>No hay actividad registrada en este periodo.</p>}</section>
      <p className="live-source">Fuente: {data.source}. Actualizado: {dateText(data.generated_at)}. Cursos publicados: total actual; certificados: emitidos y vigentes durante el periodo; estudiantes activos: personas con acciones académicas. Las horas corresponden a sesiones que el estudiante inicia y detiene; no verifican atencion. El historial anterior a la migración de eventos no se reconstruye.</p>
    </>}
  </div>;
}

export function LiveActivity({ state }: { state: DashboardState }) {
  const { days, setDays, courseId, setCourseId, cohortId, setCohortId, courses, cohorts, revision } = state;
  const [kind, setKind] = useState('');
  const [items, setItems] = useState<DashboardData['recent_events']>([]);
  const [nextBefore, setNextBefore] = useState<number | null>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  const load = useCallback(async (before?: number, signal?: AbortSignal) => {
    const token = (await supabase?.auth.getSession())?.data.session?.access_token;
    if (!token) throw new Error('Inicia sesion de nuevo.');
    const query = new URLSearchParams({ days: String(days), limit: '30' });
    if (courseId) query.set('course_id', courseId);
    if (cohortId) query.set('cohort_id', cohortId);
    if (kind) query.set('kind', kind);
    if (before) query.set('before', String(before));
    const response = await fetch(`${apiUrl}/api/v1/dashboard/events?${query}`, { headers: { Authorization: `Bearer ${token}` }, signal: signal ? AbortSignal.any([signal, AbortSignal.timeout(15000)]) : AbortSignal.timeout(15000) });
    if (!response.ok) throw new Error(`No se pudo cargar la actividad (${response.status}).`);
    const result = await response.json() as { items: DashboardData['recent_events']; next_before: number | null };
    if (!signal?.aborted) { setItems(current => before ? [...current, ...result.items] : result.items); setNextBefore(result.next_before); setError(''); }
  }, [days, courseId, cohortId, kind]);
  useEffect(() => {
    const controller = new AbortController(); setLoading(true);
    void load(undefined, controller.signal).catch(e => { if (!controller.signal.aborted) setError((e as Error).message); }).finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [load, revision]);
  const kinds = ['course_created', 'course_published', 'enrolled', 'lesson_completed', 'study_session_completed', 'course_completed', 'assessment_submitted', 'assessment_passed', 'assessment_failed', 'certificate_issued', 'certificate_revoked', 'certificate_reissued', 'path_exception_granted'];
  return <section className="panel academic-panel"><h2>Actividad académica</h2>
    <div className="live-filters"><label>Periodo<select value={days} onChange={e => setDays(Number(e.target.value))}><option value={7}>7 días</option><option value={30}>30 días</option><option value={90}>90 días</option></select></label>
      <label>Curso<select value={courseId} onChange={e => setCourseId(e.target.value)}><option value="">Todos los cursos</option>{courses.map(course => <option key={course.id} value={course.id}>{course.title}</option>)}</select></label>
      <label>Cohorte<select value={cohortId} onChange={e => setCohortId(e.target.value)}><option value="">Todas las cohortes</option>{cohorts.map(cohort => <option key={cohort.id} value={cohort.id}>{cohort.name}</option>)}</select></label>
      <label>Tipo<select value={kind} onChange={e => setKind(e.target.value)}><option value="">Todos los eventos</option>{kinds.map(value => <option key={value} value={value}>{value.replaceAll('_', ' ')}</option>)}</select></label>
    </div>
    {loading && <p role="status">Cargando actividad.</p>}{error && <p role="alert">{error}</p>}
    {items.length ? <ul className="live-events">{items.map(item => <li key={item.id}><span>{item.title}</span><time>{dateText(item.occurred_at)}</time></li>)}</ul> : !loading && <p>Sin eventos en este periodo.</p>}
    {nextBefore && <button className="outline-button" disabled={loading} onClick={() => { setLoading(true); void load(nextBefore).catch(e => setError((e as Error).message)).finally(() => setLoading(false)); }}>Mostrar más</button>}
  </section>;
}
