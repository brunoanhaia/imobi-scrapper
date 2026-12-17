import type { RefObject } from 'react';
import { Link } from 'react-router-dom';
import { ListingCard } from '../components/Card';
import { Icon } from '../components/Icon';
import type { DomDiv } from '../dom';
import type {
  BulkPreview,
  Card,
  ListMode,
  ListResponse,
  SortKey,
  TriageDecision,
} from '../types';
import { buildSortLinks, type BulkNotice } from './listHelpers';
import type { useBulkActions } from './listHooks';

export function ListHeader({
  title,
  data,
  path,
  searchParams,
  sort,
}: Readonly<{
  title: string;
  data: ListResponse | null;
  path: string;
  searchParams: URLSearchParams;
  sort: SortKey;
}>) {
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

export function BulkPanel({ onPreview }: Readonly<BulkPanelProps>) {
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

export function BulkPreviewPanel({ preview, error, busy, onConfirm, onCancel }: Readonly<BulkPreviewPanelProps>) {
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

export function ListNotice({
  notice,
  onUndoBulk,
}: Readonly<{
  notice: BulkNotice;
  // eslint-disable-next-line no-unused-vars
  onUndoBulk: (batchId: string) => void;
}>) {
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

export function CardsGrid({ cards, busyIds, onDecide }: Readonly<CardsGridProps>) {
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

export function PaginationFooter({
  data,
  loading,
  loadingMore,
  moreFailed,
  sentinelRef,
  onRetryMore,
}: Readonly<PaginationFooterProps>) {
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

export function ListCards({
  data,
  loading,
  loadingMore,
  moreFailed,
  busyIds,
  sentinelRef,
  onRetryMore,
  onDecide,
}: Readonly<ListCardsProps>) {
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

export function BulkArea({ mode, data, bulk }: Readonly<BulkAreaProps>) {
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
