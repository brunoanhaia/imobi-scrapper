import {

  Alert,
  AppBar,
  BottomNavigation,
  BottomNavigationAction,
  Box,
  Container,
  Divider,
  Drawer,
  Link as MuiLink,
  List,
  ListItemButton,
  ListItemIcon,
  ListItemText,
  Stack,
  Toolbar,
  Tooltip,
  Typography,
} from '@mui/material';
import { AppButton as Button } from './AppButton';
import { AppIconButton as IconButton } from './AppIconButton';
import AdminPanelSettingsRoundedIcon from '@mui/icons-material/AdminPanelSettingsRounded';
import CloseRoundedIcon from '@mui/icons-material/CloseRounded';
import FavoriteBorderRoundedIcon from '@mui/icons-material/FavoriteBorderRounded';
import FormatListBulletedRoundedIcon from '@mui/icons-material/FormatListBulletedRounded';
import InfoRoundedIcon from '@mui/icons-material/InfoRounded';
import LogoutRoundedIcon from '@mui/icons-material/LogoutRounded';
import MenuRoundedIcon from '@mui/icons-material/MenuRounded';
import SendRoundedIcon from '@mui/icons-material/SendRounded';
import StarBorderRoundedIcon from '@mui/icons-material/StarBorderRounded';
import StorageRoundedIcon from '@mui/icons-material/StorageRounded';
import { useState } from 'react';
import { Link as RouterLink, Outlet, useLocation, useOutletContext } from 'react-router-dom';
import { appName } from '../pageTitle';
import { useOfflineQueue, useSession, useToast } from '../state';
import type { Callback } from '../callbacks';
import { ThemeModeToggle } from './ThemeModeToggle';

const TABS = [
  {
    to: '/novos',
    label: 'Novos',
    icon: <FormatListBulletedRoundedIcon />,
    modes: ['novos', 'deck'],
  },
  {
    to: '/interessados',
    label: 'Interessados',
    icon: <FavoriteBorderRoundedIcon />,
    modes: ['yes'],
  },
  {
    to: '/talvez',
    label: 'Talvez',
    icon: <StarBorderRoundedIcon />,
    modes: ['maybe'],
  },
  {
    to: '/descartados',
    label: 'Descartados',
    icon: <CloseRoundedIcon />,
    modes: ['no'],
  },
];

function modeForPath(path: string): string | undefined {
  if (path === '/novos') return 'novos';
  if (path === '/deck') return 'deck';
  if (path === '/interessados') return 'yes';
  if (path === '/talvez') return 'maybe';
  if (path === '/descartados') return 'no';
  return undefined;
}

export interface LayoutContext {
  setHealthBanner: Callback<[string]>;
}

export function useLayoutContext(): LayoutContext {
  return useOutletContext<LayoutContext>();
}

export function carryQuery(search: string): string {
  const params = new URLSearchParams(search);
  for (const key of ['page', 'cursor', 'before']) params.delete(key);
  const value = params.toString();
  return value ? `?${value}` : '';
}

interface LayoutProps {
  healthBanner: string;
  setHealthBanner: Callback<[string]>;
}

