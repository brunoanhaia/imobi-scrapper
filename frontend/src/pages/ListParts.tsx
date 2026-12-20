import { useState, type RefObject } from 'react';
import {
  Accordion,
  AccordionDetails,
  AccordionSummary,
  Alert,
  Box,
  Button,
  CircularProgress,
  IconButton,
  Link as MuiLink,
  Menu,
  MenuItem,
  Paper,
  Stack,
  Typography,
} from '@mui/material';
import ExpandMoreRoundedIcon from '@mui/icons-material/ExpandMoreRounded';
import FileDownloadRoundedIcon from '@mui/icons-material/FileDownloadRounded';
import StyleRoundedIcon from '@mui/icons-material/StyleRounded';
import SwapVertRoundedIcon from '@mui/icons-material/SwapVertRounded';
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
import { decisionButtonSx } from '../ui';
import type { Callback } from '../callbacks';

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
  const [exportAnchor, setExportAnchor] = useState<HTMLElement | null>(null);
  const sortLinks = buildSortLinks(path, searchParams, data);
  const deckHref = data?.query ? `/deck?${data.query}` : '/deck';
  const exportBase = data?.query ? `${data.query}&` : '';
  const total = data?.total ?? 0;
  const noun = total === 1 ? 'imóvel' : 'imóveis';
  return (
    <Box sx={{ mb: 0.5 }}>
      <Stack
        direction="row"
        spacing={1}
        useFlexGap
        sx={{ flexWrap: 'wrap', alignItems: 'center', rowGap: 0.75 }}
      >
        <Typography variant="h1" component="h1" sx={{ mr: 'auto', display: 'flex', alignItems: 'baseline', gap: 0.75, flexWrap: 'wrap' }}>
          {title}{' '}
          <Box component="span" id="listing-count" sx={{ color: 'text.secondary', fontSize: '0.9rem', fontWeight: 400 }}>
            {total}
          </Box>{' '}
          {noun}
        </Typography>
        <IconButton
          component={RouterLink}
          to={deckHref}
          title="Modo deck"
          aria-label="Modo deck"
          sx={{ border: 1, borderColor: 'divider' }}
        >
          <StyleRoundedIcon />
        </IconButton>
        <IconButton
          title="Exportar"
          aria-label="Exportar"
          onClick={(event) => {
            setExportAnchor(event.currentTarget);
          }}
          sx={{ border: 1, borderColor: 'divider' }}
        >
          <FileDownloadRoundedIcon />
        </IconButton>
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
        <Stack direction="row" spacing={0.75} sx={{ alignItems: 'center', flexBasis: { xs: '100%', sm: 'auto' } }}>
          <SwapVertRoundedIcon fontSize="small" color="action" />
          {sortLinks.map((item) => (
            <MuiLink
              key={item.key}
              component={RouterLink}
              to={item.href}
              underline="none"
              sx={{
                fontSize: 13,
                fontWeight: sort === item.key ? 700 : 400,
                color: sort === item.key ? 'text.primary' : 'text.secondary',
              }}
            >
              {item.label}
            </MuiLink>
          ))}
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
    <Accordion variant="outlined" disableGutters sx={{ '&:before': { display: 'none' } }}>
      <AccordionSummary expandIcon={<ExpandMoreRoundedIcon />}>
        <Typography sx={{ fontWeight: 600 }}>Ações em lote</Typography>
      </AccordionSummary>
      <AccordionDetails>
        <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>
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
            sx={decisionButtonSx('yes')}
          >
            Aprovar todos
          </Button>
          <Button
            variant="outlined"
            size="small"
            onClick={() => {
              onPreview('no');
            }}
            sx={decisionButtonSx('no')}
          >
            Remover todos
          </Button>
          <Button
            variant="outlined"
            size="small"
            onClick={() => {
              onPreview('maybe');
            }}
            sx={decisionButtonSx('maybe')}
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
      <Typography variant="h2" component="h2">
        {preview.decision_label}: {preview.count} {noun}
      </Typography>
      {message && (
        <Alert severity="warning" sx={{ mt: 1 }}>
          {message}
        </Alert>
      )}
      <Stack direction="row" spacing={1} sx={{ mt: 2 }}>
        <Button
          variant="outlined"
          disabled={busy || preview.too_many}
          onClick={onConfirm}
          sx={decisionButtonSx(preview.decision)}
        >
          Confirmar
        </Button>
        <Button variant="outlined" color="inherit" disabled={busy} onClick={onCancel}>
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
      <Box ref={sentinelRef} sx={{ py: 1.5, textAlign: 'center', color: 'text.secondary' }}>
        {loadingMore ? <CircularProgress size={20} /> : <Typography variant="body2">…</Typography>}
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
  onDecide: Callback<[Card, TriageDecision]>;
}

export function ListCards({
  data,
  loading,
  loadingMore,
  moreFailed,
  canPaginate,
  busyIds,
  sentinelRef,
  onRetryMore,
  onDecide,
}: Readonly<ListCardsProps>) {
  const cards = data?.cards ?? [];
  const empty = !loading && canPaginate && data !== null && cards.length === 0 && !data.has_next;
  return (
    <Stack id="cards" spacing={1.5}>
      <CardsGrid cards={cards} busyIds={busyIds} onDecide={onDecide} />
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
        <Typography color="text.secondary" sx={{ py: 4, textAlign: 'center' }}>
          Nenhum imóvel com esses filtros.
        </Typography>
      )}
      {loading && (
        <Stack sx={{ alignItems: 'center', py: 4 }}>
          <CircularProgress />
        </Stack>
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
    <Stack spacing={1}>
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
