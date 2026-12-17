import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useLocation, useNavigate, useSearchParams } from 'react-router-dom';
import { api, ApiError } from '../api';
import { ListingCard } from '../components/Card';
import { Filters } from '../components/Filters';
import { Icon } from '../components/Icon';
import { useLayoutContext } from '../components/Layout';
import { useOfflineQueue, useToast } from '../state';
import type {
  BulkPreview,
  Card,
  Decision,
  ListMode,
  ListResponse,
  SortKey,
  TriageResponse,
} from '../types';

const TITLES: Record<ListMode, string> = {
  novos: 'Novos',
  yes: 'Interessados',
  maybe: 'Talvez',
  no: 'Descartados',
};

const SCOPES: Record<ListMode, string> = {
  novos: 'novos',
  yes: 'yes',
  maybe: 'maybe',
  no: 'no',
};

const DEFAULT_SORT: Record<ListMode, SortKey> = {
  novos: 'recent',
  yes: 'price',
  maybe: 'price',
  no: 'recent',
};

interface BulkNotice {
  kind: 'applied' | 'undone';
  text: string;
  batchId?: string;
}

function belongsToMode(card: Card, mode: ListMode): boolean {
  if (mode === 'novos') return !card.seen && card.is_active;
  if (mode === 'yes' || mode === 'maybe') return card.interested === mode;
  return card.interested === 'no' && card.is_active;
}

