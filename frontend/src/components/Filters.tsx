import { useCallback, useRef, useState, type Dispatch, type FormEvent, type SetStateAction } from 'react';
import {

  Accordion,
  AccordionDetails,
  AccordionSummary,
  Alert,
  Autocomplete,
  Box,
  Checkbox,
  Chip,
  Drawer,
  FormControlLabel,
  Link as MuiLink,
  MenuItem,
  Stack,
  TextField,
  Tooltip,
  Typography,
  useMediaQuery,
} from '@mui/material';
import { AppButton as Button, AppIconButton as IconButton } from './controls';
import CloseRoundedIcon from '@mui/icons-material/CloseRounded';
import ExpandMoreRoundedIcon from '@mui/icons-material/ExpandMoreRounded';
import { Link as RouterLink } from 'react-router-dom';
import { api, ApiError } from '../api';
import type { FiltersPayload, Options, SavedFilter } from '../types';
import type { Callback } from '../callbacks';

interface FilterFormState {
  q: string;
  minPrice: string;
  maxPrice: string;
  bedrooms: string;
  parking: string;
  areaMin: string;
  landMin: string;
  maxPpm2: string;
  propertyType: string;
  sourceId: string;
  neighborhoods: string[];
  newOnly: boolean;
  hasDrop: boolean;
  completeOnly: boolean;
}

function textOrEmpty(value: string | null): string {
  return value ?? '';
}

function numberText(value: number | null): string {
  return value ? String(value) : '';
}

function formFromFilters(filters: FiltersPayload): FilterFormState {
  return {
    q: textOrEmpty(filters.q),
    minPrice: textOrEmpty(filters.min_price),
    maxPrice: textOrEmpty(filters.max_price),
    bedrooms: numberText(filters.bedrooms),
    parking: numberText(filters.parking),
    areaMin: textOrEmpty(filters.area_min),
    landMin: textOrEmpty(filters.land_min),
    maxPpm2: textOrEmpty(filters.max_ppm2),
    propertyType: textOrEmpty(filters.property_type),
    sourceId: textOrEmpty(filters.source_id),
    neighborhoods: filters.neighborhoods,
    newOnly: filters.new_only,
    hasDrop: filters.has_drop,
    completeOnly: filters.complete_only,
  };
}

function buildFilterParams(form: FilterFormState, sort: string): URLSearchParams {
  const params = new URLSearchParams();
  if (sort) params.set('sort', sort);
  const textFields: [string, string][] = [
    ['q', form.q.trim()],
    ['preco_min', form.minPrice.trim()],
    ['preco_max', form.maxPrice.trim()],
    ['area_min', form.areaMin.trim()],
    ['terreno_min', form.landMin.trim()],
    ['ppm2_max', form.maxPpm2.trim()],
  ];
  for (const [key, value] of textFields) {
    if (value) params.set(key, value);
  }
  const selectFields: [string, string][] = [
    ['quartos', form.bedrooms],
    ['vagas', form.parking],
    ['tipo', form.propertyType],
    ['fonte', form.sourceId],
  ];
  for (const [key, value] of selectFields) {
    if (value) params.set(key, value);
  }
  for (const item of form.neighborhoods) params.append('bairro', item);
  if (form.newOnly) params.set('novo', '1');
  if (form.hasDrop) params.set('desconto', '1');
  if (form.completeOnly) params.set('completo', '1');
  return params;
}

