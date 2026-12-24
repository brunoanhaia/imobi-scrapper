import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type Dispatch,
  type FormEvent,
  type SetStateAction,
} from 'react';
import { api, ApiError } from '../api';
import {
  LISTING_MUTATED_EVENT,
  mutatedListingId,
  notifyListingMutated,
  runListingMutation,
} from '../mutations';
import { discardQueuedDecisions, useOfflineQueue, useToast } from '../state';
import type { DetailResponse, TriageDecision, TriageInfo, TriageResponse } from '../types';
import type { Callback } from '../callbacks';

function mergeBaseRefresh(previous: DetailResponse, fresh: DetailResponse): DetailResponse {
  return {
    ...fresh,
    photos: previous.photos,
    detail: previous.detail,
    description: previous.description,
    merge_search: previous.merge_search,
    merge_targets: previous.merge_targets,
  };
}

export function useDetailData(listingId: number) {
  const active = useRef<boolean | null>(null);
  const loadedRef = useRef(false);
  const baseRequest = useRef(0);
  const extraRequest = useRef(0);
  const [data, setData] = useState<DetailResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [enriched, setEnriched] = useState(false);
  const [extraFailed, setExtraFailed] = useState(false);
  const [notes, setNotes] = useState('');
  const [mergeInput, setMergeInput] = useState('');
  const [mergeTargetId, setMergeTargetId] = useState('');
  const isActive = useCallback(() => active.current === true, []);

  useLayoutEffect(() => {
    active.current = true;
    return () => {
      active.current = false;
    };
  }, []);

  const refreshExtra = useCallback(
    async (search: string) => {
      if (!isActive()) return;
      const request = ++extraRequest.current;
      setExtraFailed(false);
      try {
        const params = search.trim() ? `?buscar=${encodeURIComponent(search.trim())}` : '';
        const extra = await api<DetailResponse>(`/api/listings/${listingId}/extra${params}`);
        if (!isActive() || request !== extraRequest.current || extra.listing.id !== listingId) {
          return;
        }
        setData((prev) => (prev ? { ...extra, triage: prev.triage } : prev));
        setEnriched(true);
        setMergeTargetId('');
      } catch {
        if (isActive() && request === extraRequest.current) setExtraFailed(true);
      }
    },
    [isActive, listingId],
  );

  const reloadBase = useCallback(async () => {
    const request = ++baseRequest.current;
    try {
      const fresh = await api<DetailResponse>(`/api/listings/${listingId}`);
      if (!isActive() || request !== baseRequest.current) return;
      if (!loadedRef.current) {
        loadedRef.current = true;
        setData(fresh);
        setEnriched((previous) => previous || fresh.enriched);
        setNotes(fresh.triage.notes ?? '');
        setError(null);
        setLoading(false);
        void refreshExtra('');
        return;
      }
      setData((previous) => (previous ? mergeBaseRefresh(previous, fresh) : fresh));
      setEnriched((previous) => previous || fresh.enriched);
      setError(null);
      setLoading(false);
    } catch (err) {
      if (!isActive() || request !== baseRequest.current) return;
      if (!loadedRef.current) {
        setError(err instanceof ApiError ? err.message : 'Não foi possível carregar o imóvel.');
        setLoading(false);
      }
    }
  }, [isActive, listingId, refreshExtra]);

  useEffect(() => {
    let cancelled = false;
    const request = ++baseRequest.current;
    api<DetailResponse>(`/api/listings/${listingId}`)
      .then((base) => {
        if (cancelled || request !== baseRequest.current) return;
        loadedRef.current = true;
        setData(base);
        setEnriched((previous) => previous || base.enriched);
        setNotes(base.triage.notes ?? '');
        setError(null);
        setLoading(false);
        void refreshExtra('');
      })
      .catch((err: unknown) => {
        if (cancelled || request !== baseRequest.current) return;
        setError(err instanceof ApiError ? err.message : 'Não foi possível carregar o imóvel.');
        setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [listingId, refreshExtra]);

  useEffect(() => {
    const onMutated = (event: Event) => {
      const mutated = mutatedListingId(event);
      if (mutated !== null && mutated !== listingId) return;
      void reloadBase();
    };
    const onFlushed = () => {
      void reloadBase();
    };
    window.addEventListener(LISTING_MUTATED_EVENT, onMutated);
    window.addEventListener('imovel:queue-flushed', onFlushed);
    return () => {
      window.removeEventListener(LISTING_MUTATED_EVENT, onMutated);
      window.removeEventListener('imovel:queue-flushed', onFlushed);
    };
  }, [listingId, reloadBase]);

  const updateTriage = useCallback(
    (patch: Partial<TriageInfo>) => {
      setData((prev) => (prev ? { ...prev, triage: { ...prev.triage, ...patch } } : prev));
    },
    [setData],
  );

  return {
    isActive,
    data,
    setData,
    loading,
    error,
    enriched,
    extraFailed,
    notes,
    setNotes,
    mergeInput,
    setMergeInput,
    mergeTargetId,
    setMergeTargetId,
    refreshExtra,
    updateTriage,
  };
}

export function useTriageActions(
  listingId: number,
  setData: Dispatch<SetStateAction<DetailResponse | null>>,
  updateTriage: Callback<[Partial<TriageInfo>]>,
  isActive: () => boolean,
) {
  const { showToast } = useToast();
  const { enqueue } = useOfflineQueue();
  const [busy, setBusy] = useState(false);
  const pending = useRef(0);

  const adjustBusy = useCallback(
    (delta: number) => {
      pending.current = Math.max(0, pending.current + delta);
      if (isActive()) setBusy(pending.current > 0);
    },
    [isActive],
  );

  const undoDecision = useCallback(async () => {
    adjustBusy(1);
    try {
      await runListingMutation(listingId, async () => {
        const startedAt = Date.now();
        await api<TriageResponse>(`/api/listings/${listingId}/undo`, {
          method: 'POST',
          json: {},
        });
        await discardQueuedDecisions(listingId, startedAt);
        notifyListingMutated(listingId);
        if (!isActive()) return;
        const fresh = await api<DetailResponse>(`/api/listings/${listingId}`);
        if (!isActive()) return;
        setData((prev) => (prev ? { ...prev, triage: fresh.triage } : fresh));
      });
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Não foi possível desfazer.');
    } finally {
      adjustBusy(-1);
    }
  }, [adjustBusy, isActive, listingId, setData, showToast]);

  const handleDecideError = async (err: unknown, decision: TriageDecision) => {
    if (err instanceof ApiError && (err.status === 0 || err.status >= 500)) {
      const saved = await enqueue(listingId, decision);
      if (saved && isActive()) updateTriage({ seen: true, interested: decision });
      showToast(
        saved
          ? 'Sem conexão — decisão guardada, envio quando voltar'
          : 'Sem conexão — não foi possível guardar a decisão.',
        { tone: 'offline' },
      );
      return;
    }
    showToast(err instanceof ApiError ? err.message : 'Não deu para salvar.');
  };

  const decide = async (decision: TriageDecision) => {
    adjustBusy(1);
    try {
      let startedAt = Date.now();
      const response = await runListingMutation(listingId, async () => {
        startedAt = Date.now();
        const result = await api<TriageResponse & { triage: TriageInfo }>(
          `/api/listings/${listingId}/triage`,
          { method: 'POST', json: { decision } },
        );
        await discardQueuedDecisions(listingId, startedAt);
        return result;
      });
      notifyListingMutated(listingId);
      if (!isActive()) return;
      updateTriage(response.triage);
      showToast(`${response.label ?? decision} salvo`, { undo: () => undoDecision() });
    } catch (err) {
      await handleDecideError(err, decision);
    } finally {
      adjustBusy(-1);
    }
  };

  return { busy, decide, undoDecision };
}

export function useNoteForm(
  listingId: number,
  notes: string,
  updateTriage: Callback<[Partial<TriageInfo>]>,
  isActive: () => boolean,
) {
  const { showToast } = useToast();
  const [savingNotes, setSavingNotes] = useState(false);

  const saveNotes = async () => {
    setSavingNotes(true);
    try {
      await runListingMutation(listingId, async () => {
        const response = await api<{ notes: string | null }>(
          `/api/listings/${listingId}/notes`,
          { method: 'PUT', json: { notes } },
        );
        notifyListingMutated(listingId);
        if (!isActive()) return;
        updateTriage({ notes: response.notes });
        showToast('Nota salva');
      });
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Não foi possível salvar a nota.');
    } finally {
      if (isActive()) setSavingNotes(false);
    }
  };

  return { savingNotes, saveNotes };
}

export function useGroupActions(
  listingId: number,
  refreshExtra: Callback<[string], Promise<void>>,
  mergeInput: string,
  mergeTargetId: string,
  setMergeTargetId: Callback<[string]>,
) {
  const { showToast } = useToast();

  const runGroupAction = async (path: string, body: Record<string, unknown> = {}) => {
    try {
      await api(`/api/listings/${listingId}/${path}`, { method: 'POST', json: body });
      notifyListingMutated(listingId);
      await refreshExtra('');
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Não foi possível atualizar o grupo.');
    }
  };

  const submitMergeSearch = (event: FormEvent) => {
    event.preventDefault();
    void refreshExtra(mergeInput);
  };

  const submitMerge = (event: FormEvent) => {
    event.preventDefault();
    if (!mergeTargetId) return;
    void runGroupAction('merge', { target_id: Number(mergeTargetId) });
  };

  return {
    split: () => {
      void runGroupAction('split');
    },
    reset: () => {
      void runGroupAction('group/reset');
    },
    submitMergeSearch,
    submitMerge,
    selectTarget: (value: string) => {
      setMergeTargetId(value);
    },
  };
}
