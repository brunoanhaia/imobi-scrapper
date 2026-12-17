import { useCallback, useEffect, useRef, useState, type RefObject } from 'react';
import { Link, useLocation, useNavigate, useSearchParams } from 'react-router-dom';
import { api, ApiError } from '../api';
import { ListingCard } from '../components/Card';
import { Filters } from '../components/Filters';
import { Icon } from '../components/Icon';
import { useLayoutContext } from '../components/Layout';
import type { DomDiv } from '../dom';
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

type TriageDecision = Exclude<Decision, 'seen'>;

function titleForMode(mode: ListMode): string {
  if (mode === 'novos') return 'Novos';
  if (mode === 'yes') return 'Interessados';
  if (mode === 'maybe') return 'Talvez';
  return 'Descartados';
}

function defaultSortForMode(mode: ListMode): SortKey {
  if (mode === 'yes' || mode === 'maybe') return 'price';
  return 'recent';
}

function isSortKey(value: string | null): value is SortKey {
  return value === 'recent' || value === 'price' || value === 'ppm2';
}

function sortLabel(key: SortKey): string {
  if (key === 'recent') return 'novos';
  if (key === 'price') return 'preço';
  return 'R$/m²';
}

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

function applyDecisionUpdate(
  prev: ListResponse | null,
  cardId: number,
  updated: Card,
  mode: ListMode,
): ListResponse | null {
  if (!prev?.cards.some((item) => item.id === cardId)) return prev;
  if (belongsToMode(updated, mode)) {
    return {
      ...prev,
      cards: prev.cards.map((item) => (item.id === cardId ? updated : item)),
    };
  }
  return {
    ...prev,
    cards: prev.cards.filter((item) => item.id !== cardId),
    total: Math.max(0, prev.total - 1),
  };
}

function currentFilterParams(
  searchParams: URLSearchParams,
  data: ListResponse | null,
): URLSearchParams {
  const params = new URLSearchParams(searchParams);
  if (data?.applied_default && params.toString() === '') {
    return new URLSearchParams(data.query);
  }
  return params;
}

function sortHref(
  path: string,
  searchParams: URLSearchParams,
  data: ListResponse | null,
  key: SortKey,
): string {
  const params = currentFilterParams(searchParams, data);
  for (const name of ['page', 'cursor', 'before', 'limpar']) params.delete(name);
  params.set('sort', key);
  return `${path}?${params.toString()}`;
}

function buildSortLinks(
  path: string,
  searchParams: URLSearchParams,
  data: ListResponse | null,
) {
  return (['recent', 'price', 'ppm2'] as const).map((key) => ({
    key,
    label: sortLabel(key),
    href: sortHref(path, searchParams, data, key),
  }));
}

