import type { SyntheticEvent } from 'react';
import {
  Box,
  Button,
  Card,
  CardContent,
  CardMedia,
  Chip,
  Link as MuiLink,
  Stack,
  Typography,
} from '@mui/material';
import CloseRoundedIcon from '@mui/icons-material/CloseRounded';
import FavoriteBorderRoundedIcon from '@mui/icons-material/FavoriteBorderRounded';
import StarBorderRoundedIcon from '@mui/icons-material/StarBorderRounded';
import { Link as RouterLink } from 'react-router-dom';
import type { DomImage } from '../dom';
import { brl, intOrDash, typeLabel } from '../format';
import type { Card as CardData, Interested, TriageDecision } from '../types';
import { decisionButtonSx, mediaOverlayChipSx } from '../ui';
import type { Callback } from '../callbacks';

const DECISIONS = ['no', 'maybe', 'yes'] as const;

export function handleImageFallback(event: SyntheticEvent<DomImage>): void {
  const image = event.currentTarget;
  if (!image.src.endsWith('/static/placeholder.svg')) {
    image.src = '/static/placeholder.svg';
  }
}

function pickedLabel(interested: Interested): string {
  if (interested === 'yes') return 'interessa';
  if (interested === 'maybe') return 'talvez';
  return 'não';
}

function decisionLabel(decision: TriageDecision): string {
  if (decision === 'no') return 'Não';
  if (decision === 'maybe') return 'Talvez';
  return 'Interessa';
}

function DecisionIcon({ decision }: Readonly<{ decision: TriageDecision }>) {
  if (decision === 'no') return <CloseRoundedIcon />;
  if (decision === 'maybe') return <StarBorderRoundedIcon />;
  return <FavoriteBorderRoundedIcon />;
}

function SourceBadges({ sourceId, count }: Readonly<{ sourceId: string; count: number }>) {
  return (
    <>
      <Chip
        label={sourceId}
        size="small"
        sx={{ ...mediaOverlayChipSx, left: 8, bottom: 8 }}
      />
      {count > 1 && (
        <Chip
          label={`${count} sites`}
          size="small"
          sx={{
            ...mediaOverlayChipSx,
            right: 8,
            bottom: 8,
            bgcolor: 'rgba(29, 78, 216, 0.9)',
          }}
        />
      )}
    </>
  );
}

function CardBadges({ card }: Readonly<{ card: CardData }>) {
  const drop = card.price_drop;
  return (
    <>
      <SourceBadges sourceId={card.source_id} count={card.sources_count} />
      <Stack
        direction="row"
        sx={{ gap: 0.5, flexWrap: 'wrap', position: 'absolute', top: 8, left: 8, right: 8 }}
      >
        {card.interested && (
          <Chip
            size="small"
            label={pickedLabel(card.interested)}
            color={
              card.interested === 'yes'
                ? 'success'
                : card.interested === 'maybe'
                  ? 'warning'
                  : 'default'
            }
            sx={{ fontWeight: 700 }}
          />
        )}
        {card.is_new && <Chip size="small" label="novo" color="success" />}
        {drop !== null && drop > 0 && (
          <Chip size="small" label={`↓ R$ ${brl(drop)}`} color="warning" />
        )}
        {card.ppm2_delta_pct !== null && card.ppm2_delta_pct < -5 && (
          <Chip
            size="small"
            label={`${Math.abs(Math.round(card.ppm2_delta_pct))}% abaixo`}
            color="warning"
          />
        )}
        {card.has_notes && <Chip size="small" label="nota" color="primary" title={card.notes_preview} />}
        {!card.is_active && <Chip size="small" label="fora do ar" />}
        {card.is_stale && <Chip size="small" label="antigo" />}
      </Stack>
    </>
  );
}

function CardBody({ card }: Readonly<{ card: CardData }>) {
  return (
    <CardContent sx={{ px: 1.5, pt: 1.25, pb: 0.5, '&:last-child': { pb: 0.5 } }}>
      <Stack direction="row" spacing={1} sx={{ alignItems: 'baseline', flexWrap: 'wrap' }}>
        <Typography component="strong" sx={{ fontSize: 20, fontWeight: 700 }}>
          R$ {brl(card.price)}
        </Typography>
        {card.price_per_sqm !== null && (
          <Typography variant="body2" color="text.secondary">
            R$ {brl(card.price_per_sqm)}/m²
          </Typography>
        )}
      </Stack>
      <Typography variant="body2" sx={{ mt: 0.25, fontWeight: 600 }}>
        {card.neighborhood} · {typeLabel(card.property_type)}
      </Typography>
      <Typography variant="body2" color="text.secondary">
        {intOrDash(card.bedrooms)} q · {intOrDash(card.bathrooms)} ban · {intOrDash(card.parking)}{' '}
        vaga · {intOrDash(card.area_usable)} m²
        {card.area_land ? ` · terreno ${intOrDash(card.area_land)} m²` : ''}
      </Typography>
      {card.missing.length > 0 && (
        <Typography variant="body2" color="text.secondary">
          Falta: {card.missing.join(', ')}
        </Typography>
      )}
    </CardContent>
  );
}

interface CardActionsProps {
  card: CardData;
  busy: boolean;
  onDecide: Callback<[TriageDecision]>;
}

function CardActions({ card, busy, onDecide }: Readonly<CardActionsProps>) {
  return (
    <Box
      sx={{
        display: 'grid',
        gridTemplateColumns: 'repeat(3, 1fr)',
        gap: 0.75,
        px: 1.5,
        pt: 1,
        pb: 1.5,
      }}
    >
      {DECISIONS.map((decision) => (
        <Button
          key={decision}
          variant="outlined"
          data-decision={decision}
          data-listing-id={card.id}
          disabled={busy}
          aria-label={decisionLabel(decision)}
          title={decisionLabel(decision)}
          onClick={(event) => {
            event.stopPropagation();
            onDecide(decision);
          }}
          sx={{ minWidth: 0, px: 1, py: 1, ...decisionButtonSx(decision) }}
        >
          <DecisionIcon decision={decision} />
        </Button>
      ))}
    </Box>
  );
}

interface ListingCardProps {
  card: CardData;
  busy: boolean;
  onDecide: Callback<[TriageDecision]>;
}

export function ListingCard({ card, busy, onDecide }: Readonly<ListingCardProps>) {
  const open = card.photo_url || '/static/placeholder.svg';

  return (
    <Card
      variant="outlined"
      className="card"
      id={`card-${card.id}`}
      data-href={`/imovel/${card.id}`}
      sx={{ overflow: 'hidden' }}
    >
      <MuiLink
        component={RouterLink}
        to={`/imovel/${card.id}`}
        underline="none"
        color="inherit"
        sx={{ display: 'block' }}
      >
        <Box className="media" sx={{ position: 'relative', bgcolor: 'grey.200' }}>
          <CardMedia
            component="img"
            image={open}
            alt={card.title || 'Foto do imóvel'}
            loading="lazy"
            width={640}
            height={480}
            onError={handleImageFallback}
            sx={{ width: '100%', aspectRatio: '4 / 3', objectFit: 'cover' }}
          />
          <CardBadges card={card} />
        </Box>
        <CardBody card={card} />
      </MuiLink>
      <CardActions card={card} busy={busy} onDecide={onDecide} />
    </Card>
  );
}
