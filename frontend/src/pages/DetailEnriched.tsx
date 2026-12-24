import { Alert } from '@mui/material';
import { GroupCorrection } from '../components/GroupCorrection';
import type { DetailResponse } from '../types';
import type { useDetailData, useGroupActions } from './detailHooks';

export function DetailEnriched({
  data,
  detail,
  groupActions,
}: Readonly<{
  data: DetailResponse;
  detail: ReturnType<typeof useDetailData>;
  groupActions: ReturnType<typeof useGroupActions>;
}>) {
  const { listing, group, gone, detail: remoteDetail, merge_search, merge_targets } = data;
  return (
    <>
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
      {remoteDetail?.error && !gone && (
        <Alert severity="warning" sx={{ mb: 2 }}>
          Não foi possível carregar os detalhes desta página agora.
        </Alert>
      )}
    </>
  );
}
