import { Box, Paper, Typography } from '@mui/material';
import { areaOrDash, brlOrDash, formatDateTime, intOrDash } from '../format';
import type { DetailResponse, ListingDetail as ListingDetailData, TriageInfo } from '../types';

interface FactsProps {
  listing: ListingDetailData;
  triage: TriageInfo;
  detail: DetailResponse['detail'];
  tz: string;
}

export function Facts({ listing, triage, detail, tz }: Readonly<FactsProps>) {
  const condo = detail?.condo_fee ?? listing.condo_fee;
  const iptu = detail?.iptu ?? listing.iptu;
  const land = detail?.area_land ?? listing.area_land;
  const areaLabel = listing.property_type === 'apartment' ? 'Área útil' : 'Área da casa';
  const items: [string, string][] = [
    [areaLabel, areaOrDash(listing.area_usable)],
    ['Terreno', areaOrDash(land)],
    ['Quartos', intOrDash(listing.bedrooms)],
    ['Banheiros', intOrDash(listing.bathrooms)],
    ['Vagas', intOrDash(listing.parking)],
    ['Condomínio', condo ? brlOrDash(condo) : '—'],
    ['IPTU', iptu ? brlOrDash(iptu) : '—'],
    ['Fonte', listing.source_id],
    ['Inserido', formatDateTime(listing.first_seen_at, tz)],
  ];
  if (triage.classified_at) {
    items.push(['Classificado', formatDateTime(triage.classified_at, tz)]);
  }
  return (
    <Box
      component="ul"
      sx={{
        listStyle: 'none',
        m: 0,
        mb: 2,
        p: 0,
        display: 'grid',
        gridTemplateColumns: { xs: '1fr', sm: '1fr 1fr' },
        gap: 1,
      }}
    >
      {items.map(([label, value]) => (
        <Paper
          component="li"
          variant="outlined"
          key={label}
          sx={{ px: 2, py: 1.5, display: 'flex', justifyContent: 'space-between', gap: 1 }}
        >
          <Typography variant="body2">
            {label}
          </Typography>
          <Typography variant="body2" component="b">
            {value}
          </Typography>
        </Paper>
      ))}
    </Box>
  );
}