function FilterFields({
  form,
  setForm,
  options,
  singleColumn = false,
}: Readonly<{
  form: FilterFormState;
  setForm: Dispatch<SetStateAction<FilterFormState>>;
  options: Options;
  singleColumn?: boolean;
}>) {
  const finePointer = useMediaQuery('(pointer: fine)');

  function update<K extends keyof FilterFormState>(field: K, value: FilterFormState[K]): void {
    setForm((prev) => ({ ...prev, [field]: value }));
  }

  return (
    <Box
      sx={{
        display: 'grid',
        gridTemplateColumns: singleColumn
          ? '1fr'
          : { xs: '1fr', sm: 'repeat(2, 1fr)', md: 'repeat(3, 1fr)' },
        gap: 1.5,
      }}
    >
      <TextField
        name="q"
        label="Buscar"
        placeholder="título, endereço, bairro…"
        autoFocus={finePointer}
        value={form.q}
        onChange={(event) => {
          update('q', event.target.value);
        }}
        sx={{ gridColumn: '1 / -1' }}
      />
      <TextField
        name="preco_min"
        label="Preço mín."
        placeholder="100000"
        value={form.minPrice}
        slotProps={{ htmlInput: { inputMode: 'numeric' } }}
        onChange={(event) => {
          update('minPrice', event.target.value);
        }}
      />
      <TextField
        name="preco_max"
        label="Preço máx."
        placeholder="600000"
        value={form.maxPrice}
        slotProps={{ htmlInput: { inputMode: 'numeric' } }}
        onChange={(event) => {
          update('maxPrice', event.target.value);
        }}
      />
      <TextField
        select
        label="Quartos (mín.)"
        value={form.bedrooms}
        onChange={(event) => {
          update('bedrooms', event.target.value);
        }}
      >
        <MenuItem value="">qualquer</MenuItem>
        {[1, 2, 3, 4].map((n) => (
          <MenuItem key={n} value={String(n)}>
            {n}+
          </MenuItem>
        ))}
      </TextField>
      <TextField
        select
        label="Vagas (mín.)"
        value={form.parking}
        onChange={(event) => {
          update('parking', event.target.value);
        }}
      >
        <MenuItem value="">qualquer</MenuItem>
        {[1, 2, 3, 4].map((n) => (
          <MenuItem key={n} value={String(n)}>
            {n}+
          </MenuItem>
        ))}
      </TextField>
      <TextField
        name="area_min"
        label="Área útil (mín.)"
        placeholder="80"
        value={form.areaMin}
        slotProps={{ htmlInput: { inputMode: 'numeric' } }}
        onChange={(event) => {
          update('areaMin', event.target.value);
        }}
      />
      <TextField
        name="terreno_min"
        label="Terreno (mín.)"
        placeholder="150"
        value={form.landMin}
        slotProps={{ htmlInput: { inputMode: 'numeric' } }}
        onChange={(event) => {
          update('landMin', event.target.value);
        }}
      />
      <TextField
        name="ppm2_max"
        label="R$/m² máx."
        placeholder="6000"
        value={form.maxPpm2}
        slotProps={{ htmlInput: { inputMode: 'numeric' } }}
        onChange={(event) => {
          update('maxPpm2', event.target.value);
        }}
      />
      <TextField
        select
        label="Tipo"
        value={form.propertyType}
        onChange={(event) => {
          update('propertyType', event.target.value);
        }}
      >
        <MenuItem value="">qualquer</MenuItem>
        <MenuItem value="house">casa</MenuItem>
        <MenuItem value="apartment">apartamento</MenuItem>
        <MenuItem value="land">terreno</MenuItem>
        <MenuItem value="farm">chácara</MenuItem>
        <MenuItem value="commercial">comercial</MenuItem>
      </TextField>
      <TextField
        select
        label="Fonte"
        value={form.sourceId}
        onChange={(event) => {
          update('sourceId', event.target.value);
        }}
      >
        <MenuItem value="">qualquer</MenuItem>
        {options.sources.map((source) => (
          <MenuItem key={source} value={source}>
            {source}
          </MenuItem>
        ))}
      </TextField>
      <Autocomplete
        multiple
        disableCloseOnSelect
        size="small"
        options={options.neighborhoods}
        value={form.neighborhoods}
        onChange={(_event, value) => {
          update('neighborhoods', value);
        }}
        renderInput={(params) => (
          <TextField {...params} label="Bairros" placeholder="Selecione os bairros" size="small" />
        )}
        sx={{ gridColumn: '1 / -1' }}
      />
      <FormControlLabel
        control={
          <Checkbox
            checked={form.newOnly}
            onChange={(event) => {
              update('newOnly', event.target.checked);
            }}
          />
        }
        label="Novos (48 h)"
      />
      <FormControlLabel
        control={
          <Checkbox
            checked={form.hasDrop}
            onChange={(event) => {
              update('hasDrop', event.target.checked);
            }}
          />
        }
        label="Com queda de preço"
      />
      <FormControlLabel
        control={
          <Checkbox
            checked={form.completeOnly}
            onChange={(event) => {
              update('completeOnly', event.target.checked);
            }}
          />
        }
        label="Dados completos"
      />
    </Box>
  );
}

