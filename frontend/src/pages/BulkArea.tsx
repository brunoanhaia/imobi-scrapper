import { Alert, Stack } from '@mui/material';
import type { ListMode, ListResponse } from '../types';
import type { useBulkActions } from './listHooks';
import { BulkPanel } from './BulkPanel';
import { BulkPreviewPanel } from './BulkPreviewPanel';
import { ListNotice } from './ListNotice';

interface BulkAreaProps {
  mode: ListMode;
  data: ListResponse | null;
  bulk: ReturnType<typeof useBulkActions>;
}

export function BulkArea({ mode, data, bulk }: Readonly<BulkAreaProps>) {
  const showBulk = mode === 'novos' && data !== null && data.total > 0;
  return (
    <Stack spacing={2}>
      {bulk.notice && (
        <ListNotice
          notice={bulk.notice}
          onUndoBulk={(batchId) => {
            void bulk.undoBulk(batchId);
          }}
        />
      )}
      {showBulk && (
        <BulkPanel
          onPreview={(decision) => {
            void bulk.openBulkPreview(decision);
          }}
        />
      )}
      {bulk.bulkError && !bulk.bulkPreview && <Alert severity="warning">{bulk.bulkError}</Alert>}
      {bulk.bulkPreview && (
        <BulkPreviewPanel
          preview={bulk.bulkPreview}
          error={bulk.bulkError}
          busy={bulk.bulkBusy}
          onConfirm={() => {
            void bulk.confirmBulk();
          }}
          onCancel={() => {
            bulk.setBulkPreview(null);
            bulk.setBulkError(null);
          }}
        />
      )}
    </Stack>
  );
}
