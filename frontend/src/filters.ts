import type { FiltersPayload } from './types';

export interface FilterFormState {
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

export function formFromFilters(filters: FiltersPayload): FilterFormState {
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

export function buildFilterParams(form: FilterFormState, sort: string): URLSearchParams {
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
