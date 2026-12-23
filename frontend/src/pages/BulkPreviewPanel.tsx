import { Alert, Paper, Stack, Typography } from '@mui/material';
import { AppButton as Button } from '../components/AppButton';
import type { BulkPreview } from '../types';

interface BulkPreviewPanelProps {
  preview: BulkPreview;
  error: string | null;
  busy: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}

export function BulkPreviewPanel({ preview, error, busy, onConfirm, onCancel }: Readonly<BulkPreviewPanelProps>) {
  const noun = preview.count === 1 ? 'imóvel' : 'imóveis';
  const message = error ?? preview.error;
  return (
    <Paper variant="outlined" component="section" sx={{ p: 2 }} aria-live="polite">
      <Typography variant="h6" component="h2">
        {preview.decision_label}: {preview.count} {noun}
      </Typography>
      {message && (
        <Alert severity="warning" sx={{ mt: 1 }}>
          {message}
        </Alert>
      )}
      <Stack direction="row" spacing={1} sx={{ mt: 2 }}>
        <Button variant="contained" disabled={busy || preview.too_many} onClick={onConfirm}>
          Confirmar
        </Button>
        <Button variant="outlined" disabled={busy} onClick={onCancel}>
          Cancelar
        </Button>
      </Stack>
    </Paper>
  );
}
