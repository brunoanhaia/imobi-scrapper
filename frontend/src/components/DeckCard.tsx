import type { RefObject } from 'react';
import { keyframes } from '@emotion/react';
import {
  Box,
  Button,
  Chip,
  Link as MuiLink,
  Stack,
  Typography,
} from '@mui/material';
import CloseRoundedIcon from '@mui/icons-material/CloseRounded';
import FavoriteBorderRoundedIcon from '@mui/icons-material/FavoriteBorderRounded';
import StarBorderRoundedIcon from '@mui/icons-material/StarBorderRounded';
import { Link as RouterLink } from 'react-router-dom';
import type { TriageDecision } from '../deck';
import type { DomForm } from '../dom';
import { brl, intOrDash, typeLabel } from '../format';
import type { Card } from '../types';
import { handleImageFallback } from './Card';
import { decisionButtonSx, mediaOverlayChipSx } from '../ui';
import type { Callback } from '../callbacks';

const DECISIONS: readonly TriageDecision[] = ['no', 'maybe', 'yes'];

const shake = keyframes`
  0%, 100% { transform: translate3d(0, 0, 0); }
  25% { transform: translate3d(-6px, 0, 0); }
  75% { transform: translate3d(6px, 0, 0); }
`;

function DecisionIcon({ decision }: Readonly<{ decision: TriageDecision }>) {
  if (decision === 'no') return <CloseRoundedIcon />;
  if (decision === 'maybe') return <StarBorderRoundedIcon />;
  return <FavoriteBorderRoundedIcon />;
}

function DeckCardBody({ card }: Readonly<{ card: Card }>) {
  return (
    <Box className="deck-body" sx={{ flex: '0 0 auto', p: 1.5 }}>
      <Stack direction="row" spacing={1} sx={{ alignItems: 'baseline', flexWrap: 'wrap' }}>
        <Typography component="strong" sx={{ fontSize: 22, fontWeight: 700, lineHeight: 1.2 }}>
          R$ {brl(card.price)}
        </Typography>
        {card.price_per_sqm !== null && (
          <Typography variant="body2" color="text.secondary">
            R$ {brl(card.price_per_sqm)}/m²
          </Typography>
        )}
      </Stack>
      <Typography variant="body2" sx={{ mt: 0.5, fontWeight: 600 }}>
        {card.neighborhood} · {typeLabel(card.property_type)}
      </Typography>
      <Typography variant="body2" color="text.secondary">
        {intOrDash(card.bedrooms)} q · {intOrDash(card.bathrooms)} ban · {intOrDash(card.parking)}{' '}
        vaga · {intOrDash(card.area_usable)} m²
        {card.area_land ? ` · terreno ${intOrDash(card.area_land)} m²` : ''}
      </Typography>
    </Box>
  );
}

interface DeckCardActionsProps {
  busy: boolean;
  onDecide: Callback<[TriageDecision]>;
}

function decisionText(decision: TriageDecision): { label: string; title: string } {
  if (decision === 'no') return { label: 'Não', title: 'Não (←)' };
  if (decision === 'maybe') return { label: 'Talvez', title: 'Talvez (Shift+↑)' };
  return { label: 'Interessa', title: 'Interessa (→)' };
}

function DeckCardActions({ busy, onDecide }: Readonly<DeckCardActionsProps>) {
  return (
    <Box
      className="deck-actions"
      sx={{
        flex: '0 0 auto',
        display: 'grid',
        gridTemplateColumns: 'repeat(3, 1fr)',
        gap: 1,
        px: 1.5,
        pt: 1.25,
        pb: 1.75,
      }}
    >
      {DECISIONS.map((decision) => {
        const text = decisionText(decision);
        return (
          <Button
            key={decision}
            variant="outlined"
            data-decision={decision}
            disabled={busy}
            aria-label={text.label}
            title={text.title}
            onClick={() => {
              onDecide(decision);
            }}
            sx={{
              minWidth: 0,
              height: 48,
              p: 0,
              borderColor: 'divider',
              ...decisionButtonSx(decision),
            }}
          >
            <DecisionIcon decision={decision} />
          </Button>
        );
      })}
    </Box>
  );
}

interface DeckCardProps {
  card: Card;
  index: number;
  total: number;
  active: boolean;
  failed: boolean;
  busy: boolean;
  activeCardRef: RefObject<DomForm | null>;
  suppressClickRef: RefObject<number>;
  onDecide: Callback<[Card, TriageDecision, DomForm | null]>;
}