function useListings(
  mode: ListMode,
  searchParams: URLSearchParams,
  sort: SortKey,
  reloadTick: number,
  // eslint-disable-next-line no-unused-vars
  setHealthBanner: (value: string) => void,
) {
  const [data, setData] = useState<ListResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [moreFailed, setMoreFailed] = useState(false);
  const generation = useRef(0);
  const dataRef = useRef<ListResponse | null>(null);
  const loadingMoreRef = useRef(false);
  dataRef.current = data;

  const searchString = searchParams.toString();
  useEffect(() => {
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
  }, [mode, searchString, sort, reloadTick, setHealthBanner]);

  const loadMore = useCallback(async () => {
    const current = dataRef.current;
    if (!current) return;
    if (!current.next_cursor || !current.has_next || loadingMoreRef.current) return;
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

function useBulkActions(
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

function useListActions(
  mode: ListMode,
  // eslint-disable-next-line no-unused-vars
  setData: (updater: (prev: ListResponse | null) => ListResponse | null) => void,
) {
  const { enqueue } = useOfflineQueue();
  const { showToast } = useToast();
  const [busyIds, setBusyIds] = useState<Set<number>>(new Set());

  const undo = useCallback(
    async (listingId: number) => {
      try {
        const response = await api<TriageResponse>(`/api/listings/${listingId}/undo`, {
          method: 'POST',
          json: {},
        });
        if (!belongsToMode(response.card, mode)) return;
        setData((prev) => {
          if (!prev || prev.cards.some((card) => card.id === response.card.id)) return prev;
          return { ...prev, cards: [response.card, ...prev.cards], total: prev.total + 1 };
        });
      } catch (err) {
        showToast(err instanceof ApiError ? err.message : 'Não foi possível desfazer.');
      }
    },
    [mode, setData, showToast],
  );

  const decide = async (card: Card, decision: TriageDecision) => {
    const update = (updated: Card) => {
      setData((prev) => applyDecisionUpdate(prev, card.id, updated, mode));
    };
    setBusyIds((prev) => new Set(prev).add(card.id));
    try {
      const response = await api<TriageResponse>(`/api/listings/${card.id}/triage`, {
        method: 'POST',
        json: { decision },
      });
      update(response.card);
      showToast(`${response.label ?? decision} salvo`, { undo: () => undo(card.id) });
    } catch (err) {
      if (err instanceof ApiError && (err.status === 0 || err.status >= 500)) {
        enqueue(card.id, decision);
        update({ ...card, seen: true, interested: decision });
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

  return { busyIds, decide, undo };
}

function ListHeader({
  title,
  data,
  path,
  searchParams,
  sort,
}: {
  title: string;
  data: ListResponse | null;
  path: string;
  searchParams: URLSearchParams;
  sort: SortKey;
}) {
  const sortLinks = buildSortLinks(path, searchParams, data);
  const deckHref = data?.query ? `/deck?${data.query}` : '/deck';
  const exportBase = data?.query ? `${data.query}&` : '';
  return (
    <div className="page-head">
      <div className="head-row">
        <h1>
          {title} <span className="count" id="listing-count">{data?.total ?? 0}</span> imóveis
        </h1>
        <Link className="icon-btn" to={deckHref} title="Modo deck" aria-label="Modo deck">
          <Icon name="deck" />
        </Link>
        <details className="export-menu">
          <summary className="icon-btn" title="Exportar" aria-label="Exportar">
            <Icon name="download" />
          </summary>
          <div className="export-options">
            <a href={`/export.csv?${exportBase}scope=${data?.mode ?? 'todos'}`}>
              CSV (todos os campos)
            </a>
            <a href={`/export.json?${exportBase}scope=${data?.mode ?? 'todos'}`}>
              JSON (todos os campos)
            </a>
          </div>
        </details>
        <div className="sort">
          <Icon name="sort" />
          {sortLinks.map((item) => (
            <Link
              key={item.key}
              to={item.href}
              className={`sort-link${sort === item.key ? ' active' : ''}`}
            >
              {item.label}
            </Link>
          ))}
        </div>
      </div>
    </div>
  );
}

interface BulkPanelProps {
  // eslint-disable-next-line no-unused-vars
  onPreview: (decision: BulkPreview['decision']) => void;
}

function BulkPanel({ onPreview }: BulkPanelProps) {
  return (
    <details className="bulk">
      <summary>Ações em lote</summary>
      <p className="bulk-hint">
        Aplica aos imóveis não vistos com os filtros atuais. Você confirma a quantidade na próxima
        tela.
      </p>
      <div>
        <button type="button" className="btn yes" onClick={() => { onPreview('yes'); }}>
          Aprovar todos
        </button>
        <button type="button" className="btn no" onClick={() => { onPreview('no'); }}>
          Remover todos
        </button>
        <button type="button" className="btn maybe" onClick={() => { onPreview('maybe'); }}>
          Marcar todos como talvez
        </button>
      </div>
    </details>
  );
}

interface BulkPreviewPanelProps {
  preview: BulkPreview;
  error: string | null;
  busy: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}

function BulkPreviewPanel({ preview, error, busy, onConfirm, onCancel }: BulkPreviewPanelProps) {
  const noun = preview.count === 1 ? 'imóvel' : 'imóveis';
  const message = error ?? preview.error;
  return (
    <section className="block bulk-confirm" aria-live="polite">
      <h2>
        {preview.decision_label}: {preview.count} {noun}
      </h2>
      {message && (
        <p className="warn" role="alert">
          {message}
        </p>
      )}
      <div className="bulk-confirm-form">
        <button
          type="button"
          className={`btn ${preview.decision}`}
          disabled={busy || preview.too_many}
          onClick={onConfirm}
        >
          Confirmar
        </button>
        <button type="button" className="btn ghost" disabled={busy} onClick={onCancel}>
          Cancelar
        </button>
      </div>
    </section>
  );
}

function ListNotice({
  notice,
  onUndoBulk,
}: {
  notice: BulkNotice;
  // eslint-disable-next-line no-unused-vars
  onUndoBulk: (batchId: string) => void;
}) {
  const batchId = notice.kind === 'applied' ? notice.batchId : undefined;
  return (
    <p className="notice">
      {notice.text}{' '}
      {batchId && (
        <button
          type="button"
          className="link-button"
          onClick={() => {
            onUndoBulk(batchId);
          }}
        >
          Desfazer lote
        </button>
      )}
    </p>
  );
}

interface CardsGridProps {
  cards: Card[];
  busyIds: Set<number>;
  // eslint-disable-next-line no-unused-vars
  onDecide: (card: Card, decision: TriageDecision) => void;
}

function CardsGrid({ cards, busyIds, onDecide }: CardsGridProps) {
  return (
    <>
      {cards.map((card) => (
        <ListingCard
          key={card.id}
          card={card}
          busy={busyIds.has(card.id)}
          onDecide={(decision) => {
            onDecide(card, decision);
          }}
        />
      ))}
    </>
  );
}

interface PaginationFooterProps {
  data: ListResponse | null;
  loading: boolean;
  loadingMore: boolean;
  moreFailed: boolean;
  sentinelRef: RefObject<DomDiv | null>;
  onRetryMore: () => void;
}

function PaginationFooter({
  data,
  loading,
  loadingMore,
  moreFailed,
  sentinelRef,
  onRetryMore,
}: PaginationFooterProps) {
  if (loading || !data) return null;
  if (data.has_next && !moreFailed) {
    return (
      <div className="sentinel" ref={sentinelRef}>
        <span className="spinner">{loadingMore ? 'carregando…' : '…'}</span>
      </div>
    );
  }
  if (data.has_next) {
    return (
      <button type="button" className="btn ghost" onClick={onRetryMore}>
        Falha ao carregar mais. Tentar novamente
      </button>
    );
  }
  return null;
}

interface ListCardsProps {
  data: ListResponse | null;
  loading: boolean;
  loadingMore: boolean;
  moreFailed: boolean;
  busyIds: Set<number>;
  sentinelRef: RefObject<DomDiv | null>;
  onRetryMore: () => void;
  // eslint-disable-next-line no-unused-vars
  onDecide: (card: Card, decision: TriageDecision) => void;
}

function ListCards({
  data,
  loading,
  loadingMore,
  moreFailed,
  busyIds,
  sentinelRef,
  onRetryMore,
  onDecide,
}: ListCardsProps) {
  const cards = data?.cards ?? [];
  const empty = !loading && data !== null && cards.length === 0 && !data.has_next;
  return (
    <div id="cards" className="cards">
      <CardsGrid cards={cards} busyIds={busyIds} onDecide={onDecide} />
      <PaginationFooter
        data={data}
        loading={loading}
        loadingMore={loadingMore}
        moreFailed={moreFailed}
        sentinelRef={sentinelRef}
        onRetryMore={onRetryMore}
      />
      {empty && <p className="empty">Nenhum imóvel com esses filtros.</p>}
      {loading && <p className="empty">Carregando…</p>}
    </div>
  );
}

interface BulkAreaProps {
  mode: ListMode;
  data: ListResponse | null;
  bulk: ReturnType<typeof useBulkActions>;
}

function BulkArea({ mode, data, bulk }: BulkAreaProps) {
  const showBulk = mode === 'novos' && data !== null && data.total > 0;
  return (
    <>
      {bulk.notice && (
        <ListNotice
          notice={bulk.notice}
          onUndoBulk={(batchId) => {
            void bulk.undoBulk(batchId);
          }}
        />
      )}
      {showBulk && (
        <BulkPanel
          onPreview={(decision) => {
            void bulk.openBulkPreview(decision);
          }}
        />
      )}
      {bulk.bulkError && !bulk.bulkPreview && (
        <p className="warn" role="alert">
          {bulk.bulkError}
        </p>
      )}
      {bulk.bulkPreview && (
        <BulkPreviewPanel
          preview={bulk.bulkPreview}
          error={bulk.bulkError}
          busy={bulk.bulkBusy}
          onConfirm={() => {
            void bulk.confirmBulk();
          }}
          onCancel={() => {
            bulk.setBulkPreview(null);
            bulk.setBulkError(null);
          }}
        />
      )}
    </>
  );
}

export function ListPage({ mode }: { mode: ListMode }) {
  const [searchParams] = useSearchParams();
  const location = useLocation();
  const navigate = useNavigate();
  const { setHealthBanner } = useLayoutContext();
  const { showToast } = useToast();
  const path = location.pathname;
  const title = titleForMode(mode);
  const requestedSort = searchParams.get('sort');
  const sort = isSortKey(requestedSort) ? requestedSort : defaultSortForMode(mode);
  const [reloadTick, setReloadTick] = useState(0);
  const sentinelRef = useRef<DomDiv | null>(null);
  const listings = useListings(mode, searchParams, sort, reloadTick, setHealthBanner);
  const bulk = useBulkActions(listings.data, setReloadTick, showToast);
  const actions = useListActions(mode, listings.setData);

  useEffect(() => {
    return () => {
      setHealthBanner('');
    };
  }, [setHealthBanner]);

  useEffect(() => {
    const onFlushed = () => {
      setReloadTick((tick) => tick + 1);
    };
    window.addEventListener('imovel:queue-flushed', onFlushed);
    return () => {
      window.removeEventListener('imovel:queue-flushed', onFlushed);
    };
  }, []);

  useEffect(() => {
    const node = sentinelRef.current;
    if (!node || !listings.data?.has_next || listings.loading || listings.moreFailed) {
      return;
    }
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) {
          void listings.loadMore();
        }
      },
      { rootMargin: '400px' },
    );
    observer.observe(node);
    return () => {
      observer.disconnect();
    };
  }, [listings.data?.has_next, listings.data?.next_cursor, listings.loading, listings.moreFailed]);

  const applyFilters = (params: URLSearchParams) => {
    const query = params.toString();
    bulk.clearNotice();
    void navigate(query ? `${path}?${query}` : path);
  };

  const clearFilters = () => {
    bulk.clearNotice();
    if (mode === 'novos') void navigate(`${path}?limpar=1`);
    else void navigate(path);
  };

  const retryMore = () => {
    void listings.loadMore();
  };

  return (
    <>
      <ListHeader
        title={title}
        data={listings.data}
        path={path}
        searchParams={searchParams}
        sort={sort}
      />
      {listings.data && (
        <Filters
          filters={listings.data.filters}
          options={listings.data.options}
          savedFilters={listings.data.saved_filters}
          query={listings.data.query}
          sort={sort}
          onApply={applyFilters}
          onClear={clearFilters}
          onSavedChange={() => {
            setReloadTick((tick) => tick + 1);
          }}
        />
      )}
      <BulkArea mode={mode} data={listings.data} bulk={bulk} />
      {listings.error && (
        <p className="warn" role="alert">
          {listings.error}
        </p>
      )}
      <ListCards
        data={listings.data}
        loading={listings.loading}
        loadingMore={listings.loadingMore}
        moreFailed={listings.moreFailed}
        busyIds={actions.busyIds}
        sentinelRef={sentinelRef}
        onRetryMore={retryMore}
        onDecide={(card, decision) => {
          void actions.decide(card, decision);
        }}
      />
    </>
  );
}
