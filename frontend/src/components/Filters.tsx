import { useCallback, useRef, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { api, ApiError } from '../api';
import type { FiltersPayload, Options, SavedFilter } from '../types';
import { Icon } from './Icon';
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

export function filterFormUpdater<K extends keyof FilterFormState>(
  field: K,
  value: FilterFormState[K],
): void {
  throw new Error(`${String(field)}: ${String(value)}`);
}

type UpdateForm = typeof filterFormUpdater;

function FilterFields({
  form,
  update,
  options,
}: Readonly<{
  form: FilterFormState;
  update: UpdateForm;
  options: Options;
}>) {
  return (
    <>
      <label className="field-wide">
        Buscar{' '}
        <input
          name="q"
          value={form.q}
          onChange={(event) => {
            update('q', event.target.value);
          }}
          placeholder="título, endereço, bairro…"
        />
      </label>
      <label>
        Preço mín.{' '}
        <input
          name="preco_min"
          inputMode="numeric"
          placeholder="100000"
          value={form.minPrice}
          onChange={(event) => {
            update('minPrice', event.target.value);
          }}
        />
      </label>
      <label>
        Preço máx.{' '}
        <input
          name="preco_max"
          inputMode="numeric"
          placeholder="600000"
          value={form.maxPrice}
          onChange={(event) => {
            update('maxPrice', event.target.value);
          }}
        />
      </label>
      <label>
        Quartos (mín.){' '}
        <select
          value={form.bedrooms}
          onChange={(event) => {
            update('bedrooms', event.target.value);
          }}
        >
          <option value="">qualquer</option>
          {[1, 2, 3, 4].map((n) => (
            <option key={n} value={n}>
              {n}+
            </option>
          ))}
        </select>
      </label>
      <label>
        Vagas (mín.){' '}
        <select
          value={form.parking}
          onChange={(event) => {
            update('parking', event.target.value);
          }}
        >
          <option value="">qualquer</option>
          {[1, 2, 3, 4].map((n) => (
            <option key={n} value={n}>
              {n}+
            </option>
          ))}
        </select>
      </label>
      <label>
        Área útil (mín.){' '}
        <input
          name="area_min"
          inputMode="numeric"
          placeholder="80"
          value={form.areaMin}
          onChange={(event) => {
            update('areaMin', event.target.value);
          }}
        />
      </label>
      <label>
        Terreno (mín.){' '}
        <input
          name="terreno_min"
          inputMode="numeric"
          placeholder="150"
          value={form.landMin}
          onChange={(event) => {
            update('landMin', event.target.value);
          }}
        />
      </label>
      <label>
        R$/m² máx.{' '}
        <input
          name="ppm2_max"
          inputMode="numeric"
          placeholder="6000"
          value={form.maxPpm2}
          onChange={(event) => {
            update('maxPpm2', event.target.value);
          }}
        />
      </label>
      <label>
        Tipo{' '}
        <select
          value={form.propertyType}
          onChange={(event) => {
            update('propertyType', event.target.value);
          }}
        >
          <option value="">qualquer</option>
          <option value="house">casa</option>
          <option value="apartment">apartamento</option>
          <option value="land">terreno</option>
          <option value="farm">chácara</option>
          <option value="commercial">comercial</option>
        </select>
      </label>
      <label>
        Fonte{' '}
        <select
          value={form.sourceId}
          onChange={(event) => {
            update('sourceId', event.target.value);
          }}
        >
          <option value="">qualquer</option>
          {options.sources.map((source) => (
            <option key={source} value={source}>
              {source}
            </option>
          ))}
        </select>
      </label>
      <label className="field-wide">
        Bairros{' '}
        <select
          multiple
          size={8}
          value={form.neighborhoods}
          onChange={(event) => {
            update(
              'neighborhoods',
              Array.from(event.target.selectedOptions).map((option) => option.value),
            );
          }}
        >
          {options.neighborhoods.map((neighborhood) => (
            <option key={neighborhood} value={neighborhood}>
              {neighborhood}
            </option>
          ))}
        </select>
      </label>
      <label>
        <input
          type="checkbox"
          checked={form.newOnly}
          onChange={(event) => {
            update('newOnly', event.target.checked);
          }}
        />{' '}
        Novos (48 h)
      </label>
      <label>
        <input
          type="checkbox"
          checked={form.hasDrop}
          onChange={(event) => {
            update('hasDrop', event.target.checked);
          }}
        />{' '}
        Com queda de preço
      </label>
      <label>
        <input
          type="checkbox"
          checked={form.completeOnly}
          onChange={(event) => {
            update('completeOnly', event.target.checked);
          }}
        />{' '}
        Dados completos
      </label>
    </>
  );
}

interface SavedFiltersProps {
  savedFilters: SavedFilter[];
  query: string;
  onSavedChange: () => void;
}

function SavedFilters({ savedFilters, query, onSavedChange }: Readonly<SavedFiltersProps>) {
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
    <>
      {savedFilters.length > 0 && (
        <details className="saved-filters">
          <summary>Buscas salvas</summary>
          <ul>
            {savedFilters.map((saved) => (
              <li key={saved.id}>
                <Link to={saved.query ? `?${saved.query}` : '?'}>{saved.name}</Link>
                {saved.is_default && <span className="badge">padrão</span>}
                <button
                  type="button"
                  className="link-button"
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
                </button>
                <button
                  type="button"
                  className="link-button"
                  onClick={() => {
                    void runAction(() =>
                      api(`/api/saved-filters/${saved.id}`, { method: 'DELETE' }),
                    );
                  }}
                >
                  excluir
                </button>
              </li>
            ))}
          </ul>
          {error && (
            <p className="warn" role="alert">
              {error}
            </p>
          )}
        </details>
      )}

      <details className="saved-filters">
        <summary>Salvar busca atual</summary>
        <form className="inline-form" onSubmit={handleSave}>
          <label htmlFor="saved-filter-name">Nome</label>
          <input
            id="saved-filter-name"
            name="name"
            placeholder="Ex.: casas 3q Centro"
            maxLength={120}
            required
            value={savedName}
            onChange={(event) => {
              setSavedName(event.target.value);
            }}
          />
          <label>
            <input
              type="checkbox"
              checked={savedDefault}
              onChange={(event) => {
                setSavedDefault(event.target.checked);
              }}
            />{' '}
            padrão
          </label>
          <button className="btn ghost" type="submit" disabled={saving}>
            Salvar
          </button>
          {savedError && (
            <p className="warn" role="alert">
              {savedError}
            </p>
          )}
        </form>
      </details>
    </>
  );
}

