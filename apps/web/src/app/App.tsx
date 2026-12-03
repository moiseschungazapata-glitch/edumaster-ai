import { useEffect, useMemo, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { apiBaseUrl, isConfigured, loadProfile, supabase } from './auth';
import AcademicPage from './AcademicPage';
import CertificatesPage from './CertificatesPage';
import CertificateVerification from './CertificateVerification';
import AnalyticsPage from './AnalyticsPage';
import GuidancePage from './GuidancePage';
import { createLabNetwork, inspectLab, predictLab, trainLab, type Features, type Network, type TrainingResult } from './neuralLab';
import { LiveActivity, LiveDashboard, useDashboard } from './DashboardLive';
import { NotificationActivity, NotificationCenter, useNotifications } from './Notifications';
import type { Profile } from './auth';
import type { ReactNode } from 'react';

type IconName = 'grid' | 'route' | 'book' | 'chart' | 'spark' | 'check' | 'award' | 'users' | 'layers' | 'network' | 'bell' | 'settings' | 'search' | 'chevron' | 'arrow' | 'menu' | 'pause' | 'play' | 'reset' | 'calendar' | 'filter' | 'clock' | 'more' | 'download' | 'target' | 'activity' | 'shield' | 'bolt' | 'close' | 'external' | 'message' | 'sun' | 'moon' | 'logout' | 'mail' | 'lock' | 'eye' | 'eyeOff';
const iconPaths: Record<IconName, ReactNode> = {
  grid: <><rect x="3" y="3" width="7" height="7" rx="1.6"/><rect x="14" y="3" width="7" height="7" rx="1.6"/><rect x="3" y="14" width="7" height="7" rx="1.6"/><rect x="14" y="14" width="7" height="7" rx="1.6"/></>,
  route: <><circle cx="6" cy="6" r="2"/><circle cx="18" cy="18" r="2"/><path d="M8 6h7a4 4 0 0 1 0 8H9a4 4 0 0 0 0 8h7"/></>,
  book: <><path d="M4 5.5C7 4 9 4 12 6v14c-3-2-5-2-8-.5V5.5ZM20 5.5c-3-1.5-5-1.5-8 .5v14c3-2 5-2 8-.5V5.5Z"/></>,
  chart: <><path d="M4 20h16M6 16v-5M11 16V5M16 16v-8M21 16v-4"/></>,
  spark: <><path d="m12 2 1.8 6.2L20 10l-6.2 1.8L12 18l-1.8-6.2L4 10l6.2-1.8L12 2ZM19 17l.7 2.3L22 20l-2.3.7L19 23l-.7-2.3L16 20l2.3-.7L19 17Z"/></>,
  check: <><path d="m5 12 4 4L19 6"/></>,
  award: <><circle cx="12" cy="8" r="5"/><path d="m8 12-2 9 6-3 6 3-2-9"/></>,
  users: <><circle cx="9" cy="8" r="3"/><path d="M3 20v-2a6 6 0 0 1 12 0v2H3ZM17 5a3 3 0 0 1 0 6M17 15a5 5 0 0 1 4 5"/></>,
  layers: <><path d="m12 3 9 5-9 5-9-5 9-5ZM3 12l9 5 9-5M3 16l9 5 9-5"/></>,
  network: <><circle cx="5" cy="12" r="2"/><circle cx="12" cy="4" r="2"/><circle cx="19" cy="9" r="2"/><circle cx="17" cy="19" r="2"/><path d="m6.4 10.5 4.3-5M13.8 4.7l3.4 3M18.6 11l-1.2 6M6.7 13.1l8.6 4.8"/></>,
  bell: <><path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9ZM10 21h4"/></>,
  settings: <><circle cx="12" cy="12" r="3"/><path d="m10 2-.5 2.2-2 1-2.1-.9-2 3.5 1.7 1.5v2.4l-1.7 1.5 2 3.5 2.1-.9 2 1L10 20h4l.5-2.2 2-1 2.1.9 2-3.5-1.7-1.5v-2.4l1.7-1.5-2-3.5-2.1.9-2-1L14 2h-4Z"/></>,
  search: <><circle cx="10.8" cy="10.8" r="6.8"/><path d="m16 16 4 4"/></>,
  chevron: <><path d="m7 10 5 5 5-5"/></>, arrow: <><path d="M4 12h16m-6-6 6 6-6 6"/></>,
  menu: <><path d="M4 7h16M4 12h16M4 17h16"/></>,
  pause: <><path d="M8 5v14M16 5v14"/></>, play: <><path d="m8 5 11 7-11 7V5Z"/></>, reset: <><path d="M4 12a8 8 0 1 0 2-5.3M4 4v4h4"/></>,
  calendar: <><rect x="3" y="5" width="18" height="16" rx="2"/><path d="M7 3v4M17 3v4M3 10h18"/></>,
  filter: <><path d="M3 5h18l-7 8v6l-4 2v-8L3 5Z"/></>,
  clock: <><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></>,
  more: <><circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/></>,
  download: <><path d="M12 3v13m-5-5 5 5 5-5M4 18v3h16v-3"/></>,
  target: <><circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1"/></>,
  activity: <><path d="M2 12h4l3-7 5 14 3-7h5"/></>,
  shield: <><path d="m12 2 8 3v6c0 5-3 8-8 11-5-3-8-6-8-11V5l8-3Z"/><path d="m9 12 2 2 4-4"/></>,
  bolt: <><path d="m13 2-9 11h7l-1 9 10-12h-7V2Z"/></>,
  close: <><path d="M5 5 19 19M19 5 5 19"/></>,
  external: <><path d="M13 4h7v7M20 4l-9 9M20 14v6H4V4h6"/></>,
  message: <><path d="M4 4h16v12H8l-4 4V4Z"/></>,
  sun: <><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.93 4.93l1.42 1.42m11.3 11.3 1.42 1.42M2 12h2m16 0h2M4.93 19.07l1.42-1.42m11.3-11.3 1.42-1.42"/></>,
  moon: <><path d="M20.5 14.4A8.8 8.8 0 0 1 9.6 3.5 8.8 8.8 0 1 0 20.5 14.4Z"/></>,
  logout: <><path d="M9 4H5a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h4M14 7l5 5-5 5m5-5H9"/></>,
  mail: <><rect x="3" y="5" width="18" height="14" rx="2"/><path d="m4 7 8 6 8-6"/></>,
  lock: <><rect x="5" y="10" width="14" height="11" rx="2"/><path d="M8 10V7a4 4 0 0 1 8 0v3M12 15v2"/></>,
  eye: <><path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/></>,
  eyeOff: <><path d="m3 3 18 18M10.6 5.1A12 12 0 0 1 12 5c6 0 10 7 10 7a16 16 0 0 1-3.2 3.8M6.3 6.3C3.6 8.1 2 12 2 12s4 7 10 7a9.4 9.4 0 0 0 4.1-.9M10 10a3 3 0 0 0 4 4"/></>,
};
function Icon({ name, size = 19, className = '' }: { name: IconName; size?: number; className?: string }) {
  return <svg className={className} width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{iconPaths[name]}</svg>;
}

type NavItem = { id: string; label: string; icon: IconName; group: 'principal' | 'academico' | 'inteligencia' | 'sistema' };
const navigation: NavItem[] = [
  { id: 'dashboard', label: 'Resumen general', icon: 'grid', group: 'principal' },
  { id: 'paths', label: 'Rutas de aprendizaje', icon: 'route', group: 'academico' },
  { id: 'courses', label: 'Cursos y contenidos', icon: 'book', group: 'academico' },
  { id: 'assessments', label: 'Evaluaciones', icon: 'check', group: 'academico' },
  { id: 'certificates', label: 'Certificados', icon: 'award', group: 'academico' },
  { id: 'analytics', label: 'Analítica educativa', icon: 'chart', group: 'inteligencia' },
  { id: 'skills', label: 'Dominio de habilidades', icon: 'layers', group: 'inteligencia' },
  { id: 'tutor', label: 'IA Tutor', icon: 'spark', group: 'inteligencia' },
  { id: 'neural', label: 'Red neuronal', icon: 'network', group: 'inteligencia' },
  { id: 'recommendations', label: 'Recomendaciones', icon: 'bolt', group: 'inteligencia' },
  { id: 'activity', label: 'Actividad y avisos', icon: 'bell', group: 'sistema' },
];
const PAGE: Record<string, { title: string; eyebrow: string; desc: string }> = {
  dashboard: { title: 'Visión general', eyebrow: 'PANEL DE CONTROL', desc: 'Una mirada clara al aprendizaje y al progreso de tu institución.' },
  paths: { title: 'Rutas de aprendizaje', eyebrow: 'EXPERIENCIA ACADÉMICA', desc: 'Diseña itinerarios, define objetivos y acompaña cada etapa.' },
  courses: { title: 'Cursos y contenidos', eyebrow: 'EXPERIENCIA ACADÉMICA', desc: 'Explora los cursos y organiza el conocimiento de tu institución.' },
  assessments: { title: 'Evaluaciones', eyebrow: 'EXPERIENCIA ACADÉMICA', desc: 'Actividades, intentos, criterios y resultados en un solo lugar.' },
  certificates: { title: 'Certificados', eyebrow: 'EXPERIENCIA ACADÉMICA', desc: 'Reconoce logros y verifica cada credencial.' },
  analytics: { title: 'Analítica educativa', eyebrow: 'INTELIGENCIA', desc: 'Señales y tendencias para comprender cómo se aprende.' },
  skills: { title: 'Dominio de habilidades', eyebrow: 'INTELIGENCIA', desc: 'Evidencias de aprendizaje por competencia y nivel.' },
  tutor: { title: 'IA Tutor', eyebrow: 'INTELIGENCIA', desc: 'Conversa sobre cualquier tema y consulta tu avance académico.' },
  neural: { title: 'Arquitectura neuronal', eyebrow: 'INTELIGENCIA', desc: 'Explora visualmente las capas y el flujo de un modelo.' },
  recommendations: { title: 'Recomendaciones', eyebrow: 'INTELIGENCIA', desc: 'Próximos pasos sugeridos para cada ruta de aprendizaje.' },
  activity: { title: 'Actividad y avisos', eyebrow: 'SISTEMA', desc: 'Eventos recientes y notificaciones de la plataforma.' },
};

function NeuralGraph({ network, scenario, training }: { network: Network; scenario: Features; training: boolean }) {
  const { activations, weights } = inspectLab(network, scenario);
  const xs = [52, 220, 388, 556];
  const y = (count: number, index: number) => 123 + (index - (count - 1) / 2) * (count === 12 ? 17 : count === 6 ? 31 : count === 4 ? 47 : 1);
  const names = ['Entrada', 'Oculta 1', 'Oculta 2', 'Salida'];
  const sizes = [4, 12, 6, 1];
  return <div className={`neural-live-graph ${training ? 'is-training' : ''}`}>
    <svg viewBox="0 0 610 265" role="img" aria-label="Red neuronal entrenable: cuatro entradas, doce neuronas en la primera capa oculta, seis en la segunda y una salida. Las partículas recorren las conexiones con mayor contribución para el ejemplo mostrado.">
      <defs><filter id="liveNodeGlow"><feGaussianBlur stdDeviation="5" result="blur"/><feMerge><feMergeNode in="blur"/><feMergeNode in="SourceGraphic"/></feMerge></filter></defs>
      {weights.flatMap((matrix, layer) => matrix.flatMap((row, target) => row.map((weight, source) => {
        const strength = Math.min(1, Math.abs(weight) / 2);
        const activity = Math.abs(activations[layer][source] - (layer === 0 ? .5 : 0));
        return <line key={`${layer}-${target}-${source}`} className="neural-live-link" x1={xs[layer] + 7} y1={y(sizes[layer], source)} x2={xs[layer + 1] - 7} y2={y(sizes[layer + 1], target)} stroke={weight < 0 ? '#a98bf6' : '#43d9e9'} strokeOpacity={.14 + .46 * strength * Math.min(1, activity + .35)} strokeWidth={.8 + strength * 1.1}/>;
      }))) }
      {weights.flatMap((matrix, layer) => matrix.map((row, target) => {
        const source = row.reduce((best, weight, index) => Math.abs(weight * activations[layer][index]) > Math.abs(row[best] * activations[layer][best]) ? index : best, 0);
        const path = `M${xs[layer] + 7} ${y(sizes[layer], source)} L${xs[layer + 1] - 7} ${y(sizes[layer + 1], target)}`;
        const color = row[source] < 0 ? '#b798fc' : '#64f1eb';
        return <g key={`signal-${layer}-${target}`}><path d={path} stroke={color} className="neural-active-path"/><circle r="3.5" fill={color} className="neural-signal-dot"><animateMotion dur={`${1.7 + layer * .25}s`} begin={`-${(target * .29 + layer * .43).toFixed(2)}s`} repeatCount="indefinite" path={path}/></circle></g>;
      }))}
      {activations.flatMap((values, layer) => values.map((activation, index) => {
        const power = layer === 0 ? activation : layer === 3 ? activation : Math.abs(activation);
        return <g key={`${layer}-${index}`}><circle className="neural-live-halo" cx={xs[layer]} cy={y(values.length, index)} r={layer === 3 ? 14 : 10} fill={layer === 3 ? '#41d8c9' : layer === 0 ? '#40bdea' : '#488cce'} opacity={.3 + .7 * power} filter="url(#liveNodeGlow)"/><circle cx={xs[layer]} cy={y(values.length, index)} r={layer === 3 ? 5 : 3.5} fill="#dafaff"/></g>;
      }))}
      {names.map((name, index) => <g key={name} className="neural-graph-label"><text x={xs[index]} y="240" textAnchor="middle">{name}</text><text x={xs[index]} y="257" textAnchor="middle" className="neural-graph-count">{sizes[index]} {index === 0 ? 'señales' : index === 3 ? 'probabilidad' : 'neuronas'}</text></g>)}
    </svg>
  </div>;
}

type NeuralStatus = {
  status: string;
  prediction_enabled: boolean;
  reason: string;
  benchmark: {
    dataset: string;
    dataset_url: string;
    model_version: string;
    examples: number;
    split: { train: number; validation: number; test: number };
    architecture: { steps: number; features: number; gru_units: number; fusion_units: number; outputs: number };
    metrics: { completion_roc_auc: number; completion_brier: number; completion_baseline_brier: number; risk_recall: number };
  };
};

function NeuralPage() {
  const [model, setModel] = useState<NeuralStatus | null>(null);
  const [error, setError] = useState('');
  const [training, setTraining] = useState(false);
  const [epoch, setEpoch] = useState(0);
  const [lab, setLab] = useState<TrainingResult | null>(null);
  const [liveNetwork, setLiveNetwork] = useState<Network>(() => createLabNetwork());
  const [labError, setLabError] = useState('');
  const scenario: Features = [.45, .6, .5, .2];
  const labAbort = useRef<AbortController | null>(null);
  useEffect(() => () => labAbort.current?.abort(), []);
  const runTraining = async () => {
    labAbort.current?.abort();
    const controller = new AbortController();
    labAbort.current = controller;
    setTraining(true); setLab(null); setEpoch(0); setLabError(''); setLiveNetwork(createLabNetwork());
    try {
      const result = await trainLab(27, (progress, network) => { if (!controller.signal.aborted) { setEpoch(progress); setLiveNetwork(network); } }, controller.signal);
      if (!controller.signal.aborted) { setLab(result); setLiveNetwork(result.network); }
    } catch (cause) { if (!controller.signal.aborted) setLabError(cause instanceof Error ? cause.message : 'No se pudo entrenar.'); }
    finally { if (!controller.signal.aborted) setTraining(false); }
  };
  useEffect(() => {
    const controller = new AbortController();
    void (async () => {
      try {
        const session = (await supabase?.auth.getSession())?.data.session;
        if (!session) throw new Error('Inicia sesión para consultar el estado del modelo.');
        const response = await fetch(`${apiBaseUrl}/api/v1/guidance/model/status`, {
          headers: { Authorization: `Bearer ${session.access_token}` }, signal: controller.signal,
        });
        if (!response.ok) throw new Error('No se pudo consultar el estado del modelo.');
        const result = await response.json() as NeuralStatus;
        if (!result.benchmark || result.status !== 'external_validation_only') throw new Error('La API aún no publica la evaluación OULAD.');
        if (!controller.signal.aborted) setModel(result);
      } catch (cause) {
        if (!controller.signal.aborted) setError(cause instanceof Error ? cause.message : 'No se pudo consultar el modelo.');
      }
    })();
    return () => controller.abort();
  }, []);
  const benchmark = model?.benchmark;
  const metrics = benchmark?.metrics;
  return <div className="neural-page neural-focused-page">
    <section className="neural-workbench panel">
      <div className="panel-head"><div><span className="panel-eyebrow">ARQUITECTURA INTERACTIVA · 4 → 12 → 6 → 1</span><h2>Red en entrenamiento</h2></div><span className="neural-source-tag">{training ? `ÉPOCA ${epoch}` : lab ? 'PESOS ENTRENADOS' : 'LISTA PARA ENTRENAR'}</span></div>
      <p className="neural-workbench-intro">Observa cómo un caso ilustrativo atraviesa 4 entradas, 2 capas ocultas y 1 salida. Las partículas recorren conexiones del modelo; la intensidad depende de los pesos aprendidos.</p>
      <NeuralGraph network={liveNetwork} scenario={scenario} training={training}/>
      <div className="neural-workbench-controls">
        <button type="button" className="primary-button" disabled={training} onClick={() => void runTraining()}>{training ? `Entrenando · época ${epoch}` : lab ? 'Volver a entrenar' : 'Entrenar red'}</button>
        <span>{lab ? `Prueba reservada ${Math.round(lab.testAccuracy * 100)} % · referencia ${Math.round(lab.baselineAccuracy * 100)} %` : '600 ejemplos generados · 420 entrenamiento · 90 validación · 90 prueba'}</span>
      </div>
      {labError && <p role="alert" className="academic-message academic-error">{labError}</p>}
      <div className="neural-workbench-bottom">
        <div className="neural-inputs"><strong>Entradas del caso ilustrativo</strong><div className="neural-input-grid">{['Progreso', 'Evaluaciones', 'Visitas', 'Inactividad'].map((label, index) => <div className="neural-fixed-input" key={label}><span>{label}</span><strong>{Math.round(scenario[index] * 100)} %</strong></div>)}</div></div>
        <div className="neural-answer"><span>SALIDA DEL EJERCICIO</span><strong>{lab ? `${(predictLab(liveNetwork, scenario) * 100).toFixed(1)} %` : '—'}</strong><small>{lab ? 'Patrón generado, no pronóstico de un alumno' : 'Entrena la red para ver la salida'}</small></div>
      </div>
      <p className="neural-origin-note">Ejercicio con datos generados; no representa alumnos ni produce pronósticos académicos reales.</p>
    </section>
    <details className="neural-more panel"><summary>Ver entrenamiento y evaluación <span>{lab ? `${lab.history.at(-1)?.epoch} épocas` : 'Metodología'}</span></summary><div className="neural-more-body"><p>Red MLP con dos capas ocultas (12 y 6 neuronas), activación tanh y salida sigmoide. La retropropagación ajusta 145 parámetros con descenso de gradiente y entropía cruzada. Los grupos de entrenamiento, validación y prueba se separan antes de ajustar los pesos.</p>{lab && <><div className="neural-more-stats"><div><small>ACIERTO EN PRUEBA</small><strong>{(lab.testAccuracy * 100).toFixed(1)} %</strong></div><div><small>REFERENCIA SIMPLE</small><strong>{(lab.baselineAccuracy * 100).toFixed(1)} %</strong></div><div><small>ERROR EN PRUEBA</small><strong>{lab.testLoss.toFixed(3)}</strong></div></div><div className="neural-compact-chart"><span>Pérdida por época · azul entrenamiento · turquesa validación</span><svg viewBox="0 0 480 100" role="img" aria-label={`La pérdida de entrenamiento pasó de ${lab.history[0].trainLoss.toFixed(3)} a ${lab.history.at(-1)?.trainLoss.toFixed(3)}`} preserveAspectRatio="none"><polyline fill="none" stroke="#398ef2" strokeWidth="3" points={lab.history.map((entry, index) => `${index * 480 / Math.max(1, lab.history.length - 1)},${Math.max(5, 100 - entry.trainLoss * 100)}`).join(' ')}/><polyline fill="none" stroke="#51dfd0" strokeWidth="3" points={lab.history.map((entry, index) => `${index * 480 / Math.max(1, lab.history.length - 1)},${Math.max(5, 100 - entry.validationLoss * 100)}`).join(' ')}/></svg></div></>}</div></details>
    <details className="neural-more panel"><summary>Consultar el modelo externo GRU <span>OULAD · investigación</span></summary><div className="neural-more-body">{error ? <p role="alert">{error}</p> : !benchmark || !metrics ? <p>Consultando la evaluación externa…</p> : <><p>Otro modelo, implementado en PyTorch: seis semanas y cuatro señales por semana → GRU de 16 unidades → fusión de 24 → cuatro objetivos. Se evaluó con {new Intl.NumberFormat('es-PE').format(benchmark.examples)} registros públicos de OULAD ({new Intl.NumberFormat('es-PE').format(benchmark.split.train)} entrenamiento, {new Intl.NumberFormat('es-PE').format(benchmark.split.validation)} validación y {new Intl.NumberFormat('es-PE').format(benchmark.split.test)} prueba).</p><p>ROC-AUC de finalización: {metrics.completion_roc_auc.toFixed(3)}. Error Brier: {metrics.completion_brier.toFixed(3)} frente a {metrics.completion_baseline_brier.toFixed(3)} de referencia; no la superó. Recall de retiro: {(metrics.risk_recall * 100).toFixed(1)} %. Sus pesos no están cargados en producción y no se usa para estudiantes de EduMaster.</p><a href={benchmark.dataset_url} target="_blank" rel="noreferrer">Consultar fuente OULAD <Icon name="external" size={14}/></a></>}</div></details>
  </div>;
}

function SkillsPage({ onNavigate }: { onNavigate: (id: string) => void }) {
  type Evidence = { totals: { assessment_passes: number; lesson_completions: number }; indicators: { attempts: number }; courses: { id: string; title: string }[]; rows: { course_id: string; assessment_passes: number; lesson_completions: number }[] };
  const [evidence, setEvidence] = useState<Evidence | null>(null);
  const [error, setError] = useState('');
  useEffect(() => {
    const controller = new AbortController();
    void (async () => {
      const session = (await supabase?.auth.getSession())?.data.session;
      if (!session) throw new Error('Inicia sesión nuevamente para consultar tus evidencias.');
      const response = await fetch(`${apiBaseUrl}/api/v1/analytics/report?days=90`, { headers: { Authorization: `Bearer ${session.access_token}` }, signal: controller.signal });
      if (!response.ok) throw new Error('No se pudieron consultar las evidencias académicas.');
      const data = await response.json() as Evidence;
      if (!controller.signal.aborted) setEvidence(data);
    })().catch(cause => { if (!controller.signal.aborted) setError((cause as Error).message); });
    return () => controller.abort();
  }, []);
  const courses = new Map<string, { title: string; approved: number; lessons: number }>();
  for (const course of evidence?.courses ?? []) courses.set(course.id, { title: course.title, approved: 0, lessons: 0 });
  for (const row of evidence?.rows ?? []) {
    const course = courses.get(row.course_id);
    if (course) { course.approved += row.assessment_passes; course.lessons += row.lesson_completions; }
  }
  const withActivity = [...courses.entries()].filter(([, course]) => course.approved || course.lessons);
  return <div className="skills-page">
    <section className="skills-hero"><span className="panel-eyebrow">EVIDENCIA ANTES QUE ESTIMACIÓN</span><h2>Tu aprendizaje ya deja señales.</h2><p>Consulta resultados registrados en cursos. El dominio por competencia necesita vincular cada evaluación a una habilidad y definir criterios de nivel.</p><span className="skills-hero-mark" aria-hidden="true">◈</span></section>
    {error && <div className="academic-message academic-error" role="alert">{error}</div>}
    {!evidence && !error && <div className="panel skills-loading" role="status">Consultando resultados registrados…</div>}
    {evidence && <>
      <div className="skills-evidence" aria-label="Resultados académicos de los últimos 90 días"><div><span>EVALUACIONES APROBADAS</span><strong>{evidence.totals.assessment_passes}</strong><small>Eventos en 90 días</small></div><div><span>LECCIONES COMPLETADAS</span><strong>{evidence.totals.lesson_completions}</strong><small>Eventos en 90 días</small></div><div><span>INTENTOS ENVIADOS</span><strong>{evidence.indicators.attempts}</strong><small>En 90 días</small></div></div>
      <section className="skills-workspace panel"><div className="skills-workspace-head"><div><span className="panel-eyebrow">RESULTADOS COMPROBADOS</span><h3>Actividad por curso</h3></div><span>Últimos 90 días · datos reales</span></div>{withActivity.length ? <div className="skills-course-list">{withActivity.map(([id, course]) => <div key={id}><span className="skills-course-icon">◈</span><div><strong>{course.title}</strong><small>{course.lessons} {course.lessons === 1 ? 'lección completada' : 'lecciones completadas'}</small></div><span className="skills-course-passes">{course.approved} {course.approved === 1 ? 'aprobada' : 'aprobadas'}</span></div>)}</div> : <p>No se registraron lecciones completadas ni evaluaciones aprobadas durante este período.</p>}</section>
    </>}
    <section className="skills-next panel"><div><span className="panel-eyebrow">DOMINIO POR COMPETENCIA</span><h3>¿Por qué no aparece un nivel todavía?</h3><p>Las evaluaciones tienen calificaciones por curso, pero aún no indican qué competencia miden ni el criterio para determinar un nivel. Mostrar porcentajes ahora confundiría una nota con el dominio de una habilidad.</p></div><div className="skills-next-steps"><span><b>01</b> Definir competencias por curso</span><span><b>02</b> Asociar evaluaciones y criterios</span><span><b>03</b> Calcular niveles desde resultados</span></div><button className="outline-button" onClick={() => onNavigate('assessments')}>Ver evaluaciones →</button></section>
  </div>;
}

function LoginScreen({ onLogin, theme, onThemeChange }: {
  onLogin: (email: string, password: string) => Promise<void>;
  theme: 'dark' | 'light';
  onThemeChange: () => void;
}) {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError('');
    setSubmitting(true);
    try { await onLogin(email, password); }
    catch (cause) { setError(cause instanceof Error ? cause.message : 'No se pudo iniciar sesión.'); }
    finally { setSubmitting(false); }
  };
  return <main className={`login-page theme-${theme}`}>
    <div className="login-ambient login-ambient--one"/><div className="login-ambient login-ambient--two"/>
    <div className="login-grid" aria-hidden="true"/>
    <div className="login-frame">
      <header className="login-header">
        <div className="login-brand"><span className="brand-mark"><span>e</span><i/></span><span className="brand-word"><strong>edumaster<span>.ai</span></strong><small>INTELLIGENT LEARNING</small></span></div>
        <button className="login-theme" onClick={onThemeChange} aria-label={theme === 'dark' ? 'Activar modo claro' : 'Activar modo oscuro'} title={theme === 'dark' ? 'Modo claro' : 'Modo oscuro'}><Icon name={theme === 'dark' ? 'sun' : 'moon'} size={19}/><span>{theme === 'dark' ? 'Modo claro' : 'Modo oscuro'}</span></button>
      </header>
      <div className="login-layout">
        <section className="login-visual" aria-label="Presentación de EduMaster">
          <span className="login-eyebrow"><span/> PLATAFORMA EDUCATIVA INTELIGENTE</span>
          <h1>El futuro del aprendizaje <em>comienza aquí.</em></h1>
          <p>Explora rutas, comprende el progreso y descubre una nueva forma de aprender en un solo lugar.</p>
          <div className="login-network" aria-hidden="true">
            <div className="login-orbit login-orbit--outer"/><div className="login-orbit login-orbit--inner"/>
            <svg viewBox="0 0 600 460" preserveAspectRatio="xMidYMid meet">
              <defs><linearGradient id="login-line" x1="0" x2="1" y1="0" y2="1"><stop stopColor="#15dbfc" stopOpacity=".55"/><stop offset="1" stopColor="#9978ff" stopOpacity=".42"/></linearGradient><radialGradient id="login-core"><stop stopColor="#50e5ff"/><stop offset=".5" stopColor="#128af1"/><stop offset="1" stopColor="#542fe6"/></radialGradient></defs>
              <g className="login-lines" fill="none" stroke="url(#login-line)" strokeWidth="1.15">
                <path d="M300 226 138 124 92 235 164 342 300 226 421 91 514 174 478 330 354 377 300 226M138 124 421 91 514 174 300 226 92 235 478 330 164 342 354 377 138 124M164 342 421 91M92 235 354 377"/>
              </g>
              {([[138,124],[92,235],[164,342],[421,91],[514,174],[478,330],[354,377]] as const).map(([x,y],i)=><g key={i} className="login-node" style={{animationDelay:`${i * -.42}s`}}><circle cx={x} cy={y} r="10" fill="#1479d7" fillOpacity=".16"/><circle cx={x} cy={y} r="3.5" fill={i%2 ? '#a18bff' : '#30dbf7'}/></g>)}
              <g className="login-core"><circle cx="300" cy="226" r="62" fill="url(#login-core)" opacity=".13"/><circle cx="300" cy="226" r="43" fill="url(#login-core)" opacity=".22"/><circle cx="300" cy="226" r="26" fill="url(#login-core)"/><circle cx="300" cy="226" r="7" fill="#d4faff"/></g>
            </svg>
            <div className="login-float login-float--one"><span><Icon name="spark" size={17}/></span><div><strong>Aprende</strong><small>A tu propio ritmo</small></div></div>
            <div className="login-float login-float--two"><span><Icon name="chart" size={17}/></span><div><strong>Progresa</strong><small>Con claridad</small></div></div>
          </div>
          <div className="login-visual-foot"><span><Icon name="shield" size={16}/> ESPACIO DE DEMOSTRACIÓN</span><span>APRENDE · PRACTICA · DESTACA</span></div>
        </section>
        <section className="login-panel" aria-labelledby="login-title">
          <div className="login-panel-top"><span className="login-access-icon"><Icon name="lock" size={23}/></span><span className="login-portal-label"><span/> ACCESO A LA PLATAFORMA</span></div>
          <h2 id="login-title">Bienvenido <span>de nuevo.</span></h2>
          <p className="login-subtitle">Inicia sesión para entrar a tu espacio de aprendizaje.</p>
          <form onSubmit={submit} className="login-form" noValidate>
            <label htmlFor="login-email">Correo electrónico</label>
            <div className={`login-field ${error ? 'login-field--error' : ''}`}><Icon name="mail" size={19}/><input id="login-email" type="email" autoComplete="username" inputMode="email" placeholder="nombre@correo.com" value={email} onChange={e => {setEmail(e.target.value);setError('');}} required/></div>
            <label htmlFor="login-password">Contraseña</label>
            <div className={`login-field ${error ? 'login-field--error' : ''}`}><Icon name="lock" size={19}/><input id="login-password" type={showPassword ? 'text' : 'password'} autoComplete="current-password" placeholder="Ingresa tu contraseña" value={password} onChange={e => {setPassword(e.target.value);setError('');}} required/><button type="button" onClick={() => setShowPassword(visible => !visible)} aria-label={showPassword ? 'Ocultar contraseña' : 'Mostrar contraseña'} aria-pressed={showPassword}><Icon name={showPassword ? 'eyeOff' : 'eye'} size={19}/></button></div>
            {error && <div className="login-error" role="alert"><Icon name="shield" size={16}/>{error}</div>}
            <button type="submit" className="login-submit" disabled={submitting || !isConfigured}>{submitting ? 'Verificando acceso…' : 'Entrar a EduMaster'} <Icon name="arrow" size={19}/></button>
          </form>
          <div className="login-support"><span><Icon name="shield" size={17}/> Acceso protegido con Supabase</span><p>{isConfigured ? 'Tu identidad y tus permisos se verifican antes de acceder.' : 'Configura las variables del proyecto y la API para habilitar el acceso.'}</p></div>
        </section>
      </div>
      <footer className="login-footer"><span>© {new Date().getFullYear()} EduMaster.ai</span><span>Diseñado para aprender sin límites</span></footer>
    </div>
  </main>;
}

