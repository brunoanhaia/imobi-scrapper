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
import { runListingMutation } from './mutations';
import type { Decision, SessionInfo } from './types';

interface SessionContextValue {
  session: SessionInfo | null;
  loading: boolean;
  refresh: () => Promise<SessionInfo>;
  markConfigured: () => void;
  // eslint-disable-next-line no-unused-vars
  login: (username: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
}

const SessionContext = createContext<SessionContextValue | null>(null);

export function useSession(): SessionContextValue {
  const value = useContext(SessionContext);
  if (!value) throw new Error('useSession deve ser usado dentro de SessionProvider');
  return value;
}

export function SessionProvider({ children }: Readonly<{ children: ReactNode }>) {
  const [session, setSession] = useState<SessionInfo | null>(null);
  const [loading, setLoading] = useState(true);
  const generation = useRef(0);
  const pendingRefresh = useRef<Promise<SessionInfo> | null>(null);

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
    const promise = api<SessionInfo>('/api/session');
    pendingRefresh.current = promise;
    try {
      const info = await promise;
      if (generation.current === request) applySession(info);
      return info;
    } finally {
      if (pendingRefresh.current === promise) pendingRefresh.current = null;
    }
  }, [applySession]);

  useEffect(() => {
    let active = true;
    void refresh()
      .catch(() => undefined)
      .finally(() => {
        if (active) setLoading(false);
      });
    const onUnauthorized = () => {
      if (window.location.pathname === '/login' || window.location.pathname === '/setup') return;
      void refresh().catch(() => undefined);
    };
    window.addEventListener('imovel:unauthorized', onUnauthorized);
    return () => {
      active = false;
      window.removeEventListener('imovel:unauthorized', onUnauthorized);
    };
  }, [refresh]);

  const login = useCallback(
    async (username: string, password: string) => {
      const pending = pendingRefresh.current;
      if (pending) await pending.catch(() => undefined);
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
  }, []);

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
  // eslint-disable-next-line no-unused-vars
  showToast: (message: string, options?: ToastOptions) => void;
  hideToast: () => void;
}

const ToastContext = createContext<ToastContextValue | null>(null);

export function useToast(): ToastContextValue {
  const value = useContext(ToastContext);
  if (!value) throw new Error('useToast deve ser usado dentro de ToastProvider');
  return value;
}

export function ToastProvider({ children }: Readonly<{ children: ReactNode }>) {
  const [message, setMessage] = useState<string | null>(null);
  const [tone, setTone] = useState<'dark' | 'offline'>('dark');
  const [undo, setUndo] = useState<(() => void | Promise<void>) | null>(null);
  const timer = useRef<number | null>(null);

  const clearTimer = useCallback(() => {
    if (timer.current !== null) {
      window.clearTimeout(timer.current);
      timer.current = null;
    }
  }, []);

  const hideToast = useCallback(() => {
    clearTimer();
    setMessage(null);
    setUndo(null);
  }, [clearTimer]);

  const showToast = useCallback(
    (text: string, options: ToastOptions = {}) => {
      clearTimer();
      setMessage(text);
      setTone(options.tone ?? 'dark');
      setUndo(() => options.undo ?? null);
      timer.current = window.setTimeout(() => {
        setMessage(null);
        setUndo(null);
        timer.current = null;
      }, 6000);
    },
    [clearTimer],
  );

  useEffect(() => {
    return () => {
      clearTimer();
    };
  }, [clearTimer]);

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
              <button
                type="button"
                className="undo"
                onClick={() => {
                  void onUndo();
                }}
              >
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

function writeQueue(items: QueuedDecision[]): boolean {
  try {
    window.localStorage.setItem(QUEUE_KEY, JSON.stringify(items));
    return true;
  } catch {
    return false;
  }
}

async function sendQueuedDecision(item: QueuedDecision): Promise<'sent' | 'rejected' | 'retry'> {
  try {
    await runListingMutation(item.id, () =>
      api(`/api/listings/${item.id}/triage`, {
        method: 'POST',
        json: { decision: item.decision },
      }),
    );
    return 'sent';
  } catch (error) {
    if (error instanceof ApiError) {
      if (error.status === 422) return 'rejected';
      if (error.status === 404 && error.message === 'imóvel não encontrado') {
        return 'rejected';
      }
    }
    return 'retry';
  }
}

function removeQueuedDecision(item: QueuedDecision): boolean {
  const queue = readQueue();
  const index = queue.findIndex(
    (entry) =>
      entry.id === item.id && entry.at === item.at && entry.decision === item.decision,
  );
  if (index === -1) return true;
  queue.splice(index, 1);
  return writeQueue(queue);
}

export function discardQueuedDecisions(listingId: number, before?: number): void {
  const queue = readQueue();
  const remaining = queue.filter(
    (entry) => !(entry.id === listingId && (before === undefined || entry.at <= before)),
  );
  if (remaining.length !== queue.length) writeQueue(remaining);
}

function announceFlushResult(
  sent: number,
  rejected: number,
  showToast: ToastContextValue['showToast'],
): void {
  const parts: string[] = [];
  if (sent > 0) parts.push(`${sent} decisão(ões) enviada(s)`);
  if (rejected > 0) parts.push(`${rejected} decisão(ões) não puderam ser salvas`);
  if (parts.length > 0) showToast(parts.join(' · '), { tone: 'offline' });
}

interface OfflineContextValue {
  online: boolean;
  // eslint-disable-next-line no-unused-vars
  enqueue: (id: number, decision: Exclude<Decision, 'seen'>) => boolean;
}

const OfflineContext = createContext<OfflineContextValue | null>(null);

export function useOfflineQueue(): OfflineContextValue {
  const value = useContext(OfflineContext);
  if (!value) throw new Error('useOfflineQueue deve ser usado dentro de OfflineProvider');
  return value;
}

export function OfflineProvider({ children }: Readonly<{ children: ReactNode }>) {
  const [online, setOnline] = useState(() => navigator.onLine);
  const { session } = useSession();
  const csrf = session?.authenticated && session.csrf;
  const flushing = useRef(false);
  const { showToast } = useToast();

  const flush = useCallback(async () => {
    if (flushing.current || !navigator.onLine || !csrf) return;
    flushing.current = true;
    let sent = 0;
    let rejected = 0;
    try {
      while (true) {
        const queue = readQueue();
        if (queue.length === 0) break;
        const item = queue[0];
        const result = await sendQueuedDecision(item);
        if (result === 'retry') break;
        if (result === 'sent') sent += 1;
        else rejected += 1;
        if (!removeQueuedDecision(item)) break;
      }
    } finally {
      flushing.current = false;
    }
    if (sent > 0) {
      window.dispatchEvent(new Event('imovel:queue-flushed'));
    }
    announceFlushResult(sent, rejected, showToast);
  }, [csrf, showToast]);

  useEffect(() => {
    const onOnline = () => {
      setOnline(true);
      void flush();
    };
    const onOffline = () => {
      setOnline(false);
    };
    window.addEventListener('online', onOnline);
    window.addEventListener('offline', onOffline);
    void flush();
    return () => {
      window.removeEventListener('online', onOnline);
      window.removeEventListener('offline', onOffline);
    };
  }, [flush]);

  const enqueue = useCallback((id: number, decision: Exclude<Decision, 'seen'>): boolean => {
    const queue = readQueue();
    queue.push({ id, decision, at: Date.now() });
    return writeQueue(queue);
  }, []);

  const value = useMemo(() => ({ online, enqueue }), [online, enqueue]);
  return <OfflineContext.Provider value={value}>{children}</OfflineContext.Provider>;
}