interface FiltersProps {
  filters: FiltersPayload;
  options: Options;
  savedFilters: SavedFilter[];
  query: string;
  sort: string;
  onApply: Callback<[URLSearchParams]>;
  onClear: () => void;
  onSavedChange: () => void;
}

export function Filters({
  filters,
  options,
  savedFilters,
  query,
  sort,
  onApply,
  onClear,
  onSavedChange,
}: Readonly<FiltersProps>) {
  const [open, setOpen] = useState(!filters.is_empty);
  const [form, setForm] = useState<FilterFormState>(() => formFromFilters(filters));

  const update: UpdateForm = (field, value) => {
    setForm((prev) => ({ ...prev, [field]: value }));
  };

  const handleSubmit = (event: FormEvent) => {
    event.preventDefault();
    onApply(buildFilterParams(form, sort));
  };

  return (
    <>
      <form className="filters" onSubmit={handleSubmit}>
        <details
          open={open}
          onToggle={(event) => {
            setOpen(event.currentTarget.open);
          }}
        >
          <summary>
            <Icon name="filters" /> Filtros {!filters.is_empty && <span className="dot" />}
          </summary>
          <FilterFields form={form} update={update} options={options} />
          <div className="filter-actions">
            <button type="submit" className="btn yes">
              Aplicar
            </button>
            <button type="button" className="btn ghost" onClick={onClear}>
              Limpar
            </button>
          </div>
        </details>
      </form>

      <SavedFilters savedFilters={savedFilters} query={query} onSavedChange={onSavedChange} />
    </>
  );
}
