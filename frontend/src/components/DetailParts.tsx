import { useState, type FormEvent, type UIEvent } from 'react';
import {

  Box,
  Chip,
  Link as MuiLink,
  MenuItem,
  Paper,
  Stack,
  TextField,
  Tooltip,
  Typography,
} from '@mui/material';
import { AppButton as Button } from './controls';
import ArrowBackRoundedIcon from '@mui/icons-material/ArrowBackRounded';
import CloseRoundedIcon from '@mui/icons-material/CloseRounded';
import FavoriteBorderRoundedIcon from '@mui/icons-material/FavoriteBorderRounded';
import StarBorderRoundedIcon from '@mui/icons-material/StarBorderRounded';
import { handleImageFallback } from './Card';
import {
  areaOrDash,
  brl,
  brlOrDash,
  formatDate,
  formatDateTime,
  imageProxyUrl,
  intOrDash,
  safeHttpUrl,
} from '../format';
import type {
  DetailResponse,
  GroupListing,
  ListingDetail as ListingDetailData,
  MergeTarget,
  PricePoint,
  TriageDecision,
  TriageInfo,
} from '../types';
import type { Callback } from '../callbacks';

const DECISIONS: readonly TriageDecision[] = ['no', 'maybe', 'yes'];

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

interface BackLinkProps {
  onBack: () => void;
}

export function BackLink({ onBack }: Readonly<BackLinkProps>) {
  return (
    <Button
      href="/novos"
      startIcon={<ArrowBackRoundedIcon />}
      onClick={(event) => {
        event.preventDefault();
        onBack();
      }}
      sx={{ mb: 1 }}
    >
      voltar
    </Button>
  );
}

interface TriageButtonsProps {
  listingId: number;
  interested: TriageInfo['interested'];
  busy: boolean;
  onDecide: Callback<[TriageDecision]>;
}

export function TriageButtons({ listingId, interested, busy, onDecide }: Readonly<TriageButtonsProps>) {
  return (
    <Box
      id="triage-buttons"
      sx={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 1, mb: 2 }}
    >
      {DECISIONS.map((decision) => (
        <Tooltip key={decision} title={decisionLabel(decision)}>
          <Button
            variant={interested === decision ? 'contained' : 'outlined'}
            data-decision={decision}
            data-listing-id={listingId}
            disabled={busy}
            aria-pressed={interested === decision}
            aria-label={decisionLabel(decision)}
            onClick={() => {
              onDecide(decision);
            }}
          >
            <DecisionIcon decision={decision} />
          </Button>
        </Tooltip>
      ))}
    </Box>
  );
}

function galleryCounterLabel(count: number, index: number): string {
  if (count === 0) return 'Sem fotos';
  if (count === 1) return '1 foto';
  return `${index + 1} / ${count}`;
}

export function Gallery({ photos }: Readonly<{ photos: string[] }>) {
  const visible = photos.slice(0, 12);
  const [current, setCurrent] = useState(0);
  const count = visible.length;
  const activeIndex = count > 0 ? Math.min(current, count - 1) : 0;
  const counterLabel = galleryCounterLabel(count, activeIndex);
  const handleScroll = (event: UIEvent<HTMLDivElement>) => {
    const track = event.currentTarget;
    const first = track.firstElementChild;
    if (!first) return;
    const step = first.getBoundingClientRect().width + 8;
    if (step <= 0) return;
    const next = Math.round(track.scrollLeft / step);
    setCurrent(Math.max(0, Math.min(count - 1, next)));
  };
  const sx = {
    flex: '0 0 88%',
    width: '88%',
    aspectRatio: '4 / 3',
    objectFit: 'cover' as const,
    scrollSnapAlign: 'center' as const,
    display: 'block',
  };
  return (
    <Box sx={{ mb: 2 }}>
      <Stack direction="row" sx={{ justifyContent: 'flex-end', mb: 1 }}>
        <Chip size="small" label={counterLabel} />
      </Stack>
      {count === 0 ? (
        <Box
          sx={{
            display: 'flex',
            gap: 1,
            overflowX: 'auto',
            scrollSnapType: 'x mandatory',
          }}
        >
          <Box
            component="img"
            src="/static/placeholder.svg"
            alt=""
            width={900}
            height={675}
            sx={sx}
          />
        </Box>
      ) : (
        <Box
          onScroll={handleScroll}
          sx={{
            display: 'flex',
            gap: 1,
            overflowX: 'auto',
            scrollSnapType: 'x mandatory',
          }}
        >
          {visible.map((photo) => (
            <Box
              component="img"
              key={photo}
              src={imageProxyUrl(photo, 900)}
              alt=""
              loading="lazy"
              width={900}
              height={675}
              onError={handleImageFallback}
              sx={sx}
            />
          ))}
        </Box>
      )}
    </Box>
  );
}

