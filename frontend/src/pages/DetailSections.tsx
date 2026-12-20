import { Icon } from '../components/Icon';
import {
  Facts,
  Gallery,
  GroupCorrection,
  GroupSection,
  HistorySection,
  TriageButtons,
} from '../components/DetailParts';
import { brl, safeHttpUrl, typeLabel } from '../format';
import type { DetailResponse } from '../types';
import type {
  useDetailData,
  useGroupActions,
  useNoteForm,
  useTriageActions,
} from './detailHooks';

export function DetailHeader({
  data,
  actions,
}: Readonly<{
  data: DetailResponse;
  actions: ReturnType<typeof useTriageActions>;
}>) {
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

export function NoteForm({
  detail,
  noteForm,
}: Readonly<{
  detail: ReturnType<typeof useDetailData>;
  noteForm: ReturnType<typeof useNoteForm>;
}>) {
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

export function DetailBase({
  data,
  extraFailed,
  tz,
  onRetry,
}: Readonly<{
  data: DetailResponse;
  extraFailed: boolean;
  tz: string;
  onRetry: () => void;
}>) {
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

export function DetailEnriched({
  data,
  detail,
  groupActions,
  tz,
}: Readonly<{
  data: DetailResponse;
  detail: ReturnType<typeof useDetailData>;
  groupActions: ReturnType<typeof useGroupActions>;
  tz: string;
}>) {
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

export function DetailSiteLink({ data }: Readonly<{ data: DetailResponse }>) {
  const external = safeHttpUrl(data.listing.url);
  if (data.gone || external === '#') return null;
  return (
    <a className="btn ghost detail-link" href={external} target="_blank" rel="noopener">
      <Icon name="external" /> Ver no site
    </a>
  );
}
