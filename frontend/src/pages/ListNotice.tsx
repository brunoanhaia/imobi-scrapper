import { Alert } from '@mui/material';
import { AppButton as Button } from '../components/AppButton';
import type { Callback } from '../callbacks';
import type { BulkNotice } from './listHelpers';

export function ListNotice({
  notice,
  onUndoBulk,
}: Readonly<{
  notice: BulkNotice;
  onUndoBulk: Callback<[string]>;
}>) {
  const batchId = notice.kind === 'applied' ? notice.batchId : undefined;
  return (
    <Alert
      severity="info"
      action={
        batchId ? (
          <Button
            size="small"
            color="inherit"
            onClick={() => {
              onUndoBulk(batchId);
            }}
          >
            Desfazer lote
          </Button>
        ) : undefined
      }
    >
      {notice.text}
    </Alert>
  );
}
