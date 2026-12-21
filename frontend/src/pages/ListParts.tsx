import { useState, type RefObject } from 'react';
import {
  Accordion,
  AccordionDetails,
  AccordionSummary,
  Alert,
  Box,
  Chip,
  CircularProgress,
  Menu,
  MenuItem,
  Paper,
  Skeleton,
  Stack,
  ToggleButtonGroup,
  Tooltip,
  Typography,
} from '@mui/material';
import {
  AppButton as Button,
  AppIconButton as IconButton,
  AppToggleButton as ToggleButton,
} from '../components/controls';
import ExpandMoreRoundedIcon from '@mui/icons-material/ExpandMoreRounded';
import FileDownloadRoundedIcon from '@mui/icons-material/FileDownloadRounded';
import SearchRoundedIcon from '@mui/icons-material/SearchRounded';
import StyleRoundedIcon from '@mui/icons-material/StyleRounded';
import { Link as RouterLink } from 'react-router-dom';
import { ListingCard } from '../components/Card';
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
import type { Callback } from '../callbacks';

export function ListHeader({
  title,
  data,
  path,
  searchParams,
  sort,
  filterCount,
  onOpenFilters,
  onClearFilters,
}: Readonly<{
  title: string;
  data: ListResponse | null;
  path: string;
  searchParams: URLSearchParams;
  sort: SortKey;
  filterCount: number;
  onOpenFilters: () => void;
  onClearFilters: () => void;
}>) {
  const [exportAnchor, setExportAnchor] = useState<HTMLElement | null>(null);
  const sortLinks = buildSortLinks(path, searchParams, data);
  const deckHref = data?.query ? `/deck?${data.query}` : '/deck';
  const exportBase = data?.query ? `${data.query}&` : '';
  const total = data?.total ?? 0;
  const noun = total === 1 ? 'imóvel' : 'imóveis';
  return (
    <Box>
      <Stack
        direction="row"
        spacing={1}
        useFlexGap
        sx={{ flexWrap: 'wrap', alignItems: 'center', rowGap: 0.75 }}
      >
        <Typography variant="h4" component="h1" sx={{ mr: 'auto' }}>
          {title}{' '}
          <Typography
            component="span"
            variant="body2"
            id="listing-count"
            sx={{ color: 'text.secondary', fontWeight: 500 }}
          >
            {total}
          </Typography>{' '}
          <Typography component="span" variant="body2" sx={{ color: 'text.secondary', fontWeight: 500 }}>
            {noun}
          </Typography>
        </Typography>
        <Button
          variant="outlined"
          size="small"
          startIcon={<SearchRoundedIcon />}
          onClick={onOpenFilters}
        >
          Buscar e filtrar
        </Button>
        {filterCount > 0 && (
          <Chip
            size="small"
            label={`${filterCount} ${filterCount === 1 ? 'filtro ativo' : 'filtros ativos'}`}
            onClick={onOpenFilters}
            onDelete={onClearFilters}
          />
        )}
        <Tooltip title="Modo deck">
          <IconButton
            component={RouterLink}
            to={deckHref}
            aria-label="Modo deck"
            sx={{ border: 1, borderColor: 'divider' }}
          >
            <StyleRoundedIcon />
          </IconButton>
        </Tooltip>
        <Tooltip title="Exportar">
          <IconButton
            aria-label="Exportar"
            onClick={(event) => {
              setExportAnchor(event.currentTarget);
            }}
            sx={{ border: 1, borderColor: 'divider' }}
          >
            <FileDownloadRoundedIcon />
          </IconButton>
        </Tooltip>
        <Menu
          anchorEl={exportAnchor}
          open={Boolean(exportAnchor)}
          onClose={() => {
            setExportAnchor(null);
          }}
        >
          <MenuItem
            component="a"
            href={`/export.csv?${exportBase}scope=${data?.mode ?? 'todos'}`}
            onClick={() => {
              setExportAnchor(null);
            }}
          >
            CSV (todos os campos)
          </MenuItem>
          <MenuItem
            component="a"
            href={`/export.json?${exportBase}scope=${data?.mode ?? 'todos'}`}
            onClick={() => {
              setExportAnchor(null);
            }}
          >
            JSON (todos os campos)
          </MenuItem>
        </Menu>
        <Stack
          direction="row"
          spacing={1}
          sx={{ alignItems: 'center', flexBasis: { xs: '100%', sm: 'auto' } }}
        >
          <Typography variant="caption" sx={{ color: 'text.secondary' }}>
            Ordenar
          </Typography>
          <ToggleButtonGroup exclusive value={sort}>
            {sortLinks.map((item) => (
              <ToggleButton
                key={item.key}
                component={RouterLink}
                to={item.href}
                value={item.key}
              >
                {item.label}
              </ToggleButton>
            ))}
          </ToggleButtonGroup>
        </Stack>
      </Stack>
    </Box>
  );
}

interface BulkPanelProps {
  onPreview: Callback<[BulkPreview['decision']]>;
}

