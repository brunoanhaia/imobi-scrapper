import type { RefObject } from 'react';
import { Box, CircularProgress, Typography } from '@mui/material';
import { AppButton as Button } from '../components/AppButton';
import type { DomDiv } from '../dom';
import type { ListResponse } from '../types';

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
