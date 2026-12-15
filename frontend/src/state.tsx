import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react';
import { api, ApiError, setCsrfToken } from './api';
import type { Decision, SessionInfo } from './types';

interface SessionContextValue {
  session: SessionInfo | null;
  loading: boolean;
  refresh: () => Promise<SessionInfo>;
  login: (username: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
}

const SessionContext = createContext<SessionContextValue | null>(null);

export function useSession(): SessionContextValue {
  const value = useContext(SessionContext);
  if (!value) throw new Error('useSession deve ser usado dentro de SessionProvider');
  return value;
}

export function SessionProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<SessionInfo | null>(null);
  const [loading, setLoading] = useState(true);

  const applySession = useCallback((info: SessionInfo) => {
    setCsrfToken(info.csrf);
    setSession(info);
  }, []);

  const refresh = useCallback(async () => {
    const info = await api<SessionInfo>('/api/session');
    applySession(info);
    return info;
  }, [applySession]);

  useEffect(() => {
    let active = true;
    api<SessionInfo>('/api/session')
      .then((info) => {
        if (!active) return;
        applySession(info);
      })
      .catch(() => undefined)
      .finally(() => {
        if (active) setLoading(false);
      });
    const onUnauthorized = () => {
      refresh().catch(() => undefined);
    };
    window.addEventListener('imovel:unauthorized', onUnauthorized);
    return () => {
      active = false;
      window.removeEventListener('imovel:unauthorized', onUnauthorized);
    };
  }, [applySession, refresh]);

  const login = useCallback(
    async (username: string, password: string) => {
      const info = await api<SessionInfo>('/api/login', {
        method: 'POST',
        json: { username, password },
      });
      applySession(info);
    },
    [applySession],
  );

  const logout = useCallback(async () => {
    try {
      await api('/api/logout', { method: 'POST', json: {} });
    } finally {
      const info = await api<SessionInfo>('/api/session');
      applySession(info);
    }
  }, [applySession]);

