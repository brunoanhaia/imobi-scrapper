import { useCallback, useEffect, useLayoutEffect, useRef, useState, type FormEvent } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { api, ApiError } from '../api';
import { Icon } from '../components/Icon';
import {
  areaOrDash,
  brl,
  brlOrDash,
  formatDate,
  formatDateTime,
  imageProxyUrl,
  intOrDash,
  safeHttpUrl,
  typeLabel,
} from '../format';
import { useSession, useToast } from '../state';
import type { Decision, DetailResponse, TriageInfo, TriageResponse } from '../types';

export function DetailPage() {
  const { id } = useParams();
  return <ListingDetail key={id} listingId={Number(id)} />;
}

function ListingDetail({ listingId }: { listingId: number }) {
  const active = useRef(false);
  const extraRequest = useRef(0);
  const [extraFailed, setExtraFailed] = useState(false);
  useLayoutEffect(() => {
    active.current = true;
    return () => {
      active.current = false;
      extraRequest.current++;
    };
  }, []);
  const navigate = useNavigate();
  const { session } = useSession();
  const { showToast } = useToast();
  const [data, setData] = useState<DetailResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [enriched, setEnriched] = useState(false);
  const [busy, setBusy] = useState(false);
  const [notes, setNotes] = useState('');
  const [savingNotes, setSavingNotes] = useState(false);
  const [mergeInput, setMergeInput] = useState('');
  const [mergeTargetId, setMergeTargetId] = useState('');
  const tz = session?.tz ?? 'America/Sao_Paulo';

  const refreshExtra = useCallback(
    async (search: string) => {
      if (!active.current) return;
      const request = ++extraRequest.current;
      setExtraFailed(false);
      try {
        const params = search.trim() ? `?buscar=${encodeURIComponent(search.trim())}` : '';
        const extra = await api<DetailResponse>(`/api/listings/${listingId}/extra${params}`);
        if (!active.current || request !== extraRequest.current || extra.listing.id !== listingId) return;
        setData((prev) => prev ? { ...extra, triage: prev.triage } : prev);
        setEnriched(true);
        setMergeTargetId('');
      } catch {
        if (active.current && request === extraRequest.current) setExtraFailed(true);
      }
    },
    [listingId],
  );

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    setEnriched(false);
    api<DetailResponse>(`/api/listings/${listingId}`)
      .then((base) => {
        if (cancelled) return;
        setData(base);
        setNotes(base.triage.notes ?? '');
        setLoading(false);
        void refreshExtra('');
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        setError(err instanceof ApiError ? err.message : 'Não foi possível carregar o imóvel.');
        setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [listingId, refreshExtra]);

  const updateTriage = (patch: Partial<TriageInfo>) => {
    setData((prev) => (prev ? { ...prev, triage: { ...prev.triage, ...patch } } : prev));
  };

  const undoDecision = useCallback(async () => {
    if (!active.current) return;
    try {
      await api<TriageResponse>(`/api/listings/${listingId}/undo`, {
        method: 'POST',
        json: {},
      });
      if (!active.current) return;
      const fresh = await api<DetailResponse>(`/api/listings/${listingId}`);
      if (!active.current) return;
      setData((prev) => (prev ? { ...prev, triage: fresh.triage } : fresh));
    } catch (err) {
      if (!active.current) return;
      showToast(err instanceof ApiError ? err.message : 'Não foi possível desfazer.');
    }
  }, [listingId, showToast]);

  const decide = async (decision: Exclude<Decision, 'seen'>) => {
    if (busy) return;
    setBusy(true);
    try {
      const response = await api<TriageResponse & { triage: TriageInfo }>(`/api/listings/${listingId}/triage`, {
        method: 'POST',
        json: { decision },
      });
      if (!active.current) return;
      updateTriage(response.triage);
      showToast(`${response.label ?? decision} salvo`, { undo: () => undoDecision() });
    } catch (err) {
      if (!active.current) return;
      showToast(err instanceof ApiError ? err.message : 'Não deu para salvar.');
    } finally {
      if (active.current) setBusy(false);
    }
  };

  const saveNotes = async (event: FormEvent) => {
    event.preventDefault();
    setSavingNotes(true);
    try {
      const response = await api<{ notes: string | null }>(`/api/listings/${listingId}/notes`, {
        method: 'PUT',
        json: { notes },
      });
      if (!active.current) return;
      updateTriage({ notes: response.notes });
      showToast('Nota salva');
    } catch (err) {
      if (!active.current) return;
      showToast(err instanceof ApiError ? err.message : 'Não foi possível salvar a nota.');
    } finally {
      if (active.current) setSavingNotes(false);
    }
  };

  const runGroupAction = async (path: string, body: Record<string, unknown> = {}, method = 'POST') => {
    try {
      await api(`/api/listings/${listingId}/${path}`, { method, json: body });
      await refreshExtra('');
    } catch (err) {
      if (!active.current) return;
      showToast(err instanceof ApiError ? err.message : 'Não foi possível atualizar o grupo.');
    }
  };

  const submitMergeSearch = (event: FormEvent) => {
    event.preventDefault();
    refreshExtra(mergeInput).catch(() => undefined);
  };

  const submitMerge = async (event: FormEvent) => {
    event.preventDefault();
    if (!mergeTargetId) return;
    await runGroupAction('merge', { target_id: Number(mergeTargetId) });
  };

  const goBack = () => {
    if (window.history.length > 1) navigate(-1);
    else navigate('/novos');
  };

  if (loading && !data) {
    return <p className="empty">Carregando…</p>;
  }

  if (!data) {
    return (
      <div className="detail">
        <a
          className="back"
          href="/novos"
          onClick={(event) => {
            event.preventDefault();
            goBack();
          }}
        >
          ← voltar
        </a>
        <p className="warn" role="alert">
          {error ?? 'Imóvel não encontrado.'}
        </p>
      </div>
    );
  }

  const { listing, triage, detail, photos, group, history, description, gone } = data;
  const interested = triage.interested;
  const external = safeHttpUrl(listing.url);
  const condo = detail?.condo_fee || listing.condo_fee;
  const iptu = detail?.iptu || listing.iptu;

  return (
    <div className="detail">
      <a
        className="back"
        href="/novos"
        onClick={(event) => {
          event.preventDefault();
          goBack();
        }}
      >
        ← voltar
      </a>

      <h1 className="detail-title">
        {typeLabel(listing.property_type)} em {listing.neighborhood || 'Rio Claro'}
      </h1>

      <div className="detail-price">
        <strong>R$ {brl(listing.price)}</strong>
        {listing.price_per_sqm && <span className="ppm2">R$ {brl(listing.price_per_sqm)}/m²</span>}
      </div>

      <div className="actions detail-actions" id="triage-buttons">
        {(['no', 'maybe', 'yes'] as const).map((decision) => (
          <button
            key={decision}
            type="button"
            className={`btn ${decision}${interested === decision ? ' active' : ''}`}
            data-decision={decision}
            data-listing-id={listing.id}
            disabled={busy}
            aria-pressed={interested === decision}
            aria-label={decision === 'no' ? 'Não' : decision === 'maybe' ? 'Talvez' : 'Interessa'}
            title={decision === 'no' ? 'Não' : decision === 'maybe' ? 'Talvez' : 'Interessa'}
            onClick={() => decide(decision)}
          >
            <Icon name={decision} />
          </button>
        ))}
      </div>

      <form className="block note-form" onSubmit={saveNotes}>
        <label htmlFor="notes">Nota</label>
        <textarea
          id="notes"
          name="notes"
          rows={3}
          maxLength={2000}
          placeholder="Ex.: pedir desconto, condomínio alto, ligar amanhã…"
          value={notes}
          onChange={(event) => setNotes(event.target.value)}
        />
        <button className="btn ghost" type="submit" disabled={savingNotes}>
          Salvar nota
        </button>
      </form>

      <div id="detail-extra">
        {extraFailed && (
          <p className="warn" role="alert">
            Não foi possível carregar os detalhes adicionais.{' '}
            <button type="button" className="link" onClick={() => refreshExtra(mergeInput)}>
              Tentar novamente
            </button>
          </p>
        )}
        {gone && (
          <p className="gone">
            Este anúncio saiu do ar na imobiliária. Ele foi desativado aqui e não aparece mais nas
            listas.
          </p>
        )}

        <div className="gallery">
          {photos.length > 0 ? (
            photos.slice(0, 12).map((photo) => (
              <img
                key={photo}
                src={imageProxyUrl(photo, 900)}
                alt=""
                loading="lazy"
                width={900}
                height={675}
                onError={(event) => {
                  if (!event.currentTarget.src.endsWith('/static/placeholder.svg')) {
                    event.currentTarget.src = '/static/placeholder.svg';
                  }
                }}
              />
            ))
          ) : (
            <img src="/static/placeholder.svg" alt="" width={900} height={675} />
          )}
        </div>

        <ul className="facts">
          <li>
            <span>{listing.property_type === 'apartment' ? 'Área útil' : 'Área da casa'}</span>
            <b>{areaOrDash(listing.area_usable)}</b>
          </li>
          <li>
            <span>Terreno</span>
            <b>{areaOrDash(detail?.area_land || listing.area_land)}</b>
          </li>
          <li>
            <span>Quartos</span>
            <b>{intOrDash(listing.bedrooms)}</b>
          </li>
          <li>
            <span>Banheiros</span>
            <b>{intOrDash(listing.bathrooms)}</b>
          </li>
          <li>
            <span>Vagas</span>
            <b>{intOrDash(listing.parking)}</b>
          </li>
          <li>
            <span>Condomínio</span>
            <b>{condo ? brlOrDash(condo) : '—'}</b>
          </li>
          <li>
            <span>IPTU</span>
            <b>{iptu ? brlOrDash(iptu) : '—'}</b>
          </li>
          <li>
            <span>Fonte</span>
            <b>{listing.source_id}</b>
          </li>
          <li>
            <span>Inserido</span>
            <b>{formatDateTime(listing.first_seen_at, tz)}</b>
          </li>
          {triage.classified_at && (
            <li>
              <span>Classificado</span>
              <b>{formatDateTime(triage.classified_at, tz)}</b>
            </li>
          )}
        </ul>

        {description && (
          <section className="block">
            <h2>Descrição</h2>
            <p className="description">{description}</p>
          </section>
        )}

        {enriched && (
          <>
            {group.length > 0 && (
              <section className="block">
                <h2>Também anunciado em</h2>
                <ul className="group">
                  {group.map((other) => {
                    const url = safeHttpUrl(other.url);
                    return (
                      <li key={other.id}>
                        <span className="tag">{other.source_id}</span>
                        <span>R$ {brl(other.price)}</span>
                        {other.price_per_sqm && <span>{brl(other.price_per_sqm)}/m²</span>}
                        {other.area_usable && <span>{intOrDash(other.area_usable)} m²</span>}
                        {url !== '#' && (
                          <a href={url} target="_blank" rel="noopener">
                            abrir ↗
                          </a>
                        )}
                      </li>
                    );
                  })}
                </ul>
              </section>
            )}

            <section className="block">
              <h2>Corrigir agrupamento</h2>
              <div className="filter-actions">
                {group.length > 0 && (
                  <button
                    type="button"
                    className="link inline-form"
                    onClick={() => runGroupAction('split')}
                  >
                    separar este anúncio
                  </button>
                )}
                {listing.group_key_override && (
                  <button
                    type="button"
                    className="link inline-form"
                    onClick={() => runGroupAction('group/reset')}
                  >
                    desfazer correção
                  </button>
                )}
              </div>
              <form onSubmit={submitMergeSearch}>
                <label>
                  Buscar anúncio para mesclar
                  <input
                    name="mesclar_busca"
                    value={mergeInput}
                    onChange={(event) => setMergeInput(event.target.value)}
                    placeholder="Título ou endereço"
                    maxLength={120}
                    required
                  />
                </label>
                <button className="btn ghost" type="submit">
                  Buscar
                </button>
              </form>
              {data.merge_targets.length > 0 ? (
                <form onSubmit={submitMerge}>
                  <label>
                    Anúncio para mesclar
                    <select
                      name="target_id"
                      required
                      value={mergeTargetId}
                      onChange={(event) => setMergeTargetId(event.target.value)}
                    >
                      <option value="">Selecione um anúncio</option>
                      {data.merge_targets.map((other) => (
                        <option key={other.id} value={other.id}>
                          #{other.id} — {other.title} · {other.source_id}
                        </option>
                      ))}
                    </select>
                  </label>
                  <button className="btn ghost" type="submit">
                    Mesclar
                  </button>
                </form>
              ) : (
                data.merge_search && <p>Nenhum outro anúncio encontrado.</p>
              )}
            </section>

            {history.length > 1 && (
              <section className="block">
                <h2>Histórico de preço</h2>
                <ul className="history">
                  {history.map((point, index) => (
                    <li key={`${point.seen_at ?? ''}-${index}`}>
                      <span>{formatDate(point.seen_at, tz)}</span>
                      <b>R$ {brl(point.price)}</b>
                    </li>
                  ))}
                </ul>
              </section>
            )}

            {detail?.error && !gone && (
              <p className="warn">Não foi possível carregar os detalhes desta página agora.</p>
            )}
          </>
        )}

        {!gone && external !== '#' && (
          <a className="btn ghost detail-link" href={external} target="_blank" rel="noopener">
            <Icon name="external" /> Ver no site
          </a>
        )}
      </div>
    </div>
  );
}
