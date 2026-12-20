import type { FormEvent } from 'react';
import {
  Box,
  Button,
  Chip,
  Link as MuiLink,
  MenuItem,
  Paper,
  Stack,
  TextField,
  Typography,
} from '@mui/material';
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
import { decisionButtonSx, sectionPaperSx } from '../ui';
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
    <MuiLink
      className="back"
      href="/novos"
      underline="none"
      onClick={(event) => {
        event.preventDefault();
        onBack();
      }}
      sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.5, mb: 1, fontSize: 14 }}
    >
      <ArrowBackRoundedIcon fontSize="small" /> voltar
    </MuiLink>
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
    <Stack
      direction="row"
      spacing={1}
      id="triage-buttons"
      className="detail-actions"
      sx={{ mb: 1.5 }}
    >
      {DECISIONS.map((decision) => (
        <Button
          key={decision}
          variant="outlined"
          className={interested === decision ? 'active' : undefined}
          data-decision={decision}
          data-listing-id={listingId}
          disabled={busy}
          aria-pressed={interested === decision}
          aria-label={decisionLabel(decision)}
          title={decisionLabel(decision)}
          onClick={() => {
            onDecide(decision);
          }}
          sx={{
            flex: 1,
            minWidth: 0,
            py: 1,
            ...decisionButtonSx(decision),
            ...(interested === decision ? { outline: '2px solid currentColor', outlineOffset: 1 } : {}),
          }}
        >
          <DecisionIcon decision={decision} />
        </Button>
      ))}
    </Stack>
  );
}

export function Gallery({ photos }: Readonly<{ photos: string[] }>) {
  if (photos.length === 0) {
    return (
      <Box
        className="gallery"
        sx={{
          display: 'flex',
          gap: 1,
          overflowX: 'auto',
          scrollSnapType: 'x mandatory',
          borderRadius: '14px',
          bgcolor: 'grey.200',
          mb: 1.5,
        }}
      >
        <Box
          component="img"
          src="/static/placeholder.svg"
          alt=""
          width={900}
          height={675}
          sx={{
            flex: '0 0 88%',
            width: '88%',
            aspectRatio: '4 / 3',
            objectFit: 'cover',
            scrollSnapAlign: 'center',
            borderRadius: '14px',
            display: 'block',
          }}
        />
      </Box>
    );
  }
  return (
    <Box
      className="gallery"
      sx={{
        display: 'flex',
        gap: 1,
        overflowX: 'auto',
        scrollSnapType: 'x mandatory',
        borderRadius: '14px',
        bgcolor: 'grey.200',
        mb: 1.5,
      }}
    >
      {photos.slice(0, 12).map((photo) => (
        <Box
          component="img"
          key={photo}
          src={imageProxyUrl(photo, 900)}
          alt=""
          loading="lazy"
          width={900}
          height={675}
          onError={handleImageFallback}
          sx={{
            flex: '0 0 88%',
            width: '88%',
            aspectRatio: '4 / 3',
            objectFit: 'cover',
            scrollSnapAlign: 'center',
            borderRadius: '14px',
            display: 'block',
          }}
        />
      ))}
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
      className="facts"
      sx={{
        listStyle: 'none',
        m: 0,
        mb: 1.5,
        p: 0,
        display: 'grid',
        gridTemplateColumns: { xs: '1fr', sm: '1fr 1fr' },
        gap: '1px',
        bgcolor: 'divider',
        border: 1,
        borderColor: 'divider',
        borderRadius: '14px',
        overflow: 'hidden',
      }}
    >
      {items.map(([label, value]) => (
        <Box
          component="li"
          key={label}
          sx={{
            bgcolor: 'background.paper',
            px: 1.5,
            py: 1.25,
            display: 'flex',
            justifyContent: 'space-between',
            gap: 1,
          }}
        >
          <Typography variant="body2" color="text.secondary">
            {label}
          </Typography>
          <Typography variant="body2" component="b" sx={{ fontWeight: 600, textAlign: 'right' }}>
            {value}
          </Typography>
        </Box>
      ))}
    </Box>
  );
}

export function GroupSection({ group }: Readonly<{ group: GroupListing[] }>) {
  if (group.length === 0) return null;
  return (
    <Paper component="section" variant="outlined" sx={{ ...sectionPaperSx, mb: 1.5 }}>
      <Typography variant="h2" component="h2" sx={{ mb: 1 }}>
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
              sx={{
                flexWrap: 'wrap',
                alignItems: 'center',
                py: 1,
                borderBottom: 1,
                borderColor: 'divider',
                '&:last-child': { borderBottom: 0, pb: 0 },
              }}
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
    <Paper component="section" variant="outlined" sx={{ ...sectionPaperSx, mb: 1.5 }}>
      <Typography variant="h2" component="h2" sx={{ mb: 1 }}>
        Histórico de preço
      </Typography>
      <Stack component="ul" spacing={1} sx={{ listStyle: 'none', m: 0, p: 0 }}>
        {history.map((point, index) => (
          <Stack
            component="li"
            key={`${point.seen_at ?? ''}-${index}`}
            direction="row"
            spacing={1}
            sx={{
              alignItems: 'center',
              justifyContent: 'space-between',
              py: 1,
              borderBottom: 1,
              borderColor: 'divider',
              '&:last-child': { borderBottom: 0, pb: 0 },
            }}
          >
            <Typography variant="body2">{formatDate(point.seen_at, tz)}</Typography>
            <Typography variant="body2" component="b" sx={{ fontWeight: 600 }}>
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
    <Paper component="section" variant="outlined" sx={{ ...sectionPaperSx, mb: 1.5 }}>
      <Typography variant="h2" component="h2" sx={{ mb: 1 }}>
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
      <Box component="form" onSubmit={onSearch}>
        <TextField
          name="mesclar_busca"
          label="Buscar anúncio para mesclar"
          placeholder="Título ou endereço"
          value={mergeInput}
          required
          slotProps={{ htmlInput: { maxLength: 120 } }}
          onChange={(event) => {
            onMergeInput(event.target.value);
          }}
        />
        <Button variant="outlined" color="inherit" type="submit" sx={{ mt: 1 }}>
          Buscar
        </Button>
      </Box>
      {mergeTargets.length > 0 ? (
        <Box component="form" onSubmit={onMerge} sx={{ mt: 1.5 }}>
          <TextField
            select
            name="target_id"
            label="Anúncio para mesclar"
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
          <Button variant="outlined" color="inherit" type="submit" sx={{ mt: 1 }}>
            Mesclar
          </Button>
        </Box>
      ) : (
        mergeSearch && <Typography sx={{ mt: 1 }}>Nenhum outro anúncio encontrado.</Typography>
      )}
    </Paper>
  );
}
