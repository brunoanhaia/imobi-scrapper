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
  markConfigured: () => void;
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

  const generation = useRef(0);
  const markConfigured = useCallback(() => {
    generation.current++;
    setSession((prev) => prev && { ...prev, configured: true });
    setLoading(false);
  }, []);

  const applySession = useCallback((info: SessionInfo) => {
    setCsrfToken(info.csrf);
    setSession(info);
  }, []);

  const refresh = useCallback(async () => {
    const request = ++generation.current;
    const info = await api<SessionInfo>('/api/session');
    if (generation.current === request) applySession(info);
    return info;
  }, [applySession]);

  useEffect(() => {
    let active = true;
    refresh()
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
  }, [refresh]);

  const login = useCallback(
    async (username: string, password: string) => {
      const info = await api<SessionInfo>('/api/login', {
        method: 'POST',
        json: { username, password },
      });
      generation.current++;
      applySession(info);
      setLoading(false);
    },
    [applySession],
  );

  const logout = useCallback(async () => {
    await api('/api/logout', { method: 'POST', json: {} });
    setCsrfToken('');
    setSession((prev) => prev && { ...prev, authenticated: false, csrf: '' });
    await refresh().catch(() => undefined);
  }, [refresh]);

  const value = useMemo(
    () => ({ session, loading, refresh, markConfigured, login, logout }),
    [session, loading, refresh, markConfigured, login, logout],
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
  const { session } = useSession();
  const csrf = session?.authenticated && session.csrf;
  const flushing = useRef(false);
  const { showToast } = useToast();

  const flush = useCallback(async () => {
    if (flushing.current || !navigator.onLine) return;
    if (!csrf) return;
    const queue = readQueue();
    flushing.current = true;
    let sent = 0;
    let rejected = 0;
    try {
      for (const item of queue) {
        try {
          await api(`/api/listings/${item.id}/triage`, {
            method: 'POST',
            json: { decision: item.decision },
          });
          sent += 1;
        } catch (error) {
          if (!(error instanceof ApiError) || ![404, 422].includes(error.status)) break;
          rejected += 1;
        }
        // Preserve replacements queued while this request was pending.
        const remaining = readQueue().filter((entry) =>
          entry.id !== item.id || entry.at !== item.at || entry.decision !== item.decision
        );
        writeQueue(remaining);
      }
    } finally {
      flushing.current = false;
    }
    if (sent > 0) {
      window.dispatchEvent(new Event('imovel:queue-flushed'));
    }
    const parts: string[] = [];
    if (sent > 0) parts.push(`${sent} decisão(ões) enviada(s)`);
    if (rejected > 0) parts.push(`${rejected} decisão(ões) não puderam ser salvas`);
    if (parts.length) showToast(parts.join(' · '), { tone: 'offline' });
  }, [csrf, showToast]);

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
    const queue = readQueue().filter((item) => item.id !== id);
    queue.push({ id, decision, at: Date.now() });
    writeQueue(queue);
  }, []);

  const value = useMemo(() => ({ online, enqueue }), [online, enqueue]);
  return <OfflineContext.Provider value={value}>{children}</OfflineContext.Provider>;
}
