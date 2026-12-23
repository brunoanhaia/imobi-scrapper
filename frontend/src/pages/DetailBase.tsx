import { Alert, Paper, Typography } from '@mui/material';
import { AppButton as Button } from '../components/AppButton';
import { Facts } from '../components/Facts';
import { Gallery } from '../components/Gallery';
import type { DetailResponse } from '../types';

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
          sx={{ mb: 2 }}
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
        <Alert severity="warning" sx={{ mb: 2 }}>
          Este anúncio saiu do ar na imobiliária. Ele foi desativado aqui e não aparece mais nas
          listas.
        </Alert>
      )}
      <Gallery photos={photos} />
      <Facts listing={listing} triage={triage} detail={detail} tz={tz} />
      {description && (
        <Paper component="section" variant="outlined" sx={{ p: 2, mb: 2 }}>
          <Typography variant="h6" component="h2">
            Descrição
          </Typography>
          <Typography variant="body2" sx={{ whiteSpace: 'pre-line' }}>
            {description}
          </Typography>
        </Paper>
      )}
    </>
  );
}
