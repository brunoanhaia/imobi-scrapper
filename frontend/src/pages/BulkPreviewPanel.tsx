import { Alert, Chip, Paper, Stack, Typography } from '@mui/material';
import { AppButton as Button } from '../components/AppButton';
import { areaOrDash, brlOrDash, typeLabel } from '../format';
import type { BulkPreview, FiltersPayload } from '../types';

interface BulkPreviewPanelProps {
  preview: BulkPreview;
  error: string | null;
  busy: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}

// Labels keep their declaration order: price/size, targeting, flags.
function priceAndSizeLabels(filters: FiltersPayload): string[] {
  const labels: string[] = [];
  if (filters.min_price) labels.push(`Preço mín.: ${brlOrDash(filters.min_price)}`);
  if (filters.max_price) labels.push(`Preço máx.: ${brlOrDash(filters.max_price)}`);
  if (filters.bedrooms) labels.push(`Quartos: ${filters.bedrooms}+`);
  if (filters.parking) labels.push(`Vagas: ${filters.parking}+`);
  if (filters.area_min) labels.push(`Área útil: ${areaOrDash(filters.area_min)}`);
  if (filters.land_min) labels.push(`Terreno: ${areaOrDash(filters.land_min)}`);
  if (filters.max_ppm2) labels.push(`R$/m² máx.: ${brlOrDash(filters.max_ppm2)}/m²`);
  return labels;
}

function targetingLabels(filters: FiltersPayload): string[] {
  const labels: string[] = [];
  if (filters.property_type) labels.push(`Tipo: ${typeLabel(filters.property_type)}`);
  if (filters.source_id) labels.push(`Fonte: ${filters.source_id}`);
  if (filters.neighborhoods.length > 0) {
    labels.push(`Bairros: ${filters.neighborhoods.join(', ')}`);
  }
  if (filters.q) labels.push(`Busca: ${filters.q}`);
  return labels;
}

function flagLabels(filters: FiltersPayload): string[] {
  const labels: string[] = [];
  if (filters.has_drop) labels.push('Com queda de preço');
  if (filters.new_only) labels.push('Novos (48 h)');
  if (filters.complete_only) labels.push('Dados completos');
  return labels;
}

function activeFilterLabels(filters?: FiltersPayload): string[] {
  if (!filters) return [];
  return [...priceAndSizeLabels(filters), ...targetingLabels(filters), ...flagLabels(filters)];
}

function FilterSummary({ preview }: Readonly<{ preview: BulkPreview }>) {
  if (preview.filters === undefined) {
    return (
      <Alert severity="warning" sx={{ mt: 1 }}>
        Filtros indisponíveis — atualize a página para gerar uma nova prévia.
      </Alert>
    );
  }
  const filters = activeFilterLabels(preview.filters);
  if (filters.length === 0) {
    return (
      <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>
        Sem filtros aplicados — todos os imóveis não vistos.
      </Typography>
    );
  }
  return (
    <Stack direction="row" useFlexGap sx={{ flexWrap: 'wrap', gap: 0.5, mt: 1 }}>
      {filters.map((label) => (
        <Chip key={label} size="small" variant="outlined" label={label} />
      ))}
    </Stack>
  );
}

export function BulkPreviewPanel({ preview, error, busy, onConfirm, onCancel }: Readonly<BulkPreviewPanelProps>) {
  const noun = preview.count === 1 ? 'imóvel' : 'imóveis';
  const message = error ?? preview.error;
  const hasFilters = preview.filters !== undefined;
  return (
    <Paper variant="outlined" component="section" sx={{ p: 2 }} aria-live="polite">
      <Typography variant="h6" component="h2">
        {preview.decision_label}: {preview.count} {noun}
      </Typography>
      <FilterSummary preview={preview} />
      {message && (
        <Alert severity="warning" sx={{ mt: 1 }}>
          {message}
        </Alert>
      )}
      <Stack direction="row" spacing={1} sx={{ mt: 2 }}>
        <Button
          variant="contained"
          disabled={busy || preview.too_many || !hasFilters}
          onClick={onConfirm}
        >
          Confirmar
        </Button>
        <Button variant="outlined" disabled={busy} onClick={onCancel}>
          Cancelar
        </Button>
      </Stack>
    </Paper>
  );
}