export default function App() {
  const [authState, setAuthState] = useState<'loading' | 'signedIn' | 'signedOut'>('loading');
  const [profile, setProfile] = useState<Profile | null>(null);
  const [section, setSection] = useState('dashboard');
  const dashboardState = useDashboard(profile);
  const notificationState = useNotifications(profile, dashboardState.revision);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [theme, setTheme] = useState<'dark' | 'light'>(() => {
    try { return localStorage.getItem('edumaster-theme') === 'light' ? 'light' : 'dark'; }
    catch { return 'dark'; }
  });
  const [globalSearch, setGlobalSearch] = useState('');
  const [notificationOpen, setNotificationOpen] = useState(false);
  const [profileOpen, setProfileOpen] = useState(false);
  const [searchOpen, setSearchOpen] = useState(false);
  useEffect(() => {
    document.documentElement.dataset.edumasterTheme = theme;
    try { localStorage.setItem('edumaster-theme', theme); } catch { /* La interfaz sigue funcionando sin almacenamiento local. */ }
  }, [theme]);
  useEffect(() => {
    let mounted = true;
    if (!supabase || !isConfigured) { setAuthState('signedOut'); return; }
    const client = supabase;
    const { data: { subscription } } = client.auth.onAuthStateChange((event) => {
      if (event === 'SIGNED_OUT' && mounted) { setProfile(null); setAuthState('signedOut'); }
    });
    void client.auth.getSession().then(async ({ data: { session } }) => {
      if (!session) { if (mounted) setAuthState('signedOut'); return; }
      try {
        const current = await loadProfile(session.access_token);
        if (mounted) { setProfile(current); setAuthState('signedIn'); }
      } catch {
        await client.auth.signOut({ scope: 'local' });
        if (mounted) setAuthState('signedOut');
      }
    }).catch(() => { if (mounted) setAuthState('signedOut'); });
    return () => { mounted = false; subscription.unsubscribe(); };
  }, []);
  const page = PAGE[section] ?? PAGE.dashboard;
  const navigate = (id:string) => {setSection(id);setMobileOpen(false);setSearchOpen(false);setNotificationOpen(false);setProfileOpen(false);window.scrollTo({top:0,behavior:'smooth'});};
  const toggleSidebar = () => {
    if (window.matchMedia('(max-width: 780px)').matches) setMobileOpen(open => !open);
    else setSidebarCollapsed(collapsed => !collapsed);
  };
  const visibleNavigation = navigation;
  const searchResults = useMemo(()=>visibleNavigation.filter(n=>n.label.toLowerCase().includes(globalSearch.toLowerCase())),[globalSearch,visibleNavigation]);
  const menuExpanded = window.matchMedia('(max-width: 780px)').matches ? mobileOpen : !sidebarCollapsed;
  const date = new Intl.DateTimeFormat('es-PE',{day:'numeric',month:'long',year:'numeric',timeZone:'America/Lima'}).format(new Date());
  const login = async (email: string, password: string) => {
    if (!supabase || !isConfigured) throw new Error('Configura Supabase y la API antes de iniciar sesión.');
    const { data, error } = await supabase.auth.signInWithPassword({ email: email.trim(), password });
    if (error || !data.session) throw error instanceof Error ? error : new Error('No se pudo iniciar sesión.');
    try {
      const current = await loadProfile(data.session.access_token);
      setProfile(current);
      setAuthState('signedIn');
    } catch (cause) {
      await supabase.auth.signOut({ scope: 'local' });
      throw cause;
    }
    setSection('dashboard');
  };
  const logout = async () => {
    if (supabase) {
      const { error } = await supabase.auth.signOut({ scope: 'local' });
      if (error) { window.alert('No se pudo cerrar la sesión. Vuelve a intentarlo.'); return; }
    }
    setProfile(null);
    setAuthState('signedOut');
    setSection('dashboard');
    setProfileOpen(false);
    setNotificationOpen(false);
    setSearchOpen(false);
    setMobileOpen(false);
    setGlobalSearch('');
    window.scrollTo({top:0,behavior:'instant'});
  };
  if (window.location.pathname.startsWith('/verify/')) return <CertificateVerification code={window.location.pathname.slice('/verify/'.length)}/>;
  if (authState === 'loading') return <div className={`auth-loading theme-${theme}`} role="status">Verificando sesión…</div>;
  if (authState !== 'signedIn' || !profile) return <LoginScreen onLogin={login} theme={theme} onThemeChange={()=>setTheme(current=>current==='dark'?'light':'dark')}/>;
  return <div className={`app-shell theme-${theme} ${sidebarCollapsed ? 'app-shell--sidebar-collapsed' : ''}`}>
    {mobileOpen && <button className="mobile-overlay" aria-label="Cerrar menú" onClick={()=>setMobileOpen(false)}/>}
    <aside id="edumaster-sidebar" className={`sidebar ${mobileOpen?'sidebar--open':''} ${sidebarCollapsed?'sidebar--collapsed':''}`}><div className="brand"><div className="brand-mark"><span>e</span><i/></div><div className="brand-word"><strong>edumaster<span>.ai</span></strong><small>INTELLIGENT LEARNING</small></div><button className="mobile-close" onClick={()=>setMobileOpen(false)} aria-label="Cerrar menú"><Icon name="close"/></button></div>
      <div className="workspace-card"><span className="workspace-avatar">E</span><div><small>ESPACIO DE TRABAJO</small><strong>Mi espacio académico</strong></div><Icon name="chevron" size={15}/></div>
      <nav className="sidebar-nav" aria-label="Navegación principal">{(['principal','academico','inteligencia','sistema'] as const).map(g=><div className="nav-group" key={g}><div className="nav-group-title">{g==='principal'?'GENERAL':g==='academico'?'ACADÉMICO':g==='inteligencia'?'INTELIGENCIA':'GESTIÓN'}</div>{visibleNavigation.filter(n=>n.group===g).map(n=><button key={n.id} className={`nav-link ${section===n.id?'nav-link--active':''}`} onClick={()=>navigate(n.id)} aria-current={section===n.id?'page':undefined}><Icon name={n.icon} size={18}/><span>{n.label}</span>{n.id==='tutor'&&<i className="nav-new">AI</i>}</button>)}</div>)}</nav>
      <div className="sidebar-bottom"><div className="sidebar-upgrade"><span className="upgrade-star"><Icon name="spark" size={17}/></span><strong>Aprende sin límites</strong><p>Una experiencia diseñada para descubrir tu potencial.</p><span className="upgrade-lines"/></div><div className="sidebar-profile"><span className="profile-avatar">EM</span><div><strong>{profile.email}</strong><small>{profile.role} · {profile.institution_id ? 'Institución asignada' : 'Sin institución'}</small></div><Icon name="more" size={17}/></div></div>
    </aside>
    <div className="main-column"><header className="topbar"><div className="topbar-left">
      <button className="sidebar-toggle icon-button" onClick={toggleSidebar} aria-controls="edumaster-sidebar" aria-label={menuExpanded ? 'Ocultar menú lateral' : 'Mostrar menú lateral'} aria-expanded={menuExpanded} title="Mostrar u ocultar menú"><Icon name="menu" size={20}/></button>
      <div className="breadcrumbs"><span>EduMaster</span><span className="slash">/</span><strong>{page.title}</strong></div></div>
      <div className="topbar-right"><span className="live-indicator"><i/> {dashboardState.connected ? 'Datos en vivo' : 'Datos académicos'}</span><div className="topbar-divider"/>
      <div className="header-search"><Icon name="search" size={17}/><input aria-label="Buscar sección" placeholder="Buscar en la plataforma..." value={globalSearch} onFocus={()=>setSearchOpen(true)} onChange={e=>{setGlobalSearch(e.target.value);setSearchOpen(true)}}/><kbd>⌘ K</kbd>{searchOpen&&globalSearch&&<div className="search-popover">{searchResults.length?searchResults.map(n=><button key={n.id} onClick={()=>{navigate(n.id);setGlobalSearch('')}}><Icon name={n.icon} size={17}/>{n.label}</button>):<p>Sin secciones coincidentes</p>}</div>}</div>
      <button className="header-icon theme-toggle" onClick={()=>setTheme(current=>current==='dark'?'light':'dark')} aria-label={theme==='dark'?'Activar modo claro':'Activar modo oscuro'} aria-pressed={theme==='light'} title={theme==='dark'?'Cambiar a modo claro':'Cambiar a modo oscuro'}><Icon name={theme==='dark'?'sun':'moon'} size={19}/></button>
      <NotificationCenter state={notificationState} open={notificationOpen} icon={<Icon name="bell" size={19}/>} onToggle={() => { setNotificationOpen(!notificationOpen); setProfileOpen(false); }} onNavigate={navigate}/>
      <div className="popover-anchor"><button className="top-avatar" aria-label="Abrir perfil" aria-expanded={profileOpen} onClick={()=>{setProfileOpen(!profileOpen);setNotificationOpen(false)}}>EM</button>{profileOpen&&<div className="header-popover profile-popover"><strong>{profile.email}</strong><p>Rol: {profile.role}</p><span>Acceso verificado por Supabase y la API.</span><div className="profile-popover-divider"/><button className="logout-button" onClick={()=>void logout()}><Icon name="logout" size={16}/> Cerrar sesión <Icon name="arrow" size={15}/></button></div>}</div></div></header>
      <main className="content"><div className="page-heading"><div><span className="page-eyebrow"><span/> {page.eyebrow}</span><h1>{page.title}<span className="heading-period">.</span></h1><p>{page.desc}</p></div><div className="heading-actions"><div className="date-pill"><Icon name="calendar" size={16}/>{date}</div></div></div>{section==='dashboard'?<LiveDashboard state={dashboardState} onNavigate={navigate}/>:section==='analytics'?<AnalyticsPage/>:section==='recommendations'||section==='tutor'?<GuidancePage key={section} section={section} profile={profile} onNavigate={navigate}/>:section==='activity'?<><LiveActivity state={dashboardState}/><NotificationActivity state={notificationState}/></>:section==='courses'||section==='paths'||section==='assessments'?<AcademicPage key={section} section={section} profile={profile}/>:section==='certificates'?<CertificatesPage profile={profile}/>:section==='neural'?<NeuralPage/>:<SkillsPage onNavigate={navigate}/>}<footer className="footer"><span>© {new Date().getFullYear()} EduMaster.ai · Aprende · Practica · Destaca</span><span>{section==='neural'?'Benchmark OULAD público · inferencia para alumnos deshabilitada':section==='tutor'?'Tutor académico · Cloudflare para conceptos · datos personales en EduMaster':'Datos académicos desde la API'}</span></footer></main>
    </div>
  </div>;
}