  const value = useMemo(
    () => ({ session, loading, refresh, login, logout }),
    [session, loading, refresh, login, logout],
  );

  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

interface ToastOptions {
  undo?: () => void | Promise<void>;
  tone?: 'dark' | 'offline';
}

interface ToastContextValue {
  showToast: (message: string, options?: ToastOptions) => void;
  hideToast: () => void;
}

const ToastContext = createContext<ToastContextValue | null>(null);

export function useToast(): ToastContextValue {
  const value = useContext(ToastContext);
  if (!value) throw new Error('useToast deve ser usado dentro de ToastProvider');
  return value;
}

export function ToastProvider({ children }: { children: ReactNode }) {
  const [message, setMessage] = useState<string | null>(null);
  const [tone, setTone] = useState<'dark' | 'offline'>('dark');
  const [undo, setUndo] = useState<(() => void | Promise<void>) | null>(null);
  const timer = useRef<number | null>(null);

  const clearTimer = () => {
    if (timer.current !== null) {
      window.clearTimeout(timer.current);
      timer.current = null;
    }
  };

  const hideToast = useCallback(() => {
    clearTimer();
    setMessage(null);
    setUndo(null);
  }, []);

  const showToast = useCallback((text: string, options: ToastOptions = {}) => {
    clearTimer();
    setMessage(text);
    setTone(options.tone ?? 'dark');
    setUndo(() => options.undo ?? null);
    timer.current = window.setTimeout(() => {
      setMessage(null);
      setUndo(null);
      timer.current = null;
    }, 6000);
  }, []);

  useEffect(() => () => clearTimer(), []);

  const onUndo = async () => {
    if (!undo) return;
    const action = undo;
    hideToast();
    await action();
  };

  const value = useMemo(() => ({ showToast, hideToast }), [showToast, hideToast]);

  return (
    <ToastContext.Provider value={value}>
      {children}
      <output
        id="toast"
        className={`toast${message ? ' show' : ''}${tone === 'offline' ? ' offline' : ''}`}
        aria-live="polite"
      >
        {message && (
          <>
            <span>{message}</span>
            {undo && (
              <button type="button" className="undo" onClick={onUndo}>
                Desfazer
              </button>
            )}
          </>
        )}
      </output>
    </ToastContext.Provider>
  );
}

const QUEUE_KEY = 'imovel.triage.queue';

interface QueuedDecision {
  id: number;
  decision: Exclude<Decision, 'seen'>;
  at: number;
}

function readQueue(): QueuedDecision[] {
  try {
    const raw = window.localStorage.getItem(QUEUE_KEY);
    const parsed: unknown = raw ? JSON.parse(raw) : [];
    return Array.isArray(parsed) ? (parsed as QueuedDecision[]) : [];
  } catch {
    return [];
  }
}

function writeQueue(items: QueuedDecision[]): void {
  try {
    window.localStorage.setItem(QUEUE_KEY, JSON.stringify(items));
  } catch {
    // Storage unavailable: the decision stays for this page only.
  }
}

interface OfflineContextValue {
  online: boolean;
  enqueue: (id: number, decision: Exclude<Decision, 'seen'>) => void;
}

const OfflineContext = createContext<OfflineContextValue | null>(null);

export function useOfflineQueue(): OfflineContextValue {
  const value = useContext(OfflineContext);
  if (!value) throw new Error('useOfflineQueue deve ser usado dentro de OfflineProvider');
  return value;
}

export function OfflineProvider({ children }: { children: ReactNode }) {
  const [online, setOnline] = useState(() => navigator.onLine !== false);
  const flushing = useRef(false);
  const { showToast } = useToast();

  const flush = useCallback(async () => {
    if (flushing.current || !navigator.onLine) return;
    if (['/login', '/setup'].includes(window.location.pathname)) return;
    const queue = readQueue();
    if (!queue.length) return;
    flushing.current = true;
    let sent = 0;
    let rejected = 0;
    let authLost = false;
    try {
      while (queue.length) {
        const item = queue[0];
        try {
          await api(`/api/listings/${item.id}/triage`, {
            method: 'POST',
            json: { decision: item.decision },
          });
          sent += 1;
          queue.shift();
          writeQueue(queue);
        } catch (error) {
          if (error instanceof ApiError && error.status === 401) {
            authLost = true;
            break;
          }
          if (error instanceof ApiError && error.status >= 400 && error.status < 500) {
            rejected += 1;
            queue.shift();
            writeQueue(queue);
            continue;
          }
          break;
        }
      }
    } finally {
      flushing.current = false;
    }
    if (authLost) {
      window.location.assign('/login');
      return;
    }
    if (sent > 0) {
      window.dispatchEvent(new Event('imovel:queue-flushed'));
    }
    const parts: string[] = [];
    if (sent > 0) parts.push(`${sent} decisão(ões) enviada(s)`);
    if (rejected > 0) parts.push(`${rejected} decisão(ões) não puderam ser salvas`);
    if (parts.length) showToast(parts.join(' · '), { tone: 'offline' });
  }, [showToast]);

  useEffect(() => {
    const onOnline = () => {
      setOnline(true);
      flush().catch(() => undefined);
    };
    const onOffline = () => setOnline(false);
    window.addEventListener('online', onOnline);
    window.addEventListener('offline', onOffline);
    flush().catch(() => undefined);
    return () => {
      window.removeEventListener('online', onOnline);
      window.removeEventListener('offline', onOffline);
    };
  }, [flush]);

  const enqueue = useCallback((id: number, decision: Exclude<Decision, 'seen'>) => {
    const queue = readQueue();
    if (!queue.some((item) => item.id === id)) {
      queue.push({ id, decision, at: Date.now() });
      writeQueue(queue);
    }
  }, []);

  const value = useMemo(() => ({ online, enqueue }), [online, enqueue]);
  return <OfflineContext.Provider value={value}>{children}</OfflineContext.Provider>;
}
