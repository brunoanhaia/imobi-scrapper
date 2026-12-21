import type { OverridableComponent } from '@mui/material/OverridableComponent';
import Button, { type ButtonProps, type ButtonTypeMap } from '@mui/material/Button';

export const CONTROL_HEIGHT = 40;

export const AppButton = ((props: ButtonProps) => (
  <Button {...props} size="medium" />
)) as OverridableComponent<ButtonTypeMap>;
