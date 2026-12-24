import { Alert, Snackbar } from '@mui/material';
import { AppButton as Button } from './components/AppButton';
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
import {
  api,
  ApiError,
  DATABASE_RESTORED_EVENT,
  getDatabaseEpoch,
  setCsrfToken,
  setDatabaseEpoch,
} from './api';
import { applySessionEpoch } from './sessionEpoch';
import { runListingMutation } from './mutations';
import type { Decision, SessionInfo } from './types';
import type { Callback } from './callbacks';

interface SessionContextValue {
  session: SessionInfo | null;
  loading: boolean;
  refresh: () => Promise<SessionInfo>;
  markConfigured: () => void;
  login: Callback<[string, string], Promise<void>>;
  logout: () => Promise<void>;
}

const SessionContext = createContext<SessionContextValue | null>(null);
const SESSION_REFRESHED_EVENT = 'imovel:session-refreshed';
let sessionRequestGeneration = 0;
let epochHandoffBlocked = false;

export function useSession(): SessionContextValue {
  const value = useContext(SessionContext);
  if (!value) throw new Error('useSession deve ser usado dentro de SessionProvider');
  return value;
}

export function SessionProvider({ children }: Readonly<{ children: ReactNode }>) {
  const [session, setSession] = useState<SessionInfo | null>(null);
  const [loading, setLoading] = useState(true);
  const pendingRefresh = useRef<Promise<SessionInfo> | null>(null);

  const markConfigured = useCallback(() => {
    sessionRequestGeneration += 1;
    setSession((prev) => prev && { ...prev, configured: true });
    setLoading(false);
  }, []);

  const applySession = useCallback((info: SessionInfo) => {
    applySessionEpoch(info, {
      currentEpoch: getDatabaseEpoch,
      markLegacyBaseline,
      reload: () => {
        window.location.reload();
      },
      publish: (session) => {
        setCsrfToken(session.csrf);
        setDatabaseEpoch(session.database_epoch);
        setSession(info);
      },
    });
  }, []);

  const refresh = useCallback(async () => {
    const request = ++sessionRequestGeneration;
    const promise = api<SessionInfo>('/api/session');
    pendingRefresh.current = promise;
    try {
      const info = await promise;
      if (sessionRequestGeneration === request) applySession(info);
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
    const onDatabaseRestored = () => {
      void refresh().catch(() => undefined);
    };
    const onSessionRefreshed = (event: Event) => {
      applySession((event as CustomEvent<SessionInfo>).detail);
    };
    window.addEventListener('imovel:unauthorized', onUnauthorized);
    window.addEventListener(DATABASE_RESTORED_EVENT, onDatabaseRestored);
    window.addEventListener(SESSION_REFRESHED_EVENT, onSessionRefreshed);
    return () => {
      active = false;
      window.removeEventListener('imovel:unauthorized', onUnauthorized);
      window.removeEventListener(DATABASE_RESTORED_EVENT, onDatabaseRestored);
      window.removeEventListener(SESSION_REFRESHED_EVENT, onSessionRefreshed);
    };
  }, [applySession, refresh]);

  const login = useCallback(
    async (username: string, password: string) => {
      const pending = pendingRefresh.current;
      if (pending) await pending.catch(() => undefined);
      await refresh().catch(() => undefined);
      const info = await api<SessionInfo>('/api/login', {
        method: 'POST',
        json: { username, password },
      });
      sessionRequestGeneration += 1;
      applySession(info);
      setLoading(false);
    },
    [applySession, refresh],
  );

  const logout = useCallback(async () => {
    await api('/api/logout', { method: 'POST', json: {} });
    setCsrfToken('');
    setDatabaseEpoch('');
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
  showToast: Callback<[string, ToastOptions?]>;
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

  const hideToast = useCallback(
    (_event?: React.SyntheticEvent | Event | null, reason?: string) => {
      if (reason === 'clickaway') return;
      clearTimer();
      setMessage(null);
      setUndo(null);
    },
    [clearTimer],
  );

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
      <Snackbar
        open={Boolean(message)}
        onClose={hideToast}
        anchorOrigin={{ vertical: 'bottom', horizontal: 'center' }}
        sx={{
          bottom: {
            xs: 'calc(72px + env(safe-area-inset-bottom)) !important',
            md: 'calc(24px + env(safe-area-inset-bottom)) !important',
          },
        }}
      >
        <Alert
          id="toast"
          severity={tone === 'offline' ? 'warning' : 'info'}
          variant="filled"
          aria-live="polite"
          action={
            undo ? (
              <Button
                color="inherit"
                size="small"
                onClick={() => {
                  void onUndo();
                }}
              >
                Desfazer
              </Button>
            ) : undefined
          }
        >
          {message}
        </Alert>
      </Snackbar>
    </ToastContext.Provider>
  );
}

const QUEUE_KEY = 'imovel.triage.queue';
const LEGACY_QUEUE_EPOCH_KEY = 'imovel.triage.queue-legacy-epoch';
const QUEUE_LOCK_NAME = 'imovel.triage.queue-lock';

interface QueuedDecision {
  id: number;
  decision: Exclude<Decision, 'seen'>;
  at: number;
  epoch?: string;
}

function isQueueDecision(value: unknown): value is Exclude<Decision, 'seen'> {
  return value === 'yes' || value === 'maybe' || value === 'no';
}

function isQueueTimestamp(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value) && value >= 0;
}

function parseQueueListingId(value: unknown): number | null {
  if (typeof value === 'number') {
    return Number.isSafeInteger(value) && value > 0 ? value : null;
  }
  if (typeof value === 'string' && /^\d+$/.test(value)) {
    const id = Number(value);
    return Number.isSafeInteger(id) && id > 0 ? id : null;
  }
  return null;
}

function parseQueuedDecision(value: unknown): QueuedDecision | null {
  if (!value || typeof value !== 'object') return null;
  const { id: rawId, decision, at, epoch: rawEpoch } = value as Record<string, unknown>;
  const id = parseQueueListingId(rawId);
  if (id === null || !isQueueDecision(decision) || !isQueueTimestamp(at)) return null;
  const epoch = typeof rawEpoch === 'string' && rawEpoch ? rawEpoch : undefined;
  return epoch ? { id, decision, at, epoch } : { id, decision, at };
}

let localQueueLock: Promise<void> = Promise.resolve();

function localQueueExclusive<T>(run: () => Promise<T>): Promise<T> {
  const result = localQueueLock.then(run, run);
  localQueueLock = result.then(
    () => undefined,
    () => undefined,
  );
  return result;
}

function withQueueLock<T>(operation: () => T): Promise<T> {
  const run = (): Promise<T> => Promise.resolve().then(operation);
  const locks =
    typeof navigator === 'undefined'
      ? undefined
      : (navigator as unknown as { locks?: LockManager }).locks;
  if (!locks) return localQueueExclusive(run);
  let started = false;
  const fallback = (error: unknown): Promise<T> => {
    if (started) throw error;
    return localQueueExclusive(run);
  };
  return Promise.resolve()
    .then(() =>
      locks.request(QUEUE_LOCK_NAME, () => {
        started = true;
        return run();
      }),
    )
    .catch(fallback);
}

function legacyQueueEpoch(): string {
  try {
    return window.localStorage.getItem(LEGACY_QUEUE_EPOCH_KEY) ?? '';
  } catch {
    return '';
  }
}

function queuedDecisionEpoch(item: QueuedDecision): string {
  return item.epoch ?? legacyQueueEpoch();
}

function readQueue(): QueuedDecision[] {
  try {
    const raw = window.localStorage.getItem(QUEUE_KEY);
    const parsed: unknown = raw ? JSON.parse(raw) : [];
    if (!Array.isArray(parsed)) return [];
    const entries: unknown[] = parsed as unknown[];
    const items: QueuedDecision[] = [];
    for (const value of entries) {
      const item = parseQueuedDecision(value);
      if (item) items.push(item);
    }
    return items;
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

function prepareLegacyQueueForEpochChange(epoch: string): boolean {
  try {
    window.localStorage.setItem(LEGACY_QUEUE_EPOCH_KEY, epoch);
    return true;
  } catch {
    return false;
  }
}

function markLegacyBaseline(epoch: string): boolean {
  const saved = prepareLegacyQueueForEpochChange(epoch);
  epochHandoffBlocked = !saved;
  return saved;
}

function isSameQueuedDecision(entry: QueuedDecision, item: QueuedDecision): boolean {
  return entry.id === item.id && entry.at === item.at && entry.decision === item.decision;
}

function queueContainsDecision(item: QueuedDecision): boolean {
  return readQueue().some((entry) => isSameQueuedDecision(entry, item));
}

const CSRF_EXPIRED_MESSAGE = 'sessão expirada; recarregue a página';
const INVALID_DECISION_MESSAGE = 'decisão inválida';
const LISTING_NOT_FOUND_MESSAGE = 'imóvel não encontrado';

async function refreshSession(): Promise<SessionInfo | null> {
  const request = ++sessionRequestGeneration;
  const info = await api<SessionInfo>('/api/session');
  if (sessionRequestGeneration !== request) return null;
  const outcome = applySessionEpoch(info, {
    currentEpoch: getDatabaseEpoch,
    markLegacyBaseline,
    reload: () => {
      window.location.reload();
    },
    publish: (session) => {
      setCsrfToken(session.csrf);
      setDatabaseEpoch(session.database_epoch);
      window.dispatchEvent(
        new CustomEvent<SessionInfo>(SESSION_REFRESHED_EVENT, { detail: info }),
      );
    },
  });
  return outcome === 'applied' ? info : null;
}

type QueueOutcome = 'sent' | 'rejected' | 'retry' | 'skipped' | 'stale';
type DecisionFailure = 'refreshed' | 'rejected' | 'stale' | 'retry';

async function postQueuedDecision(
  item: QueuedDecision,
  databaseEpoch: string,
): Promise<'sent' | 'skipped' | 'stale'> {
  return runListingMutation(item.id, async () => {
    const itemEpoch = queuedDecisionEpoch(item);
    if (itemEpoch && databaseEpoch && itemEpoch !== databaseEpoch) return 'stale';
    if (!queueContainsDecision(item)) return 'skipped';
    await api(`/api/listings/${item.id}/triage`, {
      method: 'POST',
      json: { decision: item.decision, database_epoch: itemEpoch },
    });
    return 'sent';
  });
}

function classifyDecisionError(error: unknown): DecisionFailure {
  if (!(error instanceof ApiError)) return 'retry';
  if (error.status === 400 && error.message === CSRF_EXPIRED_MESSAGE) return 'refreshed';
  if (error.status === 409 && error.message === 'banco de dados restaurado') return 'stale';
  return isTriagedDecisionFailure(error) ? 'rejected' : 'retry';
}

function isTriagedDecisionFailure(error: ApiError): boolean {
  if (error.status === 422) return true;
  if (error.status === 404 && error.message === LISTING_NOT_FOUND_MESSAGE) return true;
  return error.status === 400 && error.message === INVALID_DECISION_MESSAGE;
}

async function sendQueuedDecision(
  item: QueuedDecision,
  databaseEpoch: string,
): Promise<QueueOutcome> {
  try {
    return await postQueuedDecision(item, databaseEpoch);
  } catch (error) {
    const failure = classifyDecisionError(error);
    if (failure !== 'refreshed') return failure;
    try {
      await refreshSession();
    } catch {
      return 'retry';
    }
    // Do not blindly resend after CSRF refresh: another tab may have saved a
    // newer action on this listing. Keep the entry for a later confirmed drain.
    return 'retry';
  }
}

function removeQueuedDecision(item: QueuedDecision): Promise<boolean> {
  return withQueueLock(() => {
    const queue = readQueue();
    const index = queue.findIndex((entry) => isSameQueuedDecision(entry, item));
    if (index === -1) return true;
    queue.splice(index, 1);
    return writeQueue(queue);
  });
}

export function discardQueuedDecisions(listingId: number, before?: number): Promise<void> {
  return withQueueLock(() => {
    const queue = readQueue();
    const remaining = queue.filter(
      (entry) => !(entry.id === listingId && (before === undefined || entry.at <= before)),
    );
    if (remaining.length !== queue.length) writeQueue(remaining);
  });
}

interface FlushCounts {
  sent: number;
  rejected: number;
  stale: number;
}

function queueNeedsEpochConfirmation(queue: QueuedDecision[], databaseEpoch: string): boolean {
  if (!databaseEpoch) return false;
  return queue.some((item) => {
    const itemEpoch = queuedDecisionEpoch(item);
    return Boolean(itemEpoch && itemEpoch !== databaseEpoch);
  });
}

async function confirmQueueEpoch(queue: QueuedDecision[], databaseEpoch: string): Promise<boolean> {
  if (epochHandoffBlocked) return false;
  if (!queueNeedsEpochConfirmation(queue, databaseEpoch)) return true;
  let confirmed: SessionInfo | null = null;
  try {
    confirmed = await refreshSession();
  } catch {
    return false;
  }
  return confirmed !== null && confirmed.database_epoch === databaseEpoch;
}

async function drainOne(
  item: QueuedDecision,
  currentEpoch: string,
  databaseEpoch: string,
): Promise<QueueOutcome> {
  if (!item.epoch && currentEpoch !== databaseEpoch) return 'stale';
  return sendQueuedDecision(item, currentEpoch);
}

async function drainQueue(databaseEpoch: string): Promise<FlushCounts> {
  const counts: FlushCounts = { sent: 0, rejected: 0, stale: 0 };
  if (!(await confirmQueueEpoch(readQueue(), databaseEpoch))) return counts;
  let queue = readQueue();
  while (queue.length > 0) {
    const item = queue[0];
    const currentEpoch = getDatabaseEpoch() || databaseEpoch;
    const result = await drainOne(item, currentEpoch, databaseEpoch);
    if (result === 'retry') break;
    if (result === 'sent') counts.sent += 1;
    else if (result === 'rejected') counts.rejected += 1;
    else if (result === 'stale') counts.stale += 1;
    if (!(await removeQueuedDecision(item))) break;
    queue = readQueue();
  }
  return counts;
}

function announceFlushResult(
  counts: FlushCounts,
  showToast: ToastContextValue['showToast'],
): void {
  const parts: string[] = [];
  if (counts.sent > 0) parts.push(`${counts.sent} decisão(ões) enviada(s)`);
  if (counts.rejected > 0) parts.push(`${counts.rejected} decisão(ões) não puderam ser salvas`);
  if (counts.stale > 0) {
    parts.push(`${counts.stale} decisão(ões) descartada(s) após restauração do banco`);
  }
  if (parts.length > 0) showToast(parts.join(' · '), { tone: 'offline' });
}

interface OfflineContextValue {
  online: boolean;
  enqueue: Callback<[number, Exclude<Decision, 'seen'>], Promise<boolean>>;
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
  const csrf = session?.configured ? session.csrf : '';
  const databaseEpoch = session?.database_epoch ?? '';
  const csrfRef = useRef(csrf);
  useEffect(() => {
    csrfRef.current = csrf;
  }, [csrf]);
  const flushing = useRef(false);
  const { showToast } = useToast();

  const flush = useCallback(async () => {
    if (epochHandoffBlocked || flushing.current || !navigator.onLine || !csrfRef.current) return;
    flushing.current = true;
    let counts: FlushCounts;
    try {
      counts = await drainQueue(databaseEpoch);
    } finally {
      flushing.current = false;
    }
    if (counts.sent > 0 || counts.rejected > 0 || counts.stale > 0) {
      window.dispatchEvent(new Event('imovel:queue-flushed'));
    }
    announceFlushResult(counts, showToast);
  }, [databaseEpoch, showToast]);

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

  const enqueue = useCallback(
    (id: number, decision: Exclude<Decision, 'seen'>): Promise<boolean> => {
      const entry: QueuedDecision = {
        id,
        decision,
        at: Date.now(),
        ...(databaseEpoch ? { epoch: databaseEpoch } : {}),
      };
      return withQueueLock(() => {
        const queue = readQueue();
        queue.push(entry);
        return writeQueue(queue);
      });
    },
    [databaseEpoch],
  );

  const value = useMemo(() => ({ online, enqueue }), [online, enqueue]);
  return <OfflineContext.Provider value={value}>{children}</OfflineContext.Provider>;
}