export function BulkPanel({ onPreview }: Readonly<BulkPanelProps>) {
  return (
    <Accordion variant="outlined" disableGutters>
      <AccordionSummary expandIcon={<ExpandMoreRoundedIcon />}>
        <Typography>Ações em lote</Typography>
      </AccordionSummary>
      <AccordionDetails>
        <Typography variant="body2" sx={{ mb: 1 }}>
          Aplica aos imóveis não vistos com os filtros atuais. Você confirma a quantidade na próxima
          tela.
        </Typography>
        <Stack direction="row" sx={{ flexWrap: 'wrap', gap: 1 }}>
          <Button
            variant="outlined"
            size="small"
            onClick={() => {
              onPreview('yes');
            }}
          >
            Aprovar todos
          </Button>
          <Button
            variant="outlined"
            size="small"
            onClick={() => {
              onPreview('no');
            }}
          >
            Remover todos
          </Button>
          <Button
            variant="outlined"
            size="small"
            onClick={() => {
              onPreview('maybe');
            }}
          >
            Marcar todos como talvez
          </Button>
        </Stack>
      </AccordionDetails>
    </Accordion>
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
    <Paper variant="outlined" component="section" sx={{ p: 2 }} aria-live="polite">
      <Typography variant="h6" component="h2">
        {preview.decision_label}: {preview.count} {noun}
      </Typography>
      {message && (
        <Alert severity="warning" sx={{ mt: 1 }}>
          {message}
        </Alert>
      )}
      <Stack direction="row" spacing={1} sx={{ mt: 2 }}>
        <Button variant="contained" disabled={busy || preview.too_many} onClick={onConfirm}>
          Confirmar
        </Button>
        <Button variant="outlined" disabled={busy} onClick={onCancel}>
          Cancelar
        </Button>
      </Stack>
    </Paper>
  );
}

export function ListNotice({
  notice,
  onUndoBulk,
}: Readonly<{
  notice: BulkNotice;
  onUndoBulk: Callback<[string]>;
}>) {
  const batchId = notice.kind === 'applied' ? notice.batchId : undefined;
  return (
    <Alert
      severity="info"
      action={
        batchId ? (
          <Button
            size="small"
            color="inherit"
            onClick={() => {
              onUndoBulk(batchId);
            }}
          >
            Desfazer lote
          </Button>
        ) : undefined
      }
    >
      {notice.text}
    </Alert>
  );
}

interface CardsGridProps {
  cards: Card[];
  busyIds: Set<number>;
  onDecide: Callback<[Card, TriageDecision]>;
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
  canPaginate: boolean;
  sentinelRef: RefObject<DomDiv | null>;
  onRetryMore: () => void;
}

export function PaginationFooter({
  data,
  loading,
  loadingMore,
  moreFailed,
  canPaginate,
  sentinelRef,
  onRetryMore,
}: Readonly<PaginationFooterProps>) {
  if (loading || !data || !canPaginate) return null;
  if (data.has_next && !moreFailed) {
    return (
      <Box ref={sentinelRef} sx={{ py: 1.5, textAlign: 'center' }}>
        {loadingMore ? (
          <CircularProgress size={20} aria-label="Carregando…" />
        ) : (
          <Typography variant="body2">…</Typography>
        )}
      </Box>
    );
  }
  if (data.has_next) {
    return (
      <Button variant="outlined" color="inherit" onClick={onRetryMore}>
        Falha ao carregar mais. Tentar novamente
      </Button>
    );
  }
  return null;
}

interface ListCardsProps {
  data: ListResponse | null;
  loading: boolean;
  loadingMore: boolean;
  moreFailed: boolean;
  canPaginate: boolean;
  busyIds: Set<number>;
  sentinelRef: RefObject<DomDiv | null>;
  onRetryMore: () => void;
  onClearFilters: () => void;
  onDecide: Callback<[Card, TriageDecision]>;
}

function CardSkeleton() {
  return (
    <Paper variant="outlined" sx={{ overflow: 'hidden' }}>
      <Skeleton variant="rectangular" sx={{ width: '100%', aspectRatio: '4 / 3', height: 'auto' }} />
      <Box sx={{ p: 2 }}>
        <Skeleton variant="text" width="35%" />
        <Skeleton variant="text" width="70%" />
        <Skeleton variant="text" width="55%" />
        <Skeleton variant="rectangular" height={40} sx={{ mt: 1 }} />
      </Box>
    </Paper>
  );
}

const cardsGridSx = {
  display: 'grid',
  gridTemplateColumns: { xs: '1fr', md: 'repeat(2, 1fr)', lg: 'repeat(3, 1fr)' },
  gap: 2,
  alignItems: 'start',
} as const;

export function ListCards({
  data,
  loading,
  loadingMore,
  moreFailed,
  canPaginate,
  busyIds,
  sentinelRef,
  onRetryMore,
  onClearFilters,
  onDecide,
}: Readonly<ListCardsProps>) {
  const cards = data?.cards ?? [];
  const empty = !loading && canPaginate && data !== null && cards.length === 0 && !data.has_next;
  const filtersEmpty = data?.filters.is_empty ?? false;
  return (
    <Stack id="cards" spacing={2}>
      {loading ? (
        <Box sx={cardsGridSx}>
          <CardSkeleton />
          <CardSkeleton />
        </Box>
      ) : (
        <Box sx={cardsGridSx}>
          <CardsGrid cards={cards} busyIds={busyIds} onDecide={onDecide} />
        </Box>
      )}
      <PaginationFooter
        data={data}
        loading={loading}
        loadingMore={loadingMore}
        moreFailed={moreFailed}
        canPaginate={canPaginate}
        sentinelRef={sentinelRef}
        onRetryMore={onRetryMore}
      />
      {empty && (
        <Paper variant="outlined" sx={{ p: 3, textAlign: 'center' }}>
          <Stack spacing={2} sx={{ alignItems: 'center' }}>
            <Typography variant="h6" component="h2">
              Nenhum imóvel com esses filtros.
            </Typography>
            {filtersEmpty ? (
              <Button variant="contained" component={RouterLink} to="/deck">
                Ir para o deck
              </Button>
            ) : (
              <Button variant="contained" onClick={onClearFilters}>
                Limpar filtros
              </Button>
            )}
          </Stack>
        </Paper>
      )}
    </Stack>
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
    <Stack spacing={2}>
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
      {bulk.bulkError && !bulk.bulkPreview && <Alert severity="warning">{bulk.bulkError}</Alert>}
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
    </Stack>
  );
}