interface FilterFormProps {
  filters: FiltersPayload;
  options: Options;
  sort: string;
  onApply: Callback<[URLSearchParams]>;
  singleColumn?: boolean;
  formId?: string;
}

export function FilterForm({
  filters,
  options,
  sort,
  onApply,
  singleColumn = false,
  formId,
}: Readonly<FilterFormProps>) {
  const [form, setForm] = useState<FilterFormState>(() => formFromFilters(filters));

  const handleSubmit = (event: FormEvent) => {
    event.preventDefault();
    onApply(buildFilterParams(form, sort));
  };

  return (
    <Box component="form" id={formId} onSubmit={handleSubmit}>
      <FilterFields form={form} setForm={setForm} options={options} singleColumn={singleColumn} />
    </Box>
  );
}

export function activeFilterCount(filters: FiltersPayload): number {
  const flags = [
    filters.q,
    filters.min_price,
    filters.max_price,
    filters.bedrooms,
    filters.parking,
    filters.area_min,
    filters.land_min,
    filters.max_ppm2,
    filters.property_type,
    filters.source_id,
    filters.new_only,
    filters.has_drop,
    filters.complete_only,
  ];
  return flags.filter(Boolean).length + filters.neighborhoods.length;
}

interface SavedFiltersProps {
  savedFilters: SavedFilter[];
  query: string;
  onSavedChange: () => void;
  onNavigate?: () => void;
}

