import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type Dispatch,
  type SetStateAction,
} from 'react';
import { api, ApiError } from '../api';
import { notifyListingMutated, runListingMutation } from '../mutations';
import { discardQueuedDecisions, useOfflineQueue, useToast } from '../state';
import type {
  BulkPreview,
  Card,
  FiltersPayload,
  ListMode,
  ListResponse,
  SortKey,
  TriageDecision,
  TriageResponse,
} from '../types';
import { applyDecisionUpdate, type BulkNotice } from './listHelpers';
import type { Callback } from '../callbacks';

function nextPageParams(
  current: ListResponse,
  searchParams: URLSearchParams,
  mode: ListMode,
  sort: SortKey,
): URLSearchParams {
  const params = new URLSearchParams(current.applied_default ? current.query : searchParams);
  params.set('mode', mode);
  params.set('sort', sort);
  params.set('cursor', current.next_cursor ?? '');
  params.set('partial', '1');
  return params;
}

function mergeCardsPage(previous: ListResponse, response: ListResponse): ListResponse {
  const known = new Set(previous.cards.map((card) => card.id));
  const extra = response.cards.filter((card) => !known.has(card.id));
  return {
    ...previous,
    cards: [...previous.cards, ...extra],
    has_next: response.has_next,
    next_cursor: response.next_cursor,
    total: previous.total,
  };
}

function nextPagePath(
  data: ListResponse | null,
  canPaginate: boolean,
  activeKeyMatches: boolean,
  loadingMore: boolean,
  searchParams: URLSearchParams,
  mode: ListMode,
  sort: SortKey,
): string | null {
  if (!data || !canPaginate || !activeKeyMatches || loadingMore) return null;
  if (!data.next_cursor || !data.has_next) return null;
  const params = nextPageParams(data, searchParams, mode, sort);
  return `/api/listings?${params.toString()}`;
}

export function useListings(
  mode: ListMode,
  searchParams: URLSearchParams,
  sort: SortKey,
  reloadTick: number,
  setHealthBanner: Callback<[string]>,
) {
  const searchString = searchParams.toString();
  const queryKey = `${mode}|${searchString}|${sort}`;
  const requestKey = `${queryKey}#${reloadTick}`;
  const [data, setData] = useState<ListResponse | null>(null);
  const [loadedKey, setLoadedKey] = useState<string | null>(null);
  const [dataKey, setDataKey] = useState<string | null>(null);
  const [errorState, setErrorState] = useState<{ key: string; message: string } | null>(null);
  const [moreFailedKey, setMoreFailedKey] = useState<string | null>(null);
  const [loadingMoreRequest, setLoadingMoreRequest] = useState<number | null>(null);
  const generation = useRef(0);
  const activeRequestKey = useRef(requestKey);
  const loading = loadedKey !== requestKey;
  const error = errorState?.key === requestKey ? errorState.message : null;
  const moreFailed = moreFailedKey === requestKey;
  const loadingMore = loadingMoreRequest !== null;
  const canPaginate = dataKey === requestKey && !loading && !error;

  useEffect(() => {
    let cancelled = false;
    const request = ++generation.current;
    activeRequestKey.current = requestKey;
    const params = new URLSearchParams(searchString);
    params.set('mode', mode);
    if (mode !== 'novos' || searchString) params.set('sort', sort);
    api<ListResponse>(`/api/listings?${params.toString()}`)
      .then((response) => {
        if (cancelled || request !== generation.current) return;
        setLoadedKey(requestKey);
        setDataKey(requestKey);
        setErrorState(null);
        setData(response);
        setHealthBanner(response.health_banner);
      })
      .catch((err: unknown) => {
        if (cancelled || request !== generation.current) return;
        setLoadedKey(requestKey);
        setErrorState({
          key: requestKey,
          message: err instanceof ApiError ? err.message : 'Não foi possível carregar os imóveis.',
        });
      });
    return () => {
      cancelled = true;
    };
  }, [mode, searchString, sort, requestKey, setHealthBanner]);

  const loadMore = useCallback(async () => {
    const path = nextPagePath(
      data,
      canPaginate,
      activeRequestKey.current === requestKey,
      loadingMore,
      searchParams,
      mode,
      sort,
    );
    if (!path) return;
    const request = generation.current;
    setLoadingMoreRequest(request);
    setMoreFailedKey(null);
    try {
      const response = await api<ListResponse>(path);
      if (request !== generation.current) return;
      setData((prev) => (prev ? mergeCardsPage(prev, response) : prev));
    } catch {
      if (request === generation.current) setMoreFailedKey(requestKey);
    } finally {
      setLoadingMoreRequest((current) => (current === request ? null : current));
    }
  }, [canPaginate, data, loadingMore, mode, requestKey, searchParams, sort]);

  return {
    data,
    setData,
    loading,
    loadingMore,
    error,
    moreFailed,
    canPaginate,
    loadMore,
  };
}

interface BulkApplyResult {
  applied: number;
  batch_id: string;
  decision_label: string;
  decision: BulkPreview['decision'];
}

interface BulkConflict {
  preview: BulkPreview;
  error: string;
}

function isFiltersPayload(value: unknown): value is FiltersPayload {
  if (!value || typeof value !== 'object') return false;
  const candidate = value as Partial<FiltersPayload>;
  return (
    Array.isArray(candidate.neighborhoods) &&
    typeof candidate.is_empty === 'boolean' &&
    typeof candidate.new_only === 'boolean' &&
    typeof candidate.has_drop === 'boolean' &&
    typeof candidate.complete_only === 'boolean'
  );
}

