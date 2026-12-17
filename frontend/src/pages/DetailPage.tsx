import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type FormEvent,
} from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { api, ApiError } from '../api';
import { handleImageFallback } from '../components/Card';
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
import type {
  Decision,
  DetailResponse,
  GroupListing,
  ListingDetail as ListingDetailData,
  MergeTarget,
  PricePoint,
  TriageInfo,
  TriageResponse,
} from '../types';

type TriageDecision = Exclude<Decision, 'seen'>;
const DECISIONS: readonly TriageDecision[] = ['no', 'maybe', 'yes'];

function decisionLabel(decision: TriageDecision): string {
  if (decision === 'no') return 'Não';
  if (decision === 'maybe') return 'Talvez';
  return 'Interessa';
}

function useDetailData(listingId: number) {
  const active = useRef<boolean | null>(null);
  const extraRequest = useRef(0);
  const [data, setData] = useState<DetailResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [enriched, setEnriched] = useState(false);
  const [extraFailed, setExtraFailed] = useState(false);
  const [notes, setNotes] = useState('');
  const [mergeInput, setMergeInput] = useState('');
  const [mergeTargetId, setMergeTargetId] = useState('');
  const isActive = useCallback(() => active.current === true, []);

  useLayoutEffect(() => {
    active.current = true;
    return () => {
      active.current = false;
      extraRequest.current++;
    };
  }, []);

  const refreshExtra = useCallback(
    async (search: string) => {
      if (!isActive()) return;
      const request = ++extraRequest.current;
      setExtraFailed(false);
      try {
        const params = search.trim() ? `?buscar=${encodeURIComponent(search.trim())}` : '';
        const extra = await api<DetailResponse>(`/api/listings/${listingId}/extra${params}`);
        if (!isActive() || request !== extraRequest.current || extra.listing.id !== listingId) {
          return;
        }
        setData((prev) => (prev ? { ...extra, triage: prev.triage } : prev));
        setEnriched(true);
        setMergeTargetId('');
      } catch {
        if (isActive() && request === extraRequest.current) setExtraFailed(true);
      }
    },
    [isActive, listingId],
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

  const updateTriage = useCallback(
    (patch: Partial<TriageInfo>) => {
      setData((prev) => (prev ? { ...prev, triage: { ...prev.triage, ...patch } } : prev));
    },
    [setData],
  );

  return {
    isActive,
    data,
    setData,
    loading,
    error,
    enriched,
    extraFailed,
    notes,
    setNotes,
    mergeInput,
    setMergeInput,
    mergeTargetId,
    setMergeTargetId,
    refreshExtra,
    updateTriage,
  };
}

function useTriageActions(
  listingId: number,
  // eslint-disable-next-line no-unused-vars
  setData: (updater: (prev: DetailResponse | null) => DetailResponse | null) => void,
  // eslint-disable-next-line no-unused-vars
  updateTriage: (patch: Partial<TriageInfo>) => void,
  isActive: () => boolean,
) {
  const { showToast } = useToast();
  const [busy, setBusy] = useState(false);

  const undoDecision = useCallback(async () => {
    if (!isActive()) return;
    try {
      await api<TriageResponse>(`/api/listings/${listingId}/undo`, {
        method: 'POST',
        json: {},
      });
      if (!isActive()) return;
      const fresh = await api<DetailResponse>(`/api/listings/${listingId}`);
      if (!isActive()) return;
      setData((prev) => (prev ? { ...prev, triage: fresh.triage } : fresh));
    } catch (err) {
      if (!isActive()) return;
      showToast(err instanceof ApiError ? err.message : 'Não foi possível desfazer.');
    }
  }, [isActive, listingId, setData, showToast]);

  const decide = async (decision: TriageDecision) => {
    if (busy) return;
    setBusy(true);
    try {
      const response = await api<TriageResponse & { triage: TriageInfo }>(
        `/api/listings/${listingId}/triage`,
        { method: 'POST', json: { decision } },
      );
      if (!isActive()) return;
      updateTriage(response.triage);
      showToast(`${response.label ?? decision} salvo`, { undo: () => undoDecision() });
    } catch (err) {
      if (!isActive()) return;
      showToast(err instanceof ApiError ? err.message : 'Não deu para salvar.');
    } finally {
      if (isActive()) setBusy(false);
    }
  };

  return { busy, decide, undoDecision };
}

function useNoteForm(
  listingId: number,
  notes: string,
  // eslint-disable-next-line no-unused-vars
  updateTriage: (patch: Partial<TriageInfo>) => void,
  isActive: () => boolean,
) {
  const { showToast } = useToast();
  const [savingNotes, setSavingNotes] = useState(false);

  const saveNotes = async () => {
    setSavingNotes(true);
    try {
      const response = await api<{ notes: string | null }>(`/api/listings/${listingId}/notes`, {
        method: 'PUT',
        json: { notes },
      });
      if (!isActive()) return;
      updateTriage({ notes: response.notes });
      showToast('Nota salva');
    } catch (err) {
      if (!isActive()) return;
      showToast(err instanceof ApiError ? err.message : 'Não foi possível salvar a nota.');
    } finally {
      if (isActive()) setSavingNotes(false);
    }
  };

  return { savingNotes, saveNotes };
}

function useGroupActions(
  listingId: number,
  isActive: () => boolean,
  // eslint-disable-next-line no-unused-vars
  refreshExtra: (search: string) => Promise<void>,
  mergeInput: string,
  mergeTargetId: string,
  // eslint-disable-next-line no-unused-vars
  setMergeTargetId: (value: string) => void,
) {
  const { showToast } = useToast();

  const runGroupAction = async (path: string, body: Record<string, unknown> = {}) => {
    try {
      await api(`/api/listings/${listingId}/${path}`, { method: 'POST', json: body });
      await refreshExtra('');
    } catch (err) {
      if (!isActive()) return;
      showToast(err instanceof ApiError ? err.message : 'Não foi possível atualizar o grupo.');
    }
  };

  const submitMergeSearch = (event: FormEvent) => {
    event.preventDefault();
    void refreshExtra(mergeInput);
  };

  const submitMerge = (event: FormEvent) => {
    event.preventDefault();
    if (!mergeTargetId) return;
    void runGroupAction('merge', { target_id: Number(mergeTargetId) });
  };

  return {
    split: () => {
      void runGroupAction('split');
    },
    reset: () => {
      void runGroupAction('group/reset');
    },
    submitMergeSearch,
    submitMerge,
    selectTarget: (value: string) => {
      setMergeTargetId(value);
    },
  };
}

interface BackLinkProps {
  onBack: () => void;
}

function BackLink({ onBack }: BackLinkProps) {
  return (
    <a
      className="back"
      href="/novos"
      onClick={(event) => {
        event.preventDefault();
        onBack();
      }}
    >
      ← voltar
    </a>
  );
}

interface TriageButtonsProps {
  listingId: number;
  interested: TriageInfo['interested'];
  busy: boolean;
  // eslint-disable-next-line no-unused-vars
  onDecide: (decision: TriageDecision) => void;
}

function TriageButtons({ listingId, interested, busy, onDecide }: TriageButtonsProps) {
  return (
    <div className="actions detail-actions" id="triage-buttons">
      {DECISIONS.map((decision) => (
        <button
          key={decision}
          type="button"
          className={`btn ${decision}${interested === decision ? ' active' : ''}`}
          data-decision={decision}
          data-listing-id={listingId}
          disabled={busy}
          aria-pressed={interested === decision}
          aria-label={decisionLabel(decision)}
          title={decisionLabel(decision)}
          onClick={() => {
            onDecide(decision);
          }}
        >
          <Icon name={decision} />
        </button>
      ))}
    </div>
  );
}

function Gallery({ photos }: { photos: string[] }) {
  if (photos.length === 0) {
    return (
      <div className="gallery">
        <img src="/static/placeholder.svg" alt="" width={900} height={675} />
      </div>
    );
  }
  return (
    <div className="gallery">
      {photos.slice(0, 12).map((photo) => (
        <img
          key={photo}
          src={imageProxyUrl(photo, 900)}
          alt=""
          loading="lazy"
          width={900}
          height={675}
          onError={handleImageFallback}
        />
      ))}
    </div>
  );
}

interface FactsProps {
  listing: ListingDetailData;
  triage: TriageInfo;
  detail: DetailResponse['detail'];
  tz: string;
}

function Facts({ listing, triage, detail, tz }: FactsProps) {
  const condo = detail?.condo_fee ?? listing.condo_fee;
  const iptu = detail?.iptu ?? listing.iptu;
  const land = detail?.area_land ?? listing.area_land;
  const areaLabel = listing.property_type === 'apartment' ? 'Área útil' : 'Área da casa';
  return (
    <ul className="facts">
      <li>
        <span>{areaLabel}</span>
        <b>{areaOrDash(listing.area_usable)}</b>
      </li>
      <li>
        <span>Terreno</span>
        <b>{areaOrDash(land)}</b>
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
  );
}

function GroupSection({ group }: { group: GroupListing[] }) {
  if (group.length === 0) return null;
  return (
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
  );
}

function HistorySection({ history, tz }: { history: PricePoint[]; tz: string }) {
  if (history.length <= 1) return null;
  return (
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
  );
}

interface GroupCorrectionProps {
  listing: ListingDetailData;
  hasGroup: boolean;
  mergeSearch: string;
  mergeTargets: MergeTarget[];
  mergeInput: string;
  mergeTargetId: string;
  // eslint-disable-next-line no-unused-vars
  onMergeInput: (value: string) => void;
  // eslint-disable-next-line no-unused-vars
  onSearch: (event: FormEvent) => void;
  // eslint-disable-next-line no-unused-vars
  onMerge: (event: FormEvent) => void;
  onSplit: () => void;
  onReset: () => void;
  // eslint-disable-next-line no-unused-vars
  onSelectTarget: (value: string) => void;
}

function GroupCorrection({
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
}: GroupCorrectionProps) {
  return (
    <section className="block">
      <h2>Corrigir agrupamento</h2>
      <div className="filter-actions">
        {hasGroup && (
          <button type="button" className="link-button" onClick={onSplit}>
            separar este anúncio
          </button>
        )}
        {listing.group_key_override && (
          <button type="button" className="link-button" onClick={onReset}>
            desfazer correção
          </button>
        )}
      </div>
      <form onSubmit={onSearch}>
        <label>
          Buscar anúncio para mesclar
          <input
            name="mesclar_busca"
            value={mergeInput}
            onChange={(event) => {
              onMergeInput(event.target.value);
            }}
            placeholder="Título ou endereço"
            maxLength={120}
            required
          />
        </label>
        <button className="btn ghost" type="submit">
          Buscar
        </button>
      </form>
      {mergeTargets.length > 0 ? (
        <form onSubmit={onMerge}>
          <label>
            Anúncio para mesclar
            <select
              name="target_id"
              required
              value={mergeTargetId}
              onChange={(event) => {
                onSelectTarget(event.target.value);
              }}
            >
              <option value="">Selecione um anúncio</option>
              {mergeTargets.map((other) => (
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
        mergeSearch && <p>Nenhum outro anúncio encontrado.</p>
      )}
    </section>
  );
}

function DetailHeader({
  data,
  actions,
}: {
  data: DetailResponse;
  actions: ReturnType<typeof useTriageActions>;
}) {
  const { listing, triage } = data;
  return (
    <>
      <h1 className="detail-title">
        {typeLabel(listing.property_type)} em {listing.neighborhood ?? 'Rio Claro'}
      </h1>
      <div className="detail-price">
        <strong>R$ {brl(listing.price)}</strong>
        {listing.price_per_sqm && (
          <span className="ppm2">R$ {brl(listing.price_per_sqm)}/m²</span>
        )}
      </div>
      <TriageButtons
        listingId={listing.id}
        interested={triage.interested}
        busy={actions.busy}
        onDecide={(decision) => {
          void actions.decide(decision);
        }}
      />
    </>
  );
}

function NoteForm({
  detail,
  noteForm,
}: {
  detail: ReturnType<typeof useDetailData>;
  noteForm: ReturnType<typeof useNoteForm>;
}) {
  return (
    <form
      className="block note-form"
      onSubmit={(event) => {
        event.preventDefault();
        void noteForm.saveNotes();
      }}
    >
      <label htmlFor="notes">Nota</label>
      <textarea
        id="notes"
        name="notes"
        rows={3}
        maxLength={2000}
        placeholder="Ex.: pedir desconto, condomínio alto, ligar amanhã…"
        value={detail.notes}
        onChange={(event) => {
          detail.setNotes(event.target.value);
        }}
      />
      <button className="btn ghost" type="submit" disabled={noteForm.savingNotes}>
        Salvar nota
      </button>
    </form>
  );
}

function DetailBase({
  data,
  extraFailed,
  tz,
  onRetry,
}: {
  data: DetailResponse;
  extraFailed: boolean;
  tz: string;
  onRetry: () => void;
}) {
  const { listing, triage, detail, photos, description, gone } = data;
  return (
    <>
      {extraFailed && (
        <p className="warn" role="alert">
          Não foi possível carregar os detalhes adicionais.{' '}
          <button type="button" className="link-button" onClick={onRetry}>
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
      <Gallery photos={photos} />
      <Facts listing={listing} triage={triage} detail={detail} tz={tz} />
      {description && (
        <section className="block">
          <h2>Descrição</h2>
          <p className="description">{description}</p>
        </section>
      )}
    </>
  );
}

function DetailEnriched({
  data,
  detail,
  groupActions,
  tz,
}: {
  data: DetailResponse;
  detail: ReturnType<typeof useDetailData>;
  groupActions: ReturnType<typeof useGroupActions>;
  tz: string;
}) {
  const { listing, group, history, gone, detail: remoteDetail, merge_search, merge_targets } =
    data;
  return (
    <>
      <GroupSection group={group} />
      <GroupCorrection
        listing={listing}
        hasGroup={group.length > 0}
        mergeSearch={merge_search}
        mergeTargets={merge_targets}
        mergeInput={detail.mergeInput}
        mergeTargetId={detail.mergeTargetId}
        onMergeInput={detail.setMergeInput}
        onSearch={groupActions.submitMergeSearch}
        onMerge={groupActions.submitMerge}
        onSplit={groupActions.split}
        onReset={groupActions.reset}
        onSelectTarget={groupActions.selectTarget}
      />
      <HistorySection history={history} tz={tz} />
      {remoteDetail?.error && !gone && (
        <p className="warn">Não foi possível carregar os detalhes desta página agora.</p>
      )}
    </>
  );
}

function DetailSiteLink({ data }: { data: DetailResponse }) {
  const external = safeHttpUrl(data.listing.url);
  if (data.gone || external === '#') return null;
  return (
    <a className="btn ghost detail-link" href={external} target="_blank" rel="noopener">
      <Icon name="external" /> Ver no site
    </a>
  );
}

export function DetailPage() {
  const { id } = useParams();
  return <ListingDetail key={id} listingId={Number(id)} />;
}

function ListingDetail({ listingId }: { listingId: number }) {
  const navigate = useNavigate();
  const { session } = useSession();
  const detail = useDetailData(listingId);
  const actions = useTriageActions(
    listingId,
    detail.setData,
    detail.updateTriage,
    detail.isActive,
  );
  const noteForm = useNoteForm(listingId, detail.notes, detail.updateTriage, detail.isActive);
  const groupActions = useGroupActions(
    listingId,
    detail.isActive,
    detail.refreshExtra,
    detail.mergeInput,
    detail.mergeTargetId,
    detail.setMergeTargetId,
  );
  const tz = session?.tz ?? 'America/Sao_Paulo';

  const goBack = () => {
    if (window.history.length > 1) void navigate(-1);
    else void navigate('/novos');
  };

  if (detail.loading && !detail.data) {
    return <p className="empty">Carregando…</p>;
  }

  if (!detail.data) {
    return (
      <div className="detail">
        <BackLink onBack={goBack} />
        <p className="warn" role="alert">
          {detail.error ?? 'Imóvel não encontrado.'}
        </p>
      </div>
    );
  }

  const data = detail.data;

  return (
    <div className="detail">
      <BackLink onBack={goBack} />
      <DetailHeader data={data} actions={actions} />
      <NoteForm detail={detail} noteForm={noteForm} />
      <div id="detail-extra">
        <DetailBase
          data={data}
          extraFailed={detail.extraFailed}
          tz={tz}
          onRetry={() => {
            void detail.refreshExtra(detail.mergeInput);
          }}
        />
        {detail.enriched && (
          <DetailEnriched data={data} detail={detail} groupActions={groupActions} tz={tz} />
        )}
        <DetailSiteLink data={data} />
      </div>
    </div>
  );
}