interface FactsProps {
  listing: ListingDetailData;
  triage: TriageInfo;
  detail: DetailResponse['detail'];
  tz: string;
}

export function Facts({ listing, triage, detail, tz }: Readonly<FactsProps>) {
  const condo = detail?.condo_fee ?? listing.condo_fee;
  const iptu = detail?.iptu ?? listing.iptu;
  const land = detail?.area_land ?? listing.area_land;
  const areaLabel = listing.property_type === 'apartment' ? 'Área útil' : 'Área da casa';
  const items: [string, string][] = [
    [areaLabel, areaOrDash(listing.area_usable)],
    ['Terreno', areaOrDash(land)],
    ['Quartos', intOrDash(listing.bedrooms)],
    ['Banheiros', intOrDash(listing.bathrooms)],
    ['Vagas', intOrDash(listing.parking)],
    ['Condomínio', condo ? brlOrDash(condo) : '—'],
    ['IPTU', iptu ? brlOrDash(iptu) : '—'],
    ['Fonte', listing.source_id],
    ['Inserido', formatDateTime(listing.first_seen_at, tz)],
  ];
  if (triage.classified_at) {
    items.push(['Classificado', formatDateTime(triage.classified_at, tz)]);
  }
  return (
    <Box
      component="ul"
      sx={{
        listStyle: 'none',
        m: 0,
        mb: 2,
        p: 0,
        display: 'grid',
        gridTemplateColumns: { xs: '1fr', sm: '1fr 1fr' },
        gap: 1,
      }}
    >
      {items.map(([label, value]) => (
        <Paper
          component="li"
          variant="outlined"
          key={label}
          sx={{ px: 2, py: 1.5, display: 'flex', justifyContent: 'space-between', gap: 1 }}
        >
          <Typography variant="body2">
            {label}
          </Typography>
          <Typography variant="body2" component="b">
            {value}
          </Typography>
        </Paper>
      ))}
    </Box>
  );
}

export function GroupSection({ group }: Readonly<{ group: GroupListing[] }>) {
  if (group.length === 0) return null;
  return (
    <Paper component="section" variant="outlined" sx={{ p: 2, mb: 2 }}>
      <Typography variant="h6" component="h2">
        Também anunciado em
      </Typography>
      <Stack component="ul" spacing={1} sx={{ listStyle: 'none', m: 0, p: 0 }}>
        {group.map((other) => {
          const url = safeHttpUrl(other.url);
          return (
            <Stack
              component="li"
              key={other.id}
              direction="row"
              spacing={1}
              useFlexGap
              sx={{ flexWrap: 'wrap', alignItems: 'center' }}
            >
              <Chip label={other.source_id} size="small" />
              <Typography variant="body2" sx={{ whiteSpace: 'nowrap' }}>
                R$ {brl(other.price)}
              </Typography>
              {other.price_per_sqm && (
                <Typography variant="body2" sx={{ whiteSpace: 'nowrap' }}>
                  {brl(other.price_per_sqm)}/m²
                </Typography>
              )}
              {other.area_usable && (
                <Typography variant="body2" sx={{ whiteSpace: 'nowrap' }}>
                  {intOrDash(other.area_usable)} m²
                </Typography>
              )}
              {url !== '#' && (
                <MuiLink href={url} target="_blank" rel="noopener" sx={{ ml: 'auto' }}>
                  abrir ↗
                </MuiLink>
              )}
            </Stack>
          );
        })}
      </Stack>
    </Paper>
  );
}

