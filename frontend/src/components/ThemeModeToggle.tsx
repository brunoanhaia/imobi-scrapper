import { useState } from 'react';
import {

  ListItemIcon,
  ListItemText,
  Menu,
  MenuItem,
  Tooltip,
} from '@mui/material';
import { AppIconButton as IconButton } from './AppIconButton';
import CheckRoundedIcon from '@mui/icons-material/CheckRounded';
import DarkModeRoundedIcon from '@mui/icons-material/DarkModeRounded';
import LightModeRoundedIcon from '@mui/icons-material/LightModeRounded';
import SettingsBrightnessRoundedIcon from '@mui/icons-material/SettingsBrightnessRounded';
import { useColorScheme } from '@mui/material/styles';

const MODES = [
  { value: 'light', label: 'Claro', icon: <LightModeRoundedIcon fontSize="small" /> },
  { value: 'dark', label: 'Escuro', icon: <DarkModeRoundedIcon fontSize="small" /> },
  { value: 'system', label: 'Sistema', icon: <SettingsBrightnessRoundedIcon fontSize="small" /> },
] as const;

function modeIcon(mode: string | undefined) {
  if (mode === 'light') return <LightModeRoundedIcon />;
  if (mode === 'dark') return <DarkModeRoundedIcon />;
  return <SettingsBrightnessRoundedIcon />;
}

export function ThemeModeToggle() {
  const { mode, setMode } = useColorScheme();
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  const current = mode ?? 'system';
  const currentLabel = MODES.find((item) => item.value === current)?.label ?? 'Sistema';

  return (
    <>
      <Tooltip title={`Tema: ${currentLabel}`}>
        <IconButton
          color="inherit"
          aria-label={`Tema: ${currentLabel}`}
          onClick={(event) => {
            setAnchor(event.currentTarget);
          }}
          sx={{ border: 1, borderColor: 'divider' }}
        >
          {modeIcon(current)}
        </IconButton>
      </Tooltip>
      <Menu
        anchorEl={anchor}
        open={Boolean(anchor)}
        onClose={() => {
          setAnchor(null);
        }}
      >
        {MODES.map((item) => (
          <MenuItem
            key={item.value}
            selected={current === item.value}
            onClick={() => {
              setMode(item.value);
              setAnchor(null);
            }}
          >
            <ListItemIcon>{item.icon}</ListItemIcon>
            <ListItemText>{item.label}</ListItemText>
            {current === item.value && <CheckRoundedIcon fontSize="small" />}
          </MenuItem>
        ))}
      </Menu>
    </>
  );
}
