import { Alert, Box, CircularProgress, Stack } from '@mui/material';
import { useParams } from 'react-router-dom';
import { useSafeNavigate } from '../navigation';
import { useSession } from '../state';
import { BackLink } from '../components/BackLink';
import { DetailBase } from './DetailBase';
import { DetailEnriched } from './DetailEnriched';
import { DetailHeader } from './DetailHeader';
import { DetailSiteLink } from './DetailSiteLink';
import { GroupSection } from '../components/GroupSection';
import { HistorySection } from '../components/HistorySection';
import { NoteForm } from './NoteForm';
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
  const navigate = useSafeNavigate();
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
    detail.refreshExtra,
    detail.mergeInput,
    detail.mergeTargetId,
    detail.setMergeTargetId,
  );
  const tz = session?.tz ?? 'America/Sao_Paulo';

  const goBack = () => {
    if (window.history.length > 1) navigate(-1);
    else navigate('/novos');
  };

  if (detail.loading && !detail.data) {
    return (
      <Stack sx={{ alignItems: 'center', py: 4 }}>
        <CircularProgress aria-label="Carregando…" />
      </Stack>
    );
  }

  if (!detail.data) {
    return (
      <Box>
        <BackLink onBack={goBack} />
        <Alert severity="warning">{detail.error ?? 'Imóvel não encontrado.'}</Alert>
      </Box>
    );
  }

  const data = detail.data;

  return (
    <Box>
      <BackLink onBack={goBack} />
      <DetailHeader data={data} actions={actions} />
      <NoteForm detail={detail} noteForm={noteForm} />
      <Box id="detail-extra">
        <DetailBase
          data={data}
          extraFailed={detail.extraFailed}
          tz={tz}
          onRetry={() => {
            void detail.refreshExtra(detail.mergeInput);
          }}
        />
        <GroupSection group={data.group} />
        <HistorySection history={data.history} tz={tz} />
        {detail.enriched && (
          <DetailEnriched data={data} detail={detail} groupActions={groupActions} />
        )}
        <DetailSiteLink data={data} />
      </Box>
    </Box>
  );
}
