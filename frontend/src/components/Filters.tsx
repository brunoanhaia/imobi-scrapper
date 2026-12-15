import { useEffect, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { api, ApiError } from '../api';
import type { FiltersPayload, Options, SavedFilter } from '../types';
import { Icon } from './Icon';

interface FiltersProps {
  filters: FiltersPayload;
  options: Options;
  savedFilters: SavedFilter[];
  query: string;
  sort: string;
  onApply: (params: URLSearchParams) => void;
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
}: FiltersProps) {
  const [open, setOpen] = useState(!filters.is_empty);
  const [q, setQ] = useState(filters.q ?? '');
  const [minPrice, setMinPrice] = useState(filters.min_price ?? '');
  const [maxPrice, setMaxPrice] = useState(filters.max_price ?? '');
  const [bedrooms, setBedrooms] = useState(filters.bedrooms ? String(filters.bedrooms) : '');
  const [parking, setParking] = useState(filters.parking ? String(filters.parking) : '');
  const [areaMin, setAreaMin] = useState(filters.area_min ?? '');
  const [landMin, setLandMin] = useState(filters.land_min ?? '');
  const [maxPpm2, setMaxPpm2] = useState(filters.max_ppm2 ?? '');
  const [propertyType, setPropertyType] = useState(filters.property_type ?? '');
  const [sourceId, setSourceId] = useState(filters.source_id ?? '');
  const [neighborhoods, setNeighborhoods] = useState<string[]>(filters.neighborhoods);
  const [newOnly, setNewOnly] = useState(filters.new_only);
  const [hasDrop, setHasDrop] = useState(filters.has_drop);
  const [completeOnly, setCompleteOnly] = useState(filters.complete_only);
  const [savedName, setSavedName] = useState('');
  const [savedDefault, setSavedDefault] = useState(false);
  const [savedError, setSavedError] = useState<string | null>(null);

  useEffect(() => {
    setQ(filters.q ?? '');
    setMinPrice(filters.min_price ?? '');
    setMaxPrice(filters.max_price ?? '');
    setBedrooms(filters.bedrooms ? String(filters.bedrooms) : '');
    setParking(filters.parking ? String(filters.parking) : '');
    setAreaMin(filters.area_min ?? '');
    setLandMin(filters.land_min ?? '');
    setMaxPpm2(filters.max_ppm2 ?? '');
    setPropertyType(filters.property_type ?? '');
    setSourceId(filters.source_id ?? '');
    setNeighborhoods(filters.neighborhoods);
    setNewOnly(filters.new_only);
    setHasDrop(filters.has_drop);
    setCompleteOnly(filters.complete_only);
    setOpen(!filters.is_empty);
  }, [filters]);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const params = new URLSearchParams();
    if (sort) params.set('sort', sort);
    if (q.trim()) params.set('q', q.trim());
    if (minPrice.trim()) params.set('preco_min', minPrice.trim());
    if (maxPrice.trim()) params.set('preco_max', maxPrice.trim());
    if (bedrooms) params.set('quartos', bedrooms);
    if (parking) params.set('vagas', parking);
    if (areaMin.trim()) params.set('area_min', areaMin.trim());
    if (landMin.trim()) params.set('terreno_min', landMin.trim());
    if (maxPpm2.trim()) params.set('ppm2_max', maxPpm2.trim());
    if (propertyType) params.set('tipo', propertyType);
    if (sourceId) params.set('fonte', sourceId);
    for (const item of neighborhoods) params.append('bairro', item);
    if (newOnly) params.set('novo', '1');
    if (hasDrop) params.set('desconto', '1');
    if (completeOnly) params.set('completo', '1');
    onApply(params);
  };

  const saveSearch = async (event: FormEvent) => {
    event.preventDefault();
    setSavedError(null);
    if (!savedName.trim()) return;
    try {
      await api('/api/saved-filters', {
        method: 'POST',
        json: { name: savedName.trim(), query, is_default: savedDefault },
      });
      setSavedName('');
      setSavedDefault(false);
      onSavedChange();
    } catch (error) {
      setSavedError(error instanceof ApiError ? error.message : 'Não foi possível salvar.');
    }
  };

  const makeDefault = async (id: number) => {
    try {
      await api(`/api/saved-filters/${id}/default`, { method: 'POST', json: {} });
      onSavedChange();
    } catch {
      // ignore: the list stays as it was
    }
  };

  const deleteSaved = async (id: number) => {
    try {
      await api(`/api/saved-filters/${id}`, { method: 'DELETE' });
      onSavedChange();
    } catch {
      // ignore: the list stays as it was
    }
  };

  return (
    <>
      <form className="filters" onSubmit={submit}>
        <details open={open} onToggle={(event) => setOpen(event.currentTarget.open)}>
          <summary>
            <Icon name="filters" /> Filtros {!filters.is_empty && <span className="dot" />}
          </summary>
          <div className="filter-grid">
            <label className="field-wide">
              Buscar
              <input
                name="q"
                value={q}
                onChange={(event) => setQ(event.target.value)}
                placeholder="título, endereço, bairro…"
              />
            </label>
            <label>
              Preço mín.
              <input
                name="preco_min"
                inputMode="numeric"
                placeholder="100000"
                value={minPrice}
                onChange={(event) => setMinPrice(event.target.value)}
              />
            </label>
            <label>
              Preço máx.
              <input
                name="preco_max"
                inputMode="numeric"
                placeholder="600000"
                value={maxPrice}
                onChange={(event) => setMaxPrice(event.target.value)}
              />
            </label>
            <label>
              Quartos (mín.)
              <select value={bedrooms} onChange={(event) => setBedrooms(event.target.value)}>
                <option value="">qualquer</option>
                {[1, 2, 3, 4].map((n) => (
                  <option key={n} value={n}>
                    {n}+
                  </option>
                ))}
              </select>
            </label>
            <label>
              Vagas (mín.)
              <select value={parking} onChange={(event) => setParking(event.target.value)}>
                <option value="">qualquer</option>
                {[1, 2, 3, 4].map((n) => (
                  <option key={n} value={n}>
                    {n}+
                  </option>
                ))}
              </select>
            </label>
            <label>
              Área útil (mín.)
              <input
                name="area_min"
                inputMode="numeric"
                placeholder="80"
                value={areaMin}
                onChange={(event) => setAreaMin(event.target.value)}
              />
            </label>
            <label>
              Terreno (mín.)
              <input
                name="terreno_min"
                inputMode="numeric"
                placeholder="150"
                value={landMin}
                onChange={(event) => setLandMin(event.target.value)}
              />
            </label>
            <label>
              R$/m² máx.
              <input
                name="ppm2_max"
                inputMode="numeric"
                placeholder="6000"
                value={maxPpm2}
                onChange={(event) => setMaxPpm2(event.target.value)}
              />
            </label>
            <label>
              Tipo
              <select value={propertyType} onChange={(event) => setPropertyType(event.target.value)}>
                <option value="">qualquer</option>
                <option value="house">casa</option>
                <option value="apartment">apartamento</option>
                <option value="land">terreno</option>
                <option value="farm">chácara</option>
                <option value="commercial">comercial</option>
              </select>
            </label>
            <label>
              Fonte
              <select value={sourceId} onChange={(event) => setSourceId(event.target.value)}>
                <option value="">qualquer</option>
                {options.sources.map((source) => (
                  <option key={source} value={source}>
                    {source}
                  </option>
                ))}
              </select>
            </label>
            <label className="field-wide">
              Bairros
              <select
                multiple
                size={8}
                value={neighborhoods}
                onChange={(event) =>
                  setNeighborhoods(Array.from(event.target.selectedOptions).map((o) => o.value))
                }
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
                checked={newOnly}
                onChange={(event) => setNewOnly(event.target.checked)}
              />{' '}
              Novos (48 h)
            </label>
            <label>
              <input
                type="checkbox"
                checked={hasDrop}
                onChange={(event) => setHasDrop(event.target.checked)}
              />{' '}
              Com queda de preço
            </label>
            <label>
              <input
                type="checkbox"
                checked={completeOnly}
                onChange={(event) => setCompleteOnly(event.target.checked)}
              />{' '}
              Dados completos
            </label>
          </div>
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

      {savedFilters.length > 0 && (
        <details className="saved-filters">
          <summary>Buscas salvas</summary>
          <ul>
            {savedFilters.map((saved) => (
              <li key={saved.id}>
                <Link to={saved.query ? `?${saved.query}` : '?'}>{saved.name}</Link>
                {saved.is_default && <span className="badge">padrão</span>}
                <button type="button" className="link inline-form" onClick={() => makeDefault(saved.id)}>
                  padrão
                </button>
                <button type="button" className="link inline-form" onClick={() => deleteSaved(saved.id)}>
                  excluir
                </button>
              </li>
            ))}
          </ul>
        </details>
      )}

      <details className="saved-filters">
        <summary>Salvar busca atual</summary>
        <form className="inline-form" onSubmit={saveSearch}>
          <label htmlFor="saved-filter-name">Nome</label>
          <input
            id="saved-filter-name"
            name="name"
            placeholder="Ex.: casas 3q Centro"
            maxLength={120}
            required
            value={savedName}
            onChange={(event) => setSavedName(event.target.value)}
          />
          <label>
            <input
              type="checkbox"
              checked={savedDefault}
              onChange={(event) => setSavedDefault(event.target.checked)}
            />{' '}
            padrão
          </label>
          <button className="btn ghost" type="submit">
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
