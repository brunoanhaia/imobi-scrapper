import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type FormEvent,
} from 'react';
import { api, ApiError } from '../api';
import { runListingMutation } from '../mutations';
import { discardQueuedDecisions, useToast } from '../state';
import type { DetailResponse, TriageDecision, TriageInfo, TriageResponse } from '../types';

export function useDetailData(listingId: number) {
  const active = useRef<boolean | null>(null);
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
      // eslint-disable-next-line react-hooks/exhaustive-deps -- cleanup invalidates in-flight requests
      extraRequest.current++;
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

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    setEnriched(false);
    api<DetailResponse>(`/api/listings/${listingId}`)
      .then((base) => {
        if (cancelled) return;
        setData(base);
        setNotes(base.triage.notes ?? '');
        setLoading(false);
        void refreshExtra('');
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        setError(err instanceof ApiError ? err.message : 'Não foi possível carregar o imóvel.');
        setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [listingId, refreshExtra]);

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
  // eslint-disable-next-line no-unused-vars
  setData: (updater: (prev: DetailResponse | null) => DetailResponse | null) => void,
  // eslint-disable-next-line no-unused-vars
  updateTriage: (patch: Partial<TriageInfo>) => void,
  isActive: () => boolean,
) {
  const { showToast } = useToast();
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
        discardQueuedDecisions(listingId, startedAt);
        if (!isActive()) return;
        const fresh = await api<DetailResponse>(`/api/listings/${listingId}`);
        if (!isActive()) return;
        setData((prev) => (prev ? { ...prev, triage: fresh.triage } : fresh));
      });
    } catch (err) {
      if (!isActive()) return;
      showToast(err instanceof ApiError ? err.message : 'Não foi possível desfazer.');
    } finally {
      adjustBusy(-1);
    }
  }, [adjustBusy, isActive, listingId, setData, showToast]);

  const decide = async (decision: TriageDecision) => {
    adjustBusy(1);
    try {
      let startedAt = Date.now();
      const response = await runListingMutation(listingId, () => {
        startedAt = Date.now();
        return api<TriageResponse & { triage: TriageInfo }>(
          `/api/listings/${listingId}/triage`,
          { method: 'POST', json: { decision } },
        );
      });
      discardQueuedDecisions(listingId, startedAt);
      if (!isActive()) return;
      updateTriage(response.triage);
      showToast(`${response.label ?? decision} salvo`, { undo: () => undoDecision() });
    } catch (err) {
      if (!isActive()) return;
      showToast(err instanceof ApiError ? err.message : 'Não deu para salvar.');
    } finally {
      adjustBusy(-1);
    }
  };

  return { busy, decide, undoDecision };
}

export function useNoteForm(
  listingId: number,
  notes: string,
  // eslint-disable-next-line no-unused-vars
  updateTriage: (patch: Partial<TriageInfo>) => void,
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
        if (!isActive()) return;
        updateTriage({ notes: response.notes });
        showToast('Nota salva');
      });
    } catch (err) {
      if (!isActive()) return;
      showToast(err instanceof ApiError ? err.message : 'Não foi possível salvar a nota.');
    } finally {
      if (isActive()) setSavingNotes(false);
    }
  };

  return { savingNotes, saveNotes };
}

export function useGroupActions(
  listingId: number,
  isActive: () => boolean,
  // eslint-disable-next-line no-unused-vars
  refreshExtra: (search: string) => Promise<void>,
  mergeInput: string,
  mergeTargetId: string,
  // eslint-disable-next-line no-unused-vars
  setMergeTargetId: (value: string) => void,
) {
  const { showToast } = useToast();

  const runGroupAction = async (path: string, body: Record<string, unknown> = {}) => {
    try {
      await api(`/api/listings/${listingId}/${path}`, { method: 'POST', json: body });
      await refreshExtra('');
    } catch (err) {
      if (!isActive()) return;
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
