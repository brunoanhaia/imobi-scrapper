import { Box, Tooltip } from '@mui/material';
import { AppButton as Button } from './AppButton';
import CloseRoundedIcon from '@mui/icons-material/CloseRounded';
import FavoriteBorderRoundedIcon from '@mui/icons-material/FavoriteBorderRounded';
import StarBorderRoundedIcon from '@mui/icons-material/StarBorderRounded';
import type { TriageDecision, TriageInfo } from '../types';
import type { Callback } from '../callbacks';

const DECISIONS: readonly TriageDecision[] = ['no', 'maybe', 'yes'];

function decisionLabel(decision: TriageDecision): string {
  if (decision === 'no') return 'Não';
  if (decision === 'maybe') return 'Talvez';
  return 'Interessa';
}

function DecisionIcon({ decision }: Readonly<{ decision: TriageDecision }>) {
  if (decision === 'no') return <CloseRoundedIcon />;
  if (decision === 'maybe') return <StarBorderRoundedIcon />;
  return <FavoriteBorderRoundedIcon />;
}

interface TriageButtonsProps {
  listingId: number;
  interested: TriageInfo['interested'];
  busy: boolean;
  onDecide: Callback<[TriageDecision]>;
}

export function TriageButtons({ listingId, interested, busy, onDecide }: Readonly<TriageButtonsProps>) {
  return (
    <Box
      id="triage-buttons"
      sx={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 1, mb: 2 }}
    >
      {DECISIONS.map((decision) => (
        <Tooltip key={decision} title={decisionLabel(decision)}>
          <Button
            variant={interested === decision ? 'contained' : 'outlined'}
            data-decision={decision}
            data-listing-id={listingId}
            disabled={busy}
            aria-pressed={interested === decision}
            aria-label={decisionLabel(decision)}
            onClick={() => {
              onDecide(decision);
            }}
          >
            <DecisionIcon decision={decision} />
          </Button>
        </Tooltip>
      ))}
    </Box>
  );
}
