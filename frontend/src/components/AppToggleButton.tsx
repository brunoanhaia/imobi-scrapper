import type { OverridableComponent } from '@mui/material/OverridableComponent';
import ToggleButton, {
  type ToggleButtonProps,
  type ToggleButtonTypeMap,
} from '@mui/material/ToggleButton';

export const AppToggleButton = ((props: ToggleButtonProps) => (
  <ToggleButton {...props} />
)) as OverridableComponent<ToggleButtonTypeMap>;
