import type { SyntheticEvent } from 'react';
import {
  Box,
  Card,
  CardContent,
  CardMedia,
  Chip,
  Link as MuiLink,
  Stack,
  Tooltip,
  Typography,
} from '@mui/material';
import { AppButton as Button } from './controls';
import CloseRoundedIcon from '@mui/icons-material/CloseRounded';
import FavoriteBorderRoundedIcon from '@mui/icons-material/FavoriteBorderRounded';
import StarBorderRoundedIcon from '@mui/icons-material/StarBorderRounded';
import { Link as RouterLink } from 'react-router-dom';
import type { DomImage } from '../dom';
import { brl, intOrDash, typeLabel } from '../format';
import type { Card as CardData, Interested, TriageDecision } from '../types';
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
      <Chip label={sourceId} size="small" />
      {count > 1 && <Chip label={`${count} sites`} size="small" />}
    </>
  );
}

function PriceDropBadge({ drop }: Readonly<{ drop: number | null }>) {
  if (drop === null || drop <= 0) return null;
  return <Chip size="small" label={`↓ R$ ${brl(drop)}`} />;
}

function Ppm2Badge({ delta }: Readonly<{ delta: number | null }>) {
  if (delta === null || delta >= -5) return null;
  return <Chip size="small" label={`${Math.abs(Math.round(delta))}% abaixo`} />;
}

function FlagBadges({ card }: Readonly<{ card: CardData }>) {
  return (
    <>
      {card.has_notes && <Chip size="small" label="nota" title={card.notes_preview} />}
      {!card.is_active && <Chip size="small" label="fora do ar" />}
      {card.is_stale && <Chip size="small" label="antigo" />}
    </>
  );
}

function CardBadges({ card }: Readonly<{ card: CardData }>) {
  return (
    <Stack direction="row" spacing={0.5} sx={{ flexWrap: 'wrap', mb: 1 }}>
      <SourceBadges sourceId={card.source_id} count={card.sources_count} />
      {card.interested && <Chip size="small" label={pickedLabel(card.interested)} />}
      {card.is_new && <Chip size="small" label="novo" />}
      <PriceDropBadge drop={card.price_drop} />
      <Ppm2Badge delta={card.ppm2_delta_pct} />
      <FlagBadges card={card} />
    </Stack>
  );
}

function CardBody({ card }: Readonly<{ card: CardData }>) {
  return (
    <CardContent>
      <CardBadges card={card} />
      <Stack direction="row" spacing={1} sx={{ alignItems: 'baseline', flexWrap: 'wrap' }}>
        <Typography variant="h6" component="strong">
          R$ {brl(card.price)}
        </Typography>
        {card.price_per_sqm !== null && (
          <Typography variant="body2">
            R$ {brl(card.price_per_sqm)}/m²
          </Typography>
        )}
      </Stack>
      {card.title && (
        <Typography variant="body2" noWrap>
          {card.title}
        </Typography>
      )}
      <Typography variant="body2">
        {card.neighborhood} · {typeLabel(card.property_type)}
      </Typography>
      <Typography variant="body2">
        {intOrDash(card.bedrooms)} q · {intOrDash(card.bathrooms)} ban · {intOrDash(card.parking)}{' '}
        {card.parking === 1 ? 'vaga' : 'vagas'} · {intOrDash(card.area_usable)} m²
        {card.area_land ? ` · terreno ${intOrDash(card.area_land)} m²` : ''}
      </Typography>
      {card.missing.length > 0 && (
        <Typography variant="body2">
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
        gap: 1,
        px: 2,
        pb: 2,
      }}
    >
      {DECISIONS.map((decision) => (
        <Tooltip key={decision} title={decisionLabel(decision)}>
          <Button
            variant={card.interested === decision ? 'contained' : 'outlined'}
            data-decision={decision}
            data-listing-id={card.id}
            disabled={busy}
            aria-label={decisionLabel(decision)}
            aria-pressed={card.interested === decision}
            onClick={(event) => {
              event.stopPropagation();
              onDecide(decision);
            }}
            sx={{ minWidth: 0 }}
          >
            <DecisionIcon decision={decision} />
          </Button>
        </Tooltip>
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
      id={`card-${card.id}`}
      data-href={`/imovel/${card.id}`}
      sx={{
        overflow: 'hidden',
        transition: 'border-color 150ms ease, box-shadow 150ms ease, transform 150ms ease',
        '&:hover': {
          borderColor: 'primary.main',
          boxShadow: '0 8px 24px rgba(0, 0, 0, 0.12)',
          transform: 'translateY(-2px)',
        },
      }}
    >
      <MuiLink
        component={RouterLink}
        to={`/imovel/${card.id}`}
        underline="none"
        color="inherit"
        sx={{ display: 'block' }}
      >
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
        <CardBody card={card} />
      </MuiLink>
      <CardActions card={card} busy={busy} onDecide={onDecide} />
    </Card>
  );
}
