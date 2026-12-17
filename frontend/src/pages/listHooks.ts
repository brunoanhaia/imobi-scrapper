import { useCallback, useEffect, useRef, useState } from 'react';
import { api, ApiError } from '../api';
import { runListingMutation } from '../mutations';
import { discardQueuedDecisions, useOfflineQueue, useToast } from '../state';
import type {
  BulkPreview,
  Card,
  ListMode,
  ListResponse,
  SortKey,
  TriageDecision,
  TriageResponse,
} from '../types';
import { applyDecisionUpdate, type BulkNotice } from './listHelpers';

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

export function useListings(
  mode: ListMode,
  searchParams: URLSearchParams,
  sort: SortKey,
  reloadTick: number,
  // eslint-disable-next-line no-unused-vars
  setHealthBanner: (value: string) => void,
) {
  const searchString = searchParams.toString();
  const queryKey = `${mode}|${searchString}|${sort}`;
  const [data, setData] = useState<ListResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [moreFailed, setMoreFailed] = useState(false);
  const generation = useRef(0);
  const dataRef = useRef<ListResponse | null>(null);
  const loadedQuery = useRef<string | null>(null);
  const loadingMoreRef = useRef(false);
  dataRef.current = loadedQuery.current === queryKey ? data : null;
  const currentQuery = useRef(queryKey);
  useEffect(() => {
    if (currentQuery.current !== queryKey) {
      currentQuery.current = queryKey;
      loadedQuery.current = null;
      dataRef.current = null;
    }
    const request = ++generation.current;
    loadingMoreRef.current = false;
    setLoadingMore(false);
    setMoreFailed(false);
    const params = new URLSearchParams(searchString);
    params.set('mode', mode);
    if (mode !== 'novos' || searchString) params.set('sort', sort);
    setLoading(true);
    setError(null);
    api<ListResponse>(`/api/listings?${params.toString()}`)
      .then((response) => {
        if (request !== generation.current) return;
        loadedQuery.current = queryKey;
        dataRef.current = response;
        setData(response);
        setHealthBanner(response.health_banner);
      })
      .catch((err: unknown) => {
        if (request !== generation.current) return;
        setError(err instanceof ApiError ? err.message : 'Não foi possível carregar os imóveis.');
      })
      .finally(() => {
        if (request === generation.current) setLoading(false);
      });
    return () => {
      // eslint-disable-next-line react-hooks/exhaustive-deps -- cleanup invalidates in-flight requests
      generation.current++;
    };
  }, [mode, searchString, sort, queryKey, reloadTick, setHealthBanner]);

  const loadMore = useCallback(async () => {
    const current = dataRef.current;
    if (!current) return;
    if (currentQuery.current !== queryKey) return;
    if (!current.next_cursor || !current.has_next || loadingMoreRef.current) return;
    const request = generation.current;
    setMoreFailed(false);
    loadingMoreRef.current = true;
    setLoadingMore(true);
    try {
      const params = nextPageParams(current, searchParams, mode, sort);
      const response = await api<ListResponse>(`/api/listings?${params.toString()}`);
      if (request !== generation.current) return;
      setData((prev) => {
        if (!prev) return prev;
        const known = new Set(prev.cards.map((card) => card.id));
        const extra = response.cards.filter((card) => !known.has(card.id));
        return {
          ...prev,
          cards: [...prev.cards, ...extra],
          has_next: response.has_next,
          next_cursor: response.next_cursor,
          total: prev.total,
        };
      });
    } catch {
      if (request === generation.current) setMoreFailed(true);
    } finally {
      if (request === generation.current) {
        loadingMoreRef.current = false;
        setLoadingMore(false);
      }
    }
  }, [mode, searchParams, sort, queryKey]);

  return {
    data,
    setData,
    dataRef,
    loading,
    loadingMore,
    error,
    moreFailed,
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

function parseBulkConflict(err: unknown, current: BulkPreview): BulkConflict | null {
  if (!(err instanceof ApiError) || !err.body || typeof err.body !== 'object') return null;
  const body = err.body as Partial<BulkPreview> & { error?: string };
  if (!body.token || !body.decision) return null;
  const message = body.error ?? err.message;
  const preview: BulkPreview = {
    ...current,
    ...body,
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
  // eslint-disable-next-line no-unused-vars
  setReloadTick: (updater: (tick: number) => number) => void,
  // eslint-disable-next-line no-unused-vars
  showToast: (message: string) => void,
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
        json: { q: data.query, token: bulkPreview.token, decision: bulkPreview.decision },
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
  // eslint-disable-next-line no-unused-vars
  setData: (updater: (prev: ListResponse | null) => ListResponse | null) => void,
  reload: () => void,
) {
  const { enqueue } = useOfflineQueue();
  const { showToast } = useToast();
  const [busyIds, setBusyIds] = useState<Set<number>>(new Set());

  const undo = useCallback(
    async (listingId: number) => {
      try {
        let startedAt = Date.now();
        await runListingMutation(listingId, () => {
          startedAt = Date.now();
          return api<TriageResponse>(`/api/listings/${listingId}/undo`, {
            method: 'POST',
            json: {},
          });
        });
        discardQueuedDecisions(listingId, startedAt);
        reload();
      } catch (err) {
        showToast(err instanceof ApiError ? err.message : 'Não foi possível desfazer.');
      }
    },
    [reload, showToast],
  );

  const decide = async (card: Card, decision: TriageDecision) => {
    const update = (updated: Card) => {
      setData((prev) => applyDecisionUpdate(prev, card.id, updated, mode));
    };
    setBusyIds((prev) => new Set(prev).add(card.id));
    try {
      let startedAt = Date.now();
      const response = await runListingMutation(card.id, () => {
        startedAt = Date.now();
        return api<TriageResponse>(`/api/listings/${card.id}/triage`, {
          method: 'POST',
          json: { decision },
        });
      });
      discardQueuedDecisions(card.id, startedAt);
      update(response.card);
      showToast(`${response.label ?? decision} salvo`, { undo: () => undo(card.id) });
    } catch (err) {
      if (err instanceof ApiError && (err.status === 0 || err.status >= 500)) {
        if (enqueue(card.id, decision)) {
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