function SavedFilters({
  savedFilters,
  query,
  onSavedChange,
  onNavigate,
}: Readonly<SavedFiltersProps>) {
  const [savedName, setSavedName] = useState('');
  const [savedDefault, setSavedDefault] = useState(false);
  const [savedError, setSavedError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const savingRef = useRef(false);
  const [error, setError] = useState<string | null>(null);

  const runAction = useCallback(
    async (action: () => Promise<unknown>) => {
      setError(null);
      try {
        await action();
        onSavedChange();
      } catch (err) {
        setError(err instanceof ApiError ? err.message : 'Não foi possível concluir a ação.');
      }
    },
    [onSavedChange],
  );

  const saveSearch = async () => {
    if (savingRef.current) return;
    const name = savedName.trim();
    if (!name) return;
    savingRef.current = true;
    setSaving(true);
    setSavedError(null);
    try {
      await api('/api/saved-filters', {
        method: 'POST',
        json: { name, query, is_default: savedDefault },
      });
      setSavedName('');
      setSavedDefault(false);
      onSavedChange();
    } catch (err) {
      setSavedError(err instanceof ApiError ? err.message : 'Não foi possível salvar.');
    } finally {
      savingRef.current = false;
      setSaving(false);
    }
  };

  const handleSave = (event: FormEvent) => {
    event.preventDefault();
    void saveSearch();
  };

  return (
    <Stack spacing={2}>
      {savedFilters.length > 0 && (
        <Accordion variant="outlined" disableGutters>
          <AccordionSummary expandIcon={<ExpandMoreRoundedIcon />}>
            <Typography>Buscas salvas</Typography>
          </AccordionSummary>
          <AccordionDetails>
            <Stack component="ul" spacing={1} sx={{ listStyle: 'none', m: 0, p: 0 }}>
              {savedFilters.map((saved) => (
                <Stack
                  component="li"
                  key={saved.id}
                  direction="row"
                  spacing={1}
                  sx={{ flexWrap: 'wrap', alignItems: 'center' }}
                >
                  <MuiLink
                    component={RouterLink}
                    to={saved.query ? `?${saved.query}` : '?'}
                    onClick={() => {
                      onNavigate?.();
                    }}
                  >
                    {saved.name}
                  </MuiLink>
                  {saved.is_default && <Chip label="padrão" size="small" />}
                  <Button
                    size="small"
                    onClick={() => {
                      void runAction(() =>
                        api(`/api/saved-filters/${saved.id}/default`, {
                          method: 'POST',
                          json: {},
                        }),
                      );
                    }}
                  >
                    padrão
                  </Button>
                  <Button
                    size="small"
                    color="error"
                    onClick={() => {
                      void runAction(() =>
                        api(`/api/saved-filters/${saved.id}`, { method: 'DELETE' }),
                      );
                    }}
                  >
                    excluir
                  </Button>
                </Stack>
              ))}
            </Stack>
            {error && (
              <Alert severity="warning" sx={{ mt: 1 }}>
                {error}
              </Alert>
            )}
          </AccordionDetails>
        </Accordion>
      )}

      <Accordion variant="outlined" disableGutters>
        <AccordionSummary expandIcon={<ExpandMoreRoundedIcon />}>
          <Typography>Salvar busca atual</Typography>
        </AccordionSummary>
        <AccordionDetails>
          <Box component="form" onSubmit={handleSave}>
            <Stack
              direction={{ xs: 'column', sm: 'row' }}
              spacing={1}
              sx={{ alignItems: { sm: 'center' } }}
            >
              <TextField
                id="saved-filter-name"
                name="name"
                label="Nome"
                placeholder="Ex.: casas 3q Centro"
                size="small"
                required
                value={savedName}
                slotProps={{ htmlInput: { maxLength: 120 } }}
                onChange={(event) => {
                  setSavedName(event.target.value);
                }}
                sx={{ flex: 1 }}
              />
              <FormControlLabel
                control={
                  <Checkbox
                    checked={savedDefault}
                    onChange={(event) => {
                      setSavedDefault(event.target.checked);
                    }}
                  />
                }
                label="padrão"
              />
              <Button
                variant="outlined"
                type="submit"
                disabled={saving}
                sx={{ flexShrink: 0, height: 40 }}
              >
                Salvar
              </Button>
            </Stack>
            {savedError && (
              <Alert severity="warning" sx={{ mt: 1 }}>
                {savedError}
              </Alert>
            )}
          </Box>
        </AccordionDetails>
      </Accordion>
    </Stack>
  );
}

interface FilterDrawerProps {
  open: boolean;
  onClose: () => void;
  filters: FiltersPayload;
  options: Options;
  savedFilters?: SavedFilter[];
  query: string;
  sort: string;
  onApply: Callback<[URLSearchParams]>;
  onClear: () => void;
  onSavedChange?: () => void;
  showSavedSearches?: boolean;
}

export function FilterDrawer({
  open,
  onClose,
  filters,
  options,
  savedFilters = [],
  query,
  sort,
  onApply,
  onClear,
  onSavedChange,
  showSavedSearches = false,
}: Readonly<FilterDrawerProps>) {
  return (
    <Drawer
      anchor="right"
      open={open}
      onClose={onClose}
      slotProps={{ paper: { 'aria-labelledby': 'filter-drawer-title' } }}
    >
      <Box
        role="presentation"
        sx={{
          width: { xs: '100vw', sm: 400 },
          height: '100%',
          display: 'flex',
          flexDirection: 'column',
          boxSizing: 'border-box',
        }}
      >
        <Stack
          direction="row"
          spacing={1}
          sx={{ alignItems: 'center', justifyContent: 'space-between', p: 2, pb: 1 }}
        >
          <Typography id="filter-drawer-title" variant="h6" component="h2">
            Buscar e filtrar
          </Typography>
          <Tooltip title="Fechar filtros">
            <IconButton aria-label="Fechar filtros" onClick={onClose}>
              <CloseRoundedIcon />
            </IconButton>
          </Tooltip>
        </Stack>
        <Box sx={{ flex: 1, overflowY: 'auto', px: 2, pt: 1, pb: 2 }}>
          <FilterForm
            key={query || 'empty'}
            formId="filter-form"
            filters={filters}
            options={options}
            sort={sort}
            onApply={onApply}
            singleColumn
          />
          {showSavedSearches && (
            <Box sx={{ mt: 2 }}>
              <SavedFilters
                savedFilters={savedFilters}
                query={query}
                onSavedChange={onSavedChange ?? (() => undefined)}
                onNavigate={onClose}
              />
            </Box>
          )}
        </Box>
        <Stack
          direction="row"
          spacing={1}
          sx={{
            p: 2,
            pb: 'calc(16px + env(safe-area-inset-bottom))',
            borderTop: 1,
            borderColor: 'divider',
            bgcolor: 'background.paper',
          }}
        >
          <Button variant="contained" type="submit" form="filter-form" sx={{ flex: 1 }}>
            Aplicar
          </Button>
          <Button variant="outlined" onClick={onClear}>
            Limpar
          </Button>
        </Stack>
      </Box>
    </Drawer>
  );
}
