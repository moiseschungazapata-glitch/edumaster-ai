import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react';
import { apiBaseUrl, supabase, type Profile } from './auth';

export type NotificationItem = { id: number; event_id: number; kind: string; title: string; course_id: string | null; occurred_at: string; read_at: string | null };
type NotificationData = { unread_count: number; items: NotificationItem[] };

async function authorized(path: string, method = 'GET', body?: unknown) {
  const token = (await supabase?.auth.getSession())?.data.session?.access_token;
  if (!token) throw new Error('Inicia sesión de nuevo.');
  const response = await fetch(`${apiBaseUrl}/api/v1/notifications${path}`, {
    method, headers: { Authorization: `Bearer ${token}`, ...(body ? { 'Content-Type': 'application/json' } : {}) },
    ...(body ? { body: JSON.stringify(body) } : {}), signal: AbortSignal.timeout(15000),
  });
  if (!response.ok) throw new Error(`No se pudieron actualizar las notificaciones (${response.status}).`);
  return response;
}

export function useNotifications(profile: Profile | null, revision: number) {
  const [data, setData] = useState<NotificationData>({ unread_count: 0, items: [] });
  const [ownerId, setOwnerId] = useState<string | null>(null);
  const currentProfileId = useRef(profile?.id ?? null);
  const requestVersion = useRef(0);
  currentProfileId.current = profile?.id ?? null;
  const [muted, setMuted] = useState(false);
  const [error, setError] = useState('');
  const reload = useCallback(async () => {
    if (!profile) return;
    const requestId = ++requestVersion.current;
    try {
      const [list, settings] = await Promise.all([authorized('?limit=100&days=90'), authorized('/settings')]);
      const next = await list.json() as NotificationData;
      const nextSettings = await settings.json() as { muted: boolean };
      if (currentProfileId.current !== profile.id || requestId !== requestVersion.current) return;
      setOwnerId(profile.id);
      setData(next);
      setMuted(nextSettings.muted);
      setError('');
    } catch (cause) { if (currentProfileId.current === profile.id && requestId === requestVersion.current) setError((cause as Error).message); }
  }, [profile]);
  useEffect(() => { if (!profile) { setOwnerId(null); setData({ unread_count: 0, items: [] }); setMuted(false); return; } void reload(); }, [profile, revision, reload]);
  useEffect(() => { if (!profile) return; const timer = window.setInterval(() => void reload(), 60000); return () => window.clearInterval(timer); }, [profile, reload]);
  const markRead = async (id: number) => { try { await authorized(`/${id}/read`, 'POST'); await reload(); } catch (cause) { setError((cause as Error).message); } };
  const readAll = async () => { try { await authorized('/read-all', 'POST'); await reload(); } catch (cause) { setError((cause as Error).message); } };
  const setSilenced = async (value: boolean) => { try { await authorized('/settings', 'PATCH', { muted: value }); setMuted(value); await reload(); } catch (cause) { setError((cause as Error).message); } };
  const visibleData: NotificationData = ownerId === profile?.id ? data : { unread_count: 0, items: [] };
  return { ...visibleData, muted: ownerId === profile?.id && muted, error, reload, markRead, readAll, setSilenced };
}

export type NotificationState = ReturnType<typeof useNotifications>;
const dateText = (value: string) => new Intl.DateTimeFormat('es-PE', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', timeZone: 'America/Lima' }).format(new Date(value));

export function NotificationCenter({ state, open, icon, onToggle, onNavigate }: { state: NotificationState; open: boolean; icon: ReactNode; onToggle: () => void; onNavigate: (section: string) => void }) {
  return <div className="popover-anchor"><button className="header-icon" aria-label={`Notificaciones: ${state.unread_count} sin leer`} aria-expanded={open} onClick={onToggle}>
    {icon}{state.unread_count > 0 && <span className="notification-count">{state.unread_count > 99 ? '99+' : state.unread_count}</span>}
  </button>{open && <div className="header-popover notification-popover"><strong>Notificaciones académicas</strong>
    {state.error && <p role="alert">{state.error}</p>}
    <div className="notification-actions"><button onClick={() => void state.readAll()} disabled={!state.unread_count}>Marcar todas leídas</button><button onClick={() => void state.setSilenced(!state.muted)}>{state.muted ? 'Reactivar avisos' : 'Silenciar avisos'}</button></div>
    {state.items.slice(0, 5).map(item => <button className={`notification-row ${item.read_at ? '' : 'notification-unread'}`} key={item.id} onClick={() => void state.markRead(item.id)}><span>{item.title}</span><small>{dateText(item.occurred_at)}</small></button>)}
    {!state.items.length && <p>No hay avisos recientes.</p>}
    <button onClick={() => onNavigate('activity')}>Ver actividad y avisos</button>
  </div>}</div>;
}

export function NotificationActivity({ state }: { state: NotificationState }) {
  const [kind, setKind] = useState('');
  const [days, setDays] = useState(30);
  const [unreadOnly, setUnreadOnly] = useState(false);
  const kinds = [...new Set(state.items.map(item => item.kind))];
  const cutoff = Date.now() - days * 86400000;
  const visible = state.items.filter(item => (!kind || item.kind === kind) && (!unreadOnly || !item.read_at) && new Date(item.occurred_at).getTime() >= cutoff);
  return <section className="panel academic-panel"><h2>Avisos para ti</h2><p>{state.unread_count} sin leer. {state.muted ? 'Avisos silenciados.' : 'Avisos activos.'}</p>
    <div className="live-filters"><label>Periodo<select value={days} onChange={e => setDays(Number(e.target.value))}><option value={7}>7 días</option><option value={30}>30 días</option><option value={90}>90 días</option></select></label>
      <label>Tipo<select value={kind} onChange={e => setKind(e.target.value)}><option value="">Todos</option>{kinds.map(value => <option value={value} key={value}>{value.replaceAll('_', ' ')}</option>)}</select></label>
      <label><input type="checkbox" checked={unreadOnly} onChange={e => setUnreadOnly(e.target.checked)}/> Solo sin leer</label>
      <button className="outline-button" disabled={!state.unread_count} onClick={() => void state.readAll()}>Marcar todas leídas</button>
    </div>
    {state.error && <p role="alert">{state.error}</p>}
    {visible.length ? <ul className="live-events">{visible.map(item => <li key={item.id}><span>{item.title} {item.read_at ? '' : '(sin leer)'}</span><time>{dateText(item.occurred_at)}</time>{!item.read_at && <button className="outline-button" onClick={() => void state.markRead(item.id)}>Marcar leída</button>}</li>)}</ul> : <p>No hay avisos para estos filtros.</p>}
  </section>;
}
