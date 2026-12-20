import type { Theme } from '@mui/material/styles';
import type { SystemStyleObject } from '@mui/system';
import type { TriageDecision } from './types';

export function decisionButtonSx(decision: TriageDecision): SystemStyleObject<Theme> {
  if (decision === 'yes') {
    return {
      bgcolor: 'success.light',
      color: 'success.dark',
      borderColor: 'success.main',
      '&:hover': { bgcolor: 'success.light', borderColor: 'success.dark' },
    };
  }
  if (decision === 'maybe') {
    return {
      bgcolor: 'warning.light',
      color: 'warning.dark',
      borderColor: 'warning.main',
      '&:hover': { bgcolor: 'warning.light', borderColor: 'warning.dark' },
    };
  }
  return {
    bgcolor: 'grey.200',
    color: 'grey.700',
    borderColor: 'grey.300',
    '&:hover': { bgcolor: 'grey.200', borderColor: 'grey.500' },
  };
}

export const pageStackSx: SystemStyleObject<Theme> = {
  display: 'flex',
  flexDirection: 'column',
  gap: 1.5,
};

export const sectionPaperSx: SystemStyleObject<Theme> = {
  p: 1.5,
  border: 1,
  borderColor: 'divider',
  borderRadius: '14px',
  bgcolor: 'background.paper',
};

export const mediaOverlayChipSx: SystemStyleObject<Theme> = {
  position: 'absolute',
  bgcolor: 'rgba(15, 23, 42, 0.78)',
  color: 'common.white',
  fontWeight: 700,
  fontSize: '0.68rem',
  height: 24,
  backdropFilter: 'blur(2px)',
  '& .MuiChip-label': { px: 1 },
};
