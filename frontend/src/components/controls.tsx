import type { OverridableComponent } from '@mui/material/OverridableComponent';
import Button, { type ButtonProps, type ButtonTypeMap } from '@mui/material/Button';
import IconButton, { type IconButtonProps, type IconButtonTypeMap } from '@mui/material/IconButton';
import ToggleButton, {
  type ToggleButtonProps,
  type ToggleButtonTypeMap,
} from '@mui/material/ToggleButton';

export const CONTROL_HEIGHT = 40;

export const AppButton = ((props: ButtonProps) => (
  <Button {...props} size="medium" />
)) as OverridableComponent<ButtonTypeMap>;

export const AppIconButton = ((props: IconButtonProps) => (
  <IconButton {...props} size="medium" />
)) as OverridableComponent<IconButtonTypeMap>;

export const AppToggleButton = ((props: ToggleButtonProps) => (
  <ToggleButton {...props} />
)) as OverridableComponent<ToggleButtonTypeMap>;