function parseBulkConflict(err: unknown, current: BulkPreview): BulkConflict | null {
  if (!(err instanceof ApiError) || !err.body || typeof err.body !== 'object') return null;
  const body = err.body as Partial<BulkPreview> & { error?: string };
  const filters = body.filters;
  if (!body.token || !body.decision || !isFiltersPayload(filters)) return null;
  const message = body.error ?? err.message;
  const preview: BulkPreview = {
    ...current,
    ...body,
    filters,
    count: body.count ?? 0,
    decision: body.decision,
    error: body.error ?? err.message,
    limit: body.limit ?? current.limit,
    token: body.token,
  };
  return { error: message, preview };
}

export function useBulkActions(
  data: ListResponse | null,
  setReloadTick: Dispatch<SetStateAction<number>>,
  showToast: Callback<[string]>,
) {
  const [bulkPreview, setBulkPreview] = useState<BulkPreview | null>(null);
  const [bulkError, setBulkError] = useState<string | null>(null);
  const [bulkBusy, setBulkBusy] = useState(false);
  const [notice, setNotice] = useState<BulkNotice | null>(null);

  const openBulkPreview = async (decision: BulkPreview['decision']) => {
    if (!data) return;
    setBulkError(null);
    setBulkBusy(true);
    try {
      const preview = await api<BulkPreview>('/api/bulk/preview', {
        method: 'POST',
        json: { q: data.query, decision },
      });
      setBulkPreview(preview);
    } catch (err) {
      setBulkError(err instanceof ApiError ? err.message : 'Não foi possível pré-visualizar.');
    } finally {
      setBulkBusy(false);
    }
  };

  const confirmBulk = async () => {
    if (!bulkPreview || !data) return;
    setBulkBusy(true);
    setBulkError(null);
    try {
      const result = await api<BulkApplyResult>('/api/bulk/apply', {
        method: 'POST',
        json: { q: bulkPreview.q, token: bulkPreview.token, decision: bulkPreview.decision },
      });
      setBulkPreview(null);
      const noun = result.applied === 1 ? 'imóvel' : 'imóveis';
      setNotice({
        kind: 'applied',
        text: `Ação em lote (${result.decision_label}) aplicada a ${result.applied} ${noun}.`,
        batchId: result.batch_id,
      });
      setReloadTick((tick) => tick + 1);
    } catch (err) {
      const conflict = parseBulkConflict(err, bulkPreview);
      if (conflict) {
        setBulkPreview(conflict.preview);
        setBulkError(conflict.error);
      } else {
        if (err instanceof ApiError && err.status === 409) setBulkPreview(null);
        const message =
          err instanceof ApiError ? err.message : 'Não foi possível aplicar a ação em lote.';
        setBulkError(message);
      }
    } finally {
      setBulkBusy(false);
    }
  };

  const undoBulk = async (batchId: string) => {
    try {
      const result = await api<{ reverted: number }>(`/api/bulk/${batchId}/undo`, {
        method: 'POST',
        json: {},
      });
      const noun = result.reverted === 1 ? 'imóvel' : 'imóveis';
      setNotice({ kind: 'undone', text: `Lote desfeito em ${result.reverted} ${noun}.` });
      setReloadTick((tick) => tick + 1);
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Não foi possível desfazer o lote.');
    }
  };

  return {
    bulkPreview,
    bulkError,
    bulkBusy,
    notice,
    setBulkPreview,
    setBulkError,
    clearNotice: () => {
      setNotice(null);
    },
    openBulkPreview,
    confirmBulk,
    undoBulk,
  };
}

export function useListActions(
  mode: ListMode,
  setData: Dispatch<SetStateAction<ListResponse | null>>,
  localOrigin?: string,
) {
  const { enqueue } = useOfflineQueue();
  const { showToast } = useToast();
  const [busyIds, setBusyIds] = useState<Set<number>>(new Set());

  const undo = useCallback(
    async (listingId: number) => {
      try {
        let startedAt = Date.now();
        await runListingMutation(listingId, async () => {
          startedAt = Date.now();
          await api<TriageResponse>(`/api/listings/${listingId}/undo`, {
            method: 'POST',
            json: {},
          });
          await discardQueuedDecisions(listingId, startedAt);
        });
        notifyListingMutated(listingId);
      } catch (err) {
        showToast(err instanceof ApiError ? err.message : 'Não foi possível desfazer.');
      }
    },
    [showToast],
  );

  const decide = async (card: Card, decision: TriageDecision) => {
    const update = (updated: Card) => {
      setData((prev) => applyDecisionUpdate(prev, card.id, updated, mode));
    };
    setBusyIds((prev) => new Set(prev).add(card.id));
    try {
      let startedAt = Date.now();
      const response = await runListingMutation(card.id, async () => {
        startedAt = Date.now();
        const result = await api<TriageResponse>(`/api/listings/${card.id}/triage`, {
          method: 'POST',
          json: { decision },
        });
        await discardQueuedDecisions(card.id, startedAt);
        return result;
      });
      notifyListingMutated(card.id, localOrigin);
      update(response.card);
      showToast(`${response.label ?? decision} salvo`, { undo: () => undo(card.id) });
    } catch (err) {
      if (err instanceof ApiError && (err.status === 0 || err.status >= 500)) {
        if (await enqueue(card.id, decision)) {
          update({ ...card, seen: true, interested: decision });
          showToast('Sem conexão — decisão guardada, envio quando voltar', { tone: 'offline' });
        } else {
          showToast('Sem conexão — não foi possível guardar a decisão.', { tone: 'offline' });
        }
      } else {
        const message = err instanceof ApiError ? err.message : 'Não deu para salvar.';
        showToast(`Não deu para salvar: ${message}`);
      }
    } finally {
      setBusyIds((prev) => {
        const next = new Set(prev);
        next.delete(card.id);
        return next;
      });
    }
  };

  return { busyIds, decide, undo };
}
