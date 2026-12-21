import type { OverridableComponent } from '@mui/material/OverridableComponent';
import IconButton, { type IconButtonProps, type IconButtonTypeMap } from '@mui/material/IconButton';

export const AppIconButton = ((props: IconButtonProps) => (
  <IconButton {...props} size="medium" />
)) as OverridableComponent<IconButtonTypeMap>;
