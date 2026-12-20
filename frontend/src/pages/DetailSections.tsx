import {
  Alert,
  Box,
  Button,
  Paper,
  Stack,
  TextField,
  Typography,
} from '@mui/material';
import OpenInNewRoundedIcon from '@mui/icons-material/OpenInNewRounded';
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
import { sectionPaperSx } from '../ui';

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
      <Typography variant="h1" component="h1" sx={{ mt: 1, mb: 0.25 }}>
        {typeLabel(listing.property_type)} em {listing.neighborhood ?? 'Rio Claro'}
      </Typography>
      <Stack direction="row" spacing={1} sx={{ alignItems: 'baseline', mb: 1.5 }}>
        <Typography component="strong" sx={{ fontSize: 24, fontWeight: 700 }}>
          R$ {brl(listing.price)}
        </Typography>
        {listing.price_per_sqm && (
          <Typography variant="body2" color="text.secondary">
            R$ {brl(listing.price_per_sqm)}/m²
          </Typography>
        )}
      </Stack>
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
    <Paper
      component="form"
      variant="outlined"
      onSubmit={(event) => {
        event.preventDefault();
        void noteForm.saveNotes();
      }}
      sx={{ ...sectionPaperSx, mb: 1.5 }}
    >
      <TextField
        id="notes"
        name="notes"
        label="Nota"
        multiline
        minRows={3}
        maxRows={8}
        placeholder="Ex.: pedir desconto, condomínio alto, ligar amanhã…"
        value={detail.notes}
        slotProps={{ htmlInput: { maxLength: 2000 } }}
        onChange={(event) => {
          detail.setNotes(event.target.value);
        }}
      />
      <Button
        variant="outlined"
        color="inherit"
        type="submit"
        disabled={noteForm.savingNotes}
        sx={{ mt: 1, width: '100%' }}
      >
        Salvar nota
      </Button>
    </Paper>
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
        <Alert
          severity="warning"
          sx={{ mb: 1.5 }}
          action={
            <Button size="small" color="inherit" onClick={onRetry}>
              Tentar novamente
            </Button>
          }
        >
          Não foi possível carregar os detalhes adicionais.
        </Alert>
      )}
      {gone && (
        <Alert severity="warning" sx={{ mb: 1.5 }}>
          Este anúncio saiu do ar na imobiliária. Ele foi desativado aqui e não aparece mais nas
          listas.
        </Alert>
      )}
      <Gallery photos={photos} />
      <Facts listing={listing} triage={triage} detail={detail} tz={tz} />
      {description && (
        <Paper component="section" variant="outlined" sx={{ ...sectionPaperSx, mb: 1.5 }}>
          <Typography variant="h2" component="h2" sx={{ mb: 1 }}>
            Descrição
          </Typography>
          <Typography variant="body2" color="text.secondary" sx={{ whiteSpace: 'pre-line' }}>
            {description}
          </Typography>
        </Paper>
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
        <Alert severity="warning" sx={{ mb: 1.5 }}>
          Não foi possível carregar os detalhes desta página agora.
        </Alert>
      )}
    </>
  );
}

export function DetailSiteLink({ data }: Readonly<{ data: DetailResponse }>) {
  const external = safeHttpUrl(data.listing.url);
  if (data.gone || external === '#') return null;
  return (
    <Box sx={{ mb: 1.5 }}>
      <Button
        component="a"
        href={external}
        target="_blank"
        rel="noopener"
        variant="outlined"
        color="inherit"
        startIcon={<OpenInNewRoundedIcon />}
      >
        Ver no site
      </Button>
    </Box>
  );
}
