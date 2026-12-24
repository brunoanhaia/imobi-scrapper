import { Stack, Typography } from '@mui/material';
import { TriageButtons } from '../components/TriageButtons';
import { brl, typeLabel } from '../format';
import type { DetailResponse } from '../types';
import { useSession } from '../state';
import type { useTriageActions } from './detailHooks';

export function DetailHeader({
  data,
  actions,
}: Readonly<{
  data: DetailResponse;
  actions: ReturnType<typeof useTriageActions>;
}>) {
  const { listing, triage } = data;
  const { session } = useSession();
  const place = listing.neighborhood ?? session?.city ?? listing.city;
  return (
    <>
      <Typography variant="h4" component="h1" sx={{ mt: 1 }}>
        {typeLabel(listing.property_type)}
        {place ? ` em ${place}` : ''}
      </Typography>
      <Stack direction="row" spacing={1} sx={{ alignItems: 'baseline', mb: 2 }}>
        <Typography variant="h5" component="strong">
          R$ {brl(listing.price)}
        </Typography>
        {listing.price_per_sqm && (
          <Typography variant="body2">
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