export function ListPage({ mode }: { mode: ListMode }) {
  const [searchParams] = useSearchParams();
  const location = useLocation();
  const navigate = useNavigate();
  const { setHealthBanner } = useLayoutContext();
  const { enqueue } = useOfflineQueue();
  const { showToast } = useToast();
  const path = location.pathname;
  const title = TITLES[mode];
  const defaultSort = DEFAULT_SORT[mode];
  const requestedSort = searchParams.get('sort');
  const sort: SortKey =
    requestedSort === 'recent' || requestedSort === 'price' || requestedSort === 'ppm2'
      ? requestedSort
      : defaultSort;

  const [data, setData] = useState<ListResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busyIds, setBusyIds] = useState<Set<number>>(new Set());
  const [bulkPreview, setBulkPreview] = useState<BulkPreview | null>(null);
  const [bulkError, setBulkError] = useState<string | null>(null);
  const [bulkBusy, setBulkBusy] = useState(false);
  const [notice, setNotice] = useState<BulkNotice | null>(null);
  const [reloadTick, setReloadTick] = useState(0);
  const sentinelRef = useRef<HTMLDivElement | null>(null);
  const generation = useRef(0);
  const [moreFailed, setMoreFailed] = useState(false);
  const loadingMoreRef = useRef(false);
  const dataRef = useRef<ListResponse | null>(null);
  dataRef.current = data;

  useEffect(() => {
    return () => setHealthBanner('');
  }, [setHealthBanner]);

  useEffect(() => {
    const onFlushed = () => setReloadTick((tick) => tick + 1);
    window.addEventListener('imovel:queue-flushed', onFlushed);
    return () => window.removeEventListener('imovel:queue-flushed', onFlushed);
  }, []);

  const filterParams = useCallback(() => {
    const params = new URLSearchParams(searchParams);
    if (dataRef.current?.applied_default && params.toString() === '') {
      return new URLSearchParams(dataRef.current.query);
    }
    return params;
  }, [searchParams]);

  const searchString = searchParams.toString();
  useEffect(() => {
    const request = ++generation.current;
    loadingMoreRef.current = false;
    setLoadingMore(false);
    setMoreFailed(false);
    const params = new URLSearchParams(searchParams);
    params.set('mode', mode);
    if (mode !== 'novos' || searchString) params.set('sort', sort);
    setLoading(true);
    setError(null);
    setBulkPreview(null);
    setBulkError(null);
    api<ListResponse>(`/api/listings?${params.toString()}`)
      .then((response) => {
        if (request !== generation.current) return;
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
      generation.current++;
    };
    // sort derives from searchParams; reloadTick forces a refresh after bulk/undo/queue flush.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mode, searchString, sort, reloadTick, setHealthBanner]);

  const refreshOptions = useCallback(() => {
    setReloadTick((tick) => tick + 1);
  }, []);

  const loadMore = useCallback(async () => {
    const current = dataRef.current;
    if (!current || !current.has_next || !current.next_cursor || loadingMoreRef.current) return;
    const request = generation.current;
    setMoreFailed(false);
    loadingMoreRef.current = true;
    setLoadingMore(true);
    try {
      const params = new URLSearchParams(current.applied_default ? current.query : searchParams);
      params.set('mode', mode);
      params.set('sort', sort);
      params.set('cursor', current.next_cursor);
      params.set('partial', '1');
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
  }, [mode, searchParams, sort]);

  useEffect(() => {
    const node = sentinelRef.current;
    if (!node || !data?.has_next || loading || moreFailed || loadingMore) return;
    const request = generation.current;
    const observer = new IntersectionObserver(
      (entries) => {
        if (request === generation.current && entries.some((entry) => entry.isIntersecting)) {
          loadMore().catch(() => undefined);
        }
      },
      { rootMargin: '400px' },
    );
    observer.observe(node);
    return () => observer.disconnect();
  }, [data?.has_next, data?.next_cursor, loading, moreFailed, loadingMore, loadMore]);

  const undo = useCallback(
    async (listingId: number) => {
      try {
        const response = await api<TriageResponse>(`/api/listings/${listingId}/undo`, {
          method: 'POST',
          json: {},
        });
        if (belongsToMode(response.card, mode)) {
          setData((prev) => {
            if (!prev || prev.cards.some((card) => card.id === response.card.id)) return prev;
            return { ...prev, cards: [response.card, ...prev.cards], total: prev.total + 1 };
          });
        }
      } catch (err) {
        showToast(err instanceof ApiError ? err.message : 'Não foi possível desfazer.');
      }
    },
    [mode, showToast],
  );

  const decide = async (card: Card, decision: Exclude<Decision, 'seen'>) => {
    const applyDecision = (updated: Card) => {
      setData((prev) => {
        if (!prev?.cards.some((item) => item.id === card.id)) return prev;
        if (belongsToMode(updated, mode)) {
          return {
            ...prev,
            cards: prev.cards.map((item) => (item.id === card.id ? updated : item)),
          };
        }
        return {
          ...prev,
          cards: prev.cards.filter((item) => item.id !== card.id),
          total: Math.max(0, prev.total - 1),
        };
      });
    };
    setBusyIds((prev) => new Set(prev).add(card.id));
    try {
      const response = await api<TriageResponse>(`/api/listings/${card.id}/triage`, {
        method: 'POST',
        json: { decision },
      });
      applyDecision(response.card);
      const label = response.label ?? decision;
      showToast(`${label} salvo`, { undo: () => undo(card.id) });
    } catch (err) {
      if (err instanceof ApiError && (err.status === 0 || err.status >= 500)) {
        enqueue(card.id, decision);
        applyDecision({ ...card, seen: true, interested: decision });
        showToast('Sem conexão — decisão guardada, envio quando voltar', { tone: 'offline' });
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
      const result = await api<{
        applied: number;
        batch_id: string;
        decision_label: string;
        decision: BulkPreview['decision'];
      }>('/api/bulk/apply', {
        method: 'POST',
        json: { q: data.query, token: bulkPreview.token, decision: bulkPreview.decision },
      });
      setBulkPreview(null);
      setNotice({
        kind: 'applied',
        text: `Ação em lote (${result.decision_label}) aplicada a ${result.applied} ${
          result.applied === 1 ? 'imóvel' : 'imóveis'
        }.`,
        batchId: result.batch_id,
      });
      setReloadTick((tick) => tick + 1);
    } catch (err) {
      if (err instanceof ApiError && err.body && typeof err.body === 'object') {
        const body = err.body as Partial<BulkPreview> & { error?: string };
        if (body.token && body.decision) {
          setBulkPreview({
            count: body.count ?? 0,
            decision: body.decision,
            decision_label: body.decision_label ?? bulkPreview.decision_label,
            q: body.q ?? bulkPreview.q,
            too_many: Boolean(body.too_many),
            limit: body.limit ?? bulkPreview.limit,
            token: body.token,
            error: body.error ?? err.message,
          });
        }
        setBulkError(body.error ?? err.message);
      } else {
        setBulkError('Não foi possível aplicar a ação em lote.');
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
      setNotice({
        kind: 'undone',
        text: `Lote desfeito em ${result.reverted} ${result.reverted === 1 ? 'imóvel' : 'imóveis'}.`,
      });
      setReloadTick((tick) => tick + 1);
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Não foi possível desfazer o lote.');
    }
  };

  const applyFilters = (params: URLSearchParams) => {
    const query = params.toString();
    setNotice(null);
    navigate(query ? `${path}?${query}` : path);
  };

  const clearFilters = () => {
    setNotice(null);
    if (mode === 'novos') {
      navigate(`${path}?limpar=1`);
    } else {
      navigate(path);
    }
  };

  const sortLink = (key: SortKey) => {
    const params = filterParams();
    params.delete('page');
    params.delete('cursor');
    params.delete('before');
    params.delete('limpar');
    params.set('sort', key);
    return `${path}?${params.toString()}`;
  };

  const deckLink = () => {
    const query = data?.query ?? '';
    return query ? `/deck?${query}` : '/deck';
  };

  const exportBase = data?.query ? `${data.query}&` : '';
  const cards = data?.cards ?? [];

  return (
    <>
      <div className="page-head">
        <div className="head-row">
          <h1>
            {title} <span className="count" id="listing-count">{data?.total ?? 0}</span> imóveis
          </h1>
          <Link className="icon-btn" to={deckLink()} title="Modo deck" aria-label="Modo deck">
            <Icon name="deck" />
          </Link>
          <details className="export-menu">
            <summary className="icon-btn" title="Exportar" aria-label="Exportar">
              <Icon name="download" />
            </summary>
            <div className="export-options">
              <a href={`/export.csv?${exportBase}scope=${SCOPES[mode]}`}>
                CSV (todos os campos)
              </a>
              <a href={`/export.json?${exportBase}scope=${SCOPES[mode]}`}>
                JSON (todos os campos)
              </a>
            </div>
          </details>
          <div className="sort">
            <Icon name="sort" />
            {(['recent', 'price', 'ppm2'] as const).map((key) => (
              <Link
                key={key}
                to={sortLink(key)}
                className={`sort-link${sort === key ? ' active' : ''}`}
              >
                {key === 'recent' ? 'novos' : key === 'price' ? 'preço' : 'R$/m²'}
              </Link>
            ))}
          </div>
        </div>
        {data && (
          <Filters
            filters={data.filters}
            options={data.options}
            savedFilters={data.saved_filters}
            query={data.query}
            sort={sort}
            onApply={applyFilters}
            onClear={clearFilters}
            onSavedChange={refreshOptions}
          />
        )}
      </div>

      {notice && (
        <p className="notice">
          {notice.text}{' '}
          {notice.kind === 'applied' && notice.batchId && (
            <button
              type="button"
              className="link inline-form"
              onClick={() => undoBulk(notice.batchId as string)}
            >
              Desfazer lote
            </button>
          )}
        </p>
      )}

      {mode === 'novos' && data && data.total > 0 && (
        <details className="bulk">
          <summary>Ações em lote</summary>
          <p className="bulk-hint">
            Aplica aos imóveis não vistos com os filtros atuais. Você confirma a quantidade na
            próxima tela.
          </p>
          <div>
            <button
              type="button"
              className="btn yes"
              disabled={bulkBusy}
              onClick={() => openBulkPreview('yes')}
            >
              Aprovar todos
            </button>
            <button
              type="button"
              className="btn no"
              disabled={bulkBusy}
              onClick={() => openBulkPreview('no')}
            >
              Remover todos
            </button>
            <button
              type="button"
              className="btn maybe"
              disabled={bulkBusy}
              onClick={() => openBulkPreview('maybe')}
            >
              Marcar todos como talvez
            </button>
          </div>
        </details>
      )}

      {bulkError && !bulkPreview && <p className="warn" role="alert">{bulkError}</p>}
      {bulkPreview && (
        <section className="block bulk-confirm" aria-live="polite">
          <h2>
            {bulkPreview.decision_label}: {bulkPreview.count}{' '}
            {bulkPreview.count === 1 ? 'imóvel' : 'imóveis'}
          </h2>
          {(bulkError || bulkPreview.error) && (
            <p className="warn" role="alert">
              {bulkError ?? bulkPreview.error}
            </p>
          )}
          <div className="bulk-confirm-form">
            <button
              type="button"
              className={`btn ${bulkPreview.decision}`}
              disabled={bulkBusy || bulkPreview.too_many}
              onClick={confirmBulk}
            >
              Confirmar
            </button>
            <button
              type="button"
              className="btn ghost"
              disabled={bulkBusy}
              onClick={() => {
                setBulkPreview(null);
                setBulkError(null);
              }}
            >
              Cancelar
            </button>
          </div>
        </section>
      )}

      {error && (
        <p className="warn" role="alert">
          {error}
        </p>
      )}

      <div id="cards" className="cards">
        {cards.map((card) => (
          <ListingCard
            key={card.id}
            card={card}
            busy={busyIds.has(card.id)}
            onDecide={(decision) => decide(card, decision)}
          />
        ))}
        {!loading && data && data.has_next && (
          moreFailed ? (
            <button type="button" className="btn ghost" onClick={loadMore}>
              Falha ao carregar mais. Tentar novamente
            </button>
          ) : <div className="sentinel" ref={sentinelRef}>
            <span className="spinner">{loadingMore ? 'carregando…' : '…'}</span>
          </div>
        )}
        {!loading && data && cards.length === 0 && !data.has_next && (
          <p className="empty">Nenhum imóvel com esses filtros.</p>
        )}
        {loading && <p className="empty">Carregando…</p>}
      </div>
    </>
  );
}
