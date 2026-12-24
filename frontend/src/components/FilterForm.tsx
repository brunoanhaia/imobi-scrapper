import { useState, type Dispatch, type FormEvent, type SetStateAction } from 'react';
import {
  Autocomplete,
  Box,
  Checkbox,
  FormControlLabel,
  MenuItem,
  TextField,
  useMediaQuery,
} from '@mui/material';
import CheckBoxRoundedIcon from '@mui/icons-material/CheckBoxRounded';
import CheckBoxOutlineBlankRoundedIcon from '@mui/icons-material/CheckBoxOutlineBlankRounded';
import type { FiltersPayload, Options } from '../types';
import type { Callback } from '../callbacks';
import { buildFilterParams, formFromFilters, type FilterFormState } from '../filters';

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
      className="filter-grid"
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
        renderOption={(props, option, { selected }) => {
          const { key, ...optionProps } = props;
          return (
            <li key={key} {...optionProps}>
              {selected ? (
                <CheckBoxRoundedIcon aria-hidden="true" sx={{ mr: 1, color: 'primary.main' }} />
              ) : (
                <CheckBoxOutlineBlankRoundedIcon
                  aria-hidden="true"
                  sx={{ mr: 1, color: 'text.disabled' }}
                />
              )}
              {option}
            </li>
          );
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