export function DeckCard({
  card,
  index,
  total,
  active,
  failed,
  busy,
  activeCardRef,
  suppressClickRef,
  onDecide,
}: Readonly<DeckCardProps>) {
  const remaining = total - index;

  return (
    <Box
      component="form"
      ref={active ? activeCardRef : undefined}
      className={`deck-card${active ? ' is-active' : ''}${failed ? ' card-failed' : ''}`}
      data-id={card.id}
      data-href={`/imovel/${card.id}`}
      data-remaining={remaining}
      sx={{
        position: 'absolute',
        inset: 0,
        display: 'flex',
        flexDirection: 'column',
        overflow: 'hidden',
        bgcolor: 'background.paper',
        border: 1,
        borderColor: 'divider',
        borderRadius: '14px',
        boxShadow: '0 10px 30px #e2e8f0',
        transform: 'translate3d(0, 20px, 0) scale(.92)',
        transformOrigin: '50% 100%',
        pointerEvents: 'none',
        touchAction: 'pan-y',
        userSelect: 'none',
        WebkitTapHighlightColor: 'transparent',
        willChange: 'transform',
        '&:nth-of-type(3)': {
          zIndex: 1,
          transform: 'translate3d(0, 20px, 0) scale(.92)',
        },
        '&:nth-of-type(2)': {
          zIndex: 2,
          transform: 'translate3d(0, 10px, 0) scale(.96)',
        },
        '&.is-active': {
          zIndex: 10,
          touchAction: 'none',
          transform: 'translate3d(0, 0, 0) scale(1)',
          cursor: 'grab',
          pointerEvents: 'auto',
        },
        '&.dragging': { cursor: 'grabbing', transition: 'none' },
        '&.drag-right[data-decision="yes"]': {
          boxShadow: '0 0 0 3px #15803d, 0 18px 38px #dcfce7',
          opacity: 0.94,
        },
        '&.drag-left[data-decision="no"]': {
          boxShadow: '0 0 0 3px #475569, 0 18px 38px #e2e8f0',
          opacity: 0.94,
        },
        '&.drag-up[data-decision="maybe"]': {
          boxShadow: '0 0 0 3px #b45309, 0 18px 38px #fef3c7',
          opacity: 0.94,
        },
        '&.flying': { transition: 'transform 240ms ease-in, opacity 240ms ease-in' },
        '&.fly-right': { transform: 'translate3d(120%, 0, 0) rotate(12deg)', opacity: 0 },
        '&.fly-left': { transform: 'translate3d(-120%, 0, 0) rotate(-12deg)', opacity: 0 },
        '&.fly-up': { transform: 'translate3d(0, -120%, 0) rotate(0)', opacity: 0 },
        '&.snap-back': { transition: 'transform 220ms cubic-bezier(.2, .8, .2, 1)' },
        '&.card-failed': {
          border: 2,
          borderColor: 'error.main',
          boxShadow: '0 0 0 3px rgba(220, 38, 38, 0.15)',
          animation: `${shake} 320ms ease-in-out`,
        },
        '@media (prefers-reduced-motion: reduce)': {
          transition: 'none',
          animation: 'none',
        },
      }}
    >
      <MuiLink
        className="deck-main"
        component={RouterLink}
        to={`/imovel/${card.id}`}
        underline="none"
        color="inherit"
        onClick={(event) => {
          if (Date.now() < suppressClickRef.current) event.preventDefault();
        }}
        sx={{
          display: 'flex',
          flex: '1 1 auto',
          flexDirection: 'column',
          minHeight: 0,
        }}
      >
        <Box
          className="media"
          sx={{
            flex: '1 1 auto',
            display: 'block',
            position: 'relative',
            minHeight: 0,
            overflow: 'hidden',
            bgcolor: 'grey.200',
          }}
        >
          <Box
            component="img"
            className="deck-photo"
            draggable={false}
            src={card.photo_large_url || '/static/placeholder.svg'}
            alt=""
            fetchPriority={active ? 'high' : 'low'}
            onDragStart={(event) => {
              event.preventDefault();
            }}
            onError={handleImageFallback}
            sx={{
              width: '100%',
              height: '100%',
              minHeight: 0,
              objectFit: 'cover',
              bgcolor: 'grey.200',
            }}
          />
          <Chip
            label={card.source_id}
            size="small"
            sx={{ ...mediaOverlayChipSx, left: 8, bottom: 8 }}
          />
          {card.sources_count > 1 && (
            <Chip
              label={`${card.sources_count} sites`}
              size="small"
              sx={{
                ...mediaOverlayChipSx,
                right: 8,
                bottom: 8,
                bgcolor: 'rgba(29, 78, 216, 0.9)',
              }}
            />
          )}
        </Box>
        <DeckCardBody card={card} />
      </MuiLink>
      <DeckCardActions
        busy={busy}
        onDecide={(decision) => {
          onDecide(card, decision, active ? activeCardRef.current : null);
        }}
      />
    </Box>
  );
}
