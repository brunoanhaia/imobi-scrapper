import type { RefObject } from 'react';
import { Box, CircularProgress, Paper, Stack, Typography } from '@mui/material';
import { AppButton as Button } from './AppButton';
import { Link as RouterLink } from 'react-router-dom';
import { DeckCard } from './DeckCard';
import type { TriageDecision } from '../deck';
import type { DomDiv, DomForm } from '../dom';
import type { Card, DeckResponse } from '../types';
import type { Callback } from '../callbacks';

interface DeckStageProps {
  deckRef: RefObject<DomDiv | null>;
  data: DeckResponse | null;
  loading: boolean;
  busy: boolean;
  activeCardRef: RefObject<DomForm | null>;
  suppressClickRef: RefObject<number>;
  hasBanner: boolean;
  headerHeight: number;
  onClearFilters: () => void;
  onDecide: Callback<[Card, TriageDecision, DomForm | null]>;
}

function stageHeight(hasBanner: boolean, headerHeight: number): { xs: string; sm: string; md: string } {
  const headerPx = Math.max(0, Math.ceil(headerHeight));
  const bannerOffset = hasBanner ? ' - 56px' : '';
  const safeArea = 'env(safe-area-inset-bottom)';
  return {
    xs: `clamp(300px, calc(100dvh - 57px - 24px - ${headerPx}px - 16px - 57px${bannerOffset} - 4px - ${safeArea}), 620px)`,
    sm: `clamp(300px, calc(100dvh - 65px - 24px - ${headerPx}px - 16px - 57px${bannerOffset} - 4px - ${safeArea}), 620px)`,
    md: `clamp(300px, calc(100dvh - 65px - 24px - ${headerPx}px - 16px${bannerOffset} - 4px - ${safeArea}), 620px)`,
  };
}

export function DeckStage({
  deckRef,
  data,
  loading,
  busy,
  activeCardRef,
  suppressClickRef,
  hasBanner,
  headerHeight,
  onClearFilters,
  onDecide,
}: Readonly<DeckStageProps>) {
  const listHref = data?.query ? `/novos?${data.query}` : '/novos';
  return (
    <Box
      id="deck"
      ref={deckRef}
      data-total={data?.total ?? 0}
      sx={{
        position: 'relative',
        height: stageHeight(hasBanner, headerHeight),
        width: '100%',
        maxWidth: { sm: 420 },
        mx: { sm: 'auto' },
        perspective: '1200px',
      }}
    >
      {data?.cards.map((card, index) => {
        const active = index === 0;
        return (
          <DeckCard
            key={card.id}
            card={card}
            index={index}
            total={data.total}
            active={active}
            busy={busy}
            activeCardRef={activeCardRef}
            suppressClickRef={suppressClickRef}
            onDecide={onDecide}
          />
        );
      })}
      {loading && !data && (
        <Stack sx={{ alignItems: 'center', justifyContent: 'center', position: 'absolute', inset: 0 }}>
          <CircularProgress aria-label="Carregando…" />
        </Stack>
      )}
      {!loading && data?.cards.length === 0 && (
        <Stack sx={{ alignItems: 'center', justifyContent: 'center', position: 'absolute', inset: 0, p: 2 }}>
          <Paper variant="outlined" sx={{ p: 3, textAlign: 'center', maxWidth: 360 }}>
            <Typography variant="h6" component="h2" sx={{ mb: 1 }}>
              Nenhum imóvel novo com esses filtros.
            </Typography>
            <Stack direction="row" spacing={1} sx={{ justifyContent: 'center', flexWrap: 'wrap' }}>
              <Button variant="contained" onClick={onClearFilters}>
                Limpar filtros
              </Button>
              <Button variant="outlined" component={RouterLink} to={listHref}>
                Ver em lista
              </Button>
            </Stack>
          </Paper>
        </Stack>
      )}
    </Box>
  );
}
