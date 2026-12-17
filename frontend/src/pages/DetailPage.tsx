import { useNavigate, useParams } from 'react-router-dom';
import { useSession } from '../state';
import { BackLink } from '../components/DetailParts';
import { DetailBase, DetailEnriched, DetailHeader, DetailSiteLink, NoteForm } from './DetailSections';
import {
  useDetailData,
  useGroupActions,
  useNoteForm,
  useTriageActions,
} from './detailHooks';

export function DetailPage() {
  const { id } = useParams();
  return <ListingDetail key={id} listingId={Number(id)} />;
}

function ListingDetail({ listingId }: Readonly<{ listingId: number }>) {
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
    // eslint-disable-next-line @typescript-eslint/no-floating-promises -- SPA navigation result can be ignored
    if (window.history.length > 1) navigate(-1);
    // eslint-disable-next-line @typescript-eslint/no-floating-promises -- SPA navigation result can be ignored
    else navigate('/novos');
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