export function HistorySection({ history, tz }: Readonly<{ history: PricePoint[]; tz: string }>) {
  if (history.length <= 1) return null;
  return (
    <Paper component="section" variant="outlined" sx={{ p: 2, mb: 2 }}>
      <Typography variant="h6" component="h2">
        Histórico de preço
      </Typography>
      <Stack component="ul" spacing={1} sx={{ listStyle: 'none', m: 0, p: 0 }}>
        {history.map((point) => (
          <Stack
            component="li"
            key={`${point.seen_at ?? 'sem-data'}-${point.price ?? 'sem-preco'}`}
            direction="row"
            spacing={1}
            sx={{ alignItems: 'center', justifyContent: 'space-between' }}
          >
            <Typography variant="body2">{formatDate(point.seen_at, tz)}</Typography>
            <Typography variant="body2" component="b">
              R$ {brl(point.price)}
            </Typography>
          </Stack>
        ))}
      </Stack>
    </Paper>
  );
}

interface GroupCorrectionProps {
  listing: ListingDetailData;
  hasGroup: boolean;
  mergeSearch: string;
  mergeTargets: MergeTarget[];
  mergeInput: string;
  mergeTargetId: string;
  onMergeInput: Callback<[string]>;
  onSearch: Callback<[FormEvent]>;
  onMerge: Callback<[FormEvent]>;
  onSplit: () => void;
  onReset: () => void;
  onSelectTarget: Callback<[string]>;
}

export function GroupCorrection({
  listing,
  hasGroup,
  mergeSearch,
  mergeTargets,
  mergeInput,
  mergeTargetId,
  onMergeInput,
  onSearch,
  onMerge,
  onSplit,
  onReset,
  onSelectTarget,
}: Readonly<GroupCorrectionProps>) {
  return (
    <Paper component="section" variant="outlined" sx={{ p: 2, mb: 2 }}>
      <Typography variant="h6" component="h2">
        Corrigir agrupamento
      </Typography>
      <Stack direction="row" spacing={1} sx={{ flexWrap: 'wrap', mb: 1 }}>
        {hasGroup && (
          <Button size="small" onClick={onSplit}>
            separar este anúncio
          </Button>
        )}
        {listing.group_key_override && (
          <Button size="small" onClick={onReset}>
            desfazer correção
          </Button>
        )}
      </Stack>
      <Box
        component="form"
        onSubmit={onSearch}
        sx={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-start' }}
      >
        <TextField
          name="mesclar_busca"
          label="Buscar anúncio para mesclar"
          placeholder="Título ou endereço"
          fullWidth
          value={mergeInput}
          required
          slotProps={{ htmlInput: { maxLength: 120 } }}
          onChange={(event) => {
            onMergeInput(event.target.value);
          }}
        />
        <Button variant="outlined" type="submit" sx={{ mt: 1 }}>
          Buscar
        </Button>
      </Box>
      {mergeTargets.length > 0 ? (
        <Box component="form" onSubmit={onMerge} sx={{ mt: 2 }}>
          <TextField
            select
            name="target_id"
            label="Anúncio para mesclar"
            fullWidth
            required
            value={mergeTargetId}
            onChange={(event) => {
              onSelectTarget(event.target.value);
            }}
          >
            <MenuItem value="">Selecione um anúncio</MenuItem>
            {mergeTargets.map((other) => (
              <MenuItem key={other.id} value={String(other.id)}>
                #{other.id} — {other.title} · {other.source_id}
              </MenuItem>
            ))}
          </TextField>
          <Button variant="outlined" type="submit" sx={{ mt: 1 }}>
            Mesclar
          </Button>
        </Box>
      ) : (
        mergeSearch && <Typography sx={{ mt: 1 }}>Nenhum outro anúncio encontrado.</Typography>
      )}
    </Paper>
  );
}
