import { Box } from '@mui/material';
import { AppButton as Button } from '../components/AppButton';
import OpenInNewRoundedIcon from '@mui/icons-material/OpenInNewRounded';
import { safeHttpUrl } from '../format';
import type { DetailResponse } from '../types';

export function DetailSiteLink({ data }: Readonly<{ data: DetailResponse }>) {
  const external = safeHttpUrl(data.listing.url);
  if (data.gone || external === '#') return null;
  return (
    <Box sx={{ mb: 2 }}>
      <Button
        component="a"
        href={external}
        target="_blank"
        rel="noopener"
        variant="outlined"
        startIcon={<OpenInNewRoundedIcon />}
      >
        Ver no site
      </Button>
    </Box>
  );
}