export function Layout({ healthBanner, setHealthBanner }: Readonly<LayoutProps>) {
  const { showToast } = useToast();
  const { session, logout } = useSession();
  const { online } = useOfflineQueue();
  const location = useLocation();
  const [menuOpen, setMenuOpen] = useState(false);
  const carried = carryQuery(location.search);
  const mode = modeForPath(location.pathname);
  const activeTab = TABS.find((tab) => mode !== undefined && tab.modes.includes(mode))?.to ?? null;

  const closeMenu = () => {
    setMenuOpen(false);
  };

  const handleLogout = () => {
    closeMenu();
    void logout().catch(() => {
      showToast('Não foi possível sair. Tente novamente.');
    });
  };

  return (
    <>
      <AppBar position="sticky">
        <Toolbar sx={{ gap: 1 }}>
          <MuiLink
            component={RouterLink}
            to="/novos"
            underline="none"
            color="primary"
            sx={{ display: 'flex', alignItems: 'baseline', gap: 0.5, minWidth: 0 }}
          >
            <Typography variant="subtitle1" noWrap component="span" sx={{ fontWeight: 700 }}>
              {appName(session?.city)}
            </Typography>
            <Typography
              variant="caption"
              component="span"
              sx={{ color: 'text.secondary', display: { xs: 'none', sm: 'inline' } }}
            >
              v{session?.version}
            </Typography>
          </MuiLink>
          <Stack
            component="nav"
            direction="row"
            spacing={0.5}
            aria-label="Navegação principal"
            sx={{ display: { xs: 'none', md: 'flex' }, alignItems: 'center', mr: 'auto', ml: 2 }}
          >
            {TABS.map((tab) => (
              <Button
                key={tab.to}
                component={RouterLink}
                to={`${tab.to}${carried}`}
                size="small"
                color={activeTab === tab.to ? 'primary' : 'inherit'}
                aria-current={activeTab === tab.to ? 'page' : undefined}
                sx={{
                  px: 1.5,
                  bgcolor: activeTab === tab.to ? 'action.selected' : 'transparent',
                }}
              >
                {tab.label}
              </Button>
            ))}
          </Stack>
          <Stack direction="row" spacing={1} sx={{ alignItems: 'center', ml: { xs: 'auto', md: 0 } }}>
            <ThemeModeToggle />
            <Tooltip title="Abrir menu">
              <IconButton
                color="inherit"
                edge="end"
                aria-label="Abrir menu"
                onClick={() => {
                  setMenuOpen(true);
                }}
                sx={{ border: 1, borderColor: 'divider' }}
              >
                <MenuRoundedIcon />
              </IconButton>
            </Tooltip>
          </Stack>
        </Toolbar>
      </AppBar>

      <Drawer
        anchor="right"
        open={menuOpen}
        onClose={closeMenu}
        slotProps={{ paper: { 'aria-label': 'Menu' } }}
      >
        <Box role="presentation" sx={{ width: 280 }}>
          <List sx={{ p: 1 }}>
            {session?.authenticated ? (
              <>
                <ListItemButton
                  component={RouterLink}
                  to="/status"
                  selected={location.pathname === '/status'}
                  onClick={closeMenu}
                >
                  <ListItemIcon>
                    <InfoRoundedIcon />
                  </ListItemIcon>
                  <ListItemText primary="Status" />
                </ListItemButton>
                <ListItemButton
                  component={RouterLink}
                  to="/configuracoes/telegram"
                  selected={location.pathname === '/configuracoes/telegram'}
                  onClick={closeMenu}
                >
                  <ListItemIcon>
                    <SendRoundedIcon />
                  </ListItemIcon>
                  <ListItemText primary="Telegram" />
                </ListItemButton>
                {session.backup_enabled && (
                  <ListItemButton
                    component={RouterLink}
                    to="/backup"
                    selected={location.pathname === '/backup'}
                    onClick={closeMenu}
                  >
                    <ListItemIcon>
                      <StorageRoundedIcon />
                    </ListItemIcon>
                    <ListItemText primary="Backup" />
                  </ListItemButton>
                )}
                <ListItemButton component="a" href="/admin" onClick={closeMenu}>
                  <ListItemIcon>
                    <AdminPanelSettingsRoundedIcon />
                  </ListItemIcon>
                  <ListItemText primary="Admin" />
                </ListItemButton>
                <Divider sx={{ my: 1 }} />
                <ListItemButton onClick={handleLogout}>
                  <ListItemIcon>
                    <LogoutRoundedIcon />
                  </ListItemIcon>
                  <ListItemText primary="Sair" />
                </ListItemButton>
              </>
            ) : (
              <ListItemButton component="a" href="/admin/login" onClick={closeMenu}>
                <ListItemIcon>
                  <AdminPanelSettingsRoundedIcon />
                </ListItemIcon>
                <ListItemText primary="Admin" />
              </ListItemButton>
            )}
          </List>
        </Box>
      </Drawer>

      {(!online || healthBanner) && (
        <Container maxWidth="lg" sx={{ pt: { xs: 1, sm: 2 } }}>
          <Stack spacing={1}>
            {!online && (
              <Alert
                id="offline-banner"
                severity="warning"
                sx={{
                  py: { xs: 0.5, sm: 0.75 },
                  '& .MuiAlert-message': {
                    py: 0,
                    fontSize: { xs: '0.75rem', sm: '0.875rem' },
                    lineHeight: 1.4,
                  },
                }}
              >
                Sem conexão — decisões serão enviadas depois.
              </Alert>
            )}
            {healthBanner && (
              <Alert
                severity="warning"
                role="alert"
                action={
                  <MuiLink component={RouterLink} to="/status" color="inherit" underline="always">
                    ver status
                  </MuiLink>
                }
              >
                {healthBanner}
              </Alert>
            )}
          </Stack>
        </Container>
      )}

      <Container
        component="main"
        maxWidth="lg"
        sx={{
          pt: 3,
          pb: {
            xs: 'calc(96px + env(safe-area-inset-bottom))',
            md: 'calc(48px + env(safe-area-inset-bottom))',
          },
        }}
      >
        <Outlet context={{ setHealthBanner } satisfies LayoutContext} />
      </Container>

      <Box
        component="nav"
        aria-label="Navegação principal"
        sx={{
          display: { xs: 'block', md: 'none' },
          position: 'fixed',
          bottom: 0,
          left: 0,
          right: 0,
          zIndex: (theme) => theme.zIndex.appBar,
          borderTop: 1,
          borderColor: 'divider',
          bgcolor: 'background.paper',
          pb: 'env(safe-area-inset-bottom)',
        }}
      >
        <BottomNavigation value={activeTab} showLabels>
          {TABS.map((tab) => (
            <BottomNavigationAction
              key={tab.to}
              component={RouterLink}
              to={`${tab.to}${carried}`}
              value={tab.to}
              label={tab.label}
              icon={tab.icon}
              aria-current={activeTab === tab.to ? 'page' : undefined}
            />
          ))}
        </BottomNavigation>
      </Box>
    </>
  );
}
