import type { RefObject } from 'react';
import { Box, Paper, Skeleton, Stack, Typography } from '@mui/material';
import { AppButton as Button } from '../components/AppButton';
import { Link as RouterLink } from 'react-router-dom';
import type { DomDiv } from '../dom';
import type { Card, ListResponse, TriageDecision } from '../types';
import type { Callback } from '../callbacks';
import { CardsGrid } from './CardsGrid';
import { PaginationFooter } from './PaginationFooter';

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

function SkeletonGrid() {
  return (
    <Box sx={cardsGridSx}>
      <CardSkeleton />
      <CardSkeleton />
    </Box>
  );
}

function CardsGridWrapper({
  cards,
  busyIds,
  onDecide,
}: Readonly<{
  cards: Card[];
  busyIds: Set<number>;
  onDecide: Callback<[Card, TriageDecision]>;
}>) {
  return (
    <Box sx={cardsGridSx}>
      <CardsGrid cards={cards} busyIds={busyIds} onDecide={onDecide} />
    </Box>
  );
}

function EmptyState({
  filtersEmpty,
  onClearFilters,
}: Readonly<{ filtersEmpty: boolean; onClearFilters: () => void }>) {
  const action = filtersEmpty ? (
    <Button variant="contained" component={RouterLink} to="/deck">Ir para o deck</Button>
  ) : (
    <Button variant="contained" onClick={onClearFilters}>Limpar filtros</Button>
  );
  return (
    <Paper variant="outlined" sx={{ p: 3, textAlign: 'center' }}>
      <Stack spacing={2} sx={{ alignItems: 'center' }}>
        <Typography variant="h6" component="h2">Nenhum imóvel com esses filtros.</Typography>
        {action}
      </Stack>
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
  const initialLoading = loading && cards.length === 0;

  if (initialLoading) {
    return (
      <Stack id="cards" spacing={2}>
        <SkeletonGrid />
        <PaginationFooter
          data={data}
          loading={loading}
          loadingMore={loadingMore}
          moreFailed={moreFailed}
          canPaginate={canPaginate}
          sentinelRef={sentinelRef}
          onRetryMore={onRetryMore}
        />
      </Stack>
    );
  }

  return (
    <Stack id="cards" spacing={2}>
      <CardsGridWrapper cards={cards} busyIds={busyIds} onDecide={onDecide} />
      <PaginationFooter
        data={data}
        loading={loading}
        loadingMore={loadingMore}
        moreFailed={moreFailed}
        canPaginate={canPaginate}
        sentinelRef={sentinelRef}
        onRetryMore={onRetryMore}
      />
      {empty && <EmptyState filtersEmpty={filtersEmpty} onClearFilters={onClearFilters} />}
    </Stack>
  );
}
