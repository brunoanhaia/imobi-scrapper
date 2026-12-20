import {
  Alert,
  AppBar,
  BottomNavigation,
  BottomNavigationAction,
  Box,
  Container,
  Divider,
  Drawer,
  IconButton,
  Link as MuiLink,
  List,
  ListItemButton,
  ListItemIcon,
  ListItemText,
  Toolbar,
  Tooltip,
  Typography,
} from '@mui/material';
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
import { useOfflineQueue, useSession, useToast } from '../state';
import type { Callback } from '../callbacks';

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
        <Toolbar>
          <MuiLink
            component={RouterLink}
            to="/novos"
            underline="none"
            color="inherit"
            sx={{ display: 'flex', alignItems: 'baseline', gap: 0.5, minWidth: 0, mr: 'auto' }}
          >
            <Typography variant="subtitle1" noWrap component="span">
              Imóveis Rio Claro
            </Typography>
            <Typography variant="caption" component="span">
              v{session?.version}
            </Typography>
          </MuiLink>
          <Tooltip title="Abrir menu">
            <IconButton
              color="inherit"
              edge="end"
              aria-label="Abrir menu"
              onClick={() => {
                setMenuOpen(true);
              }}
            >
              <MenuRoundedIcon />
            </IconButton>
          </Tooltip>
        </Toolbar>
      </AppBar>

      <Drawer anchor="right" open={menuOpen} onClose={closeMenu}>
        <Box role="presentation" sx={{ width: 260 }}>
          <List>
            {session?.authenticated ? (
              <>
                <ListItemButton component={RouterLink} to="/status" onClick={closeMenu}>
                  <ListItemIcon>
                    <InfoRoundedIcon />
                  </ListItemIcon>
                  <ListItemText primary="Status" />
                </ListItemButton>
                <ListItemButton component={RouterLink} to="/configuracoes/telegram" onClick={closeMenu}>
                  <ListItemIcon>
                    <SendRoundedIcon />
                  </ListItemIcon>
                  <ListItemText primary="Telegram" />
                </ListItemButton>
                {session.backup_enabled && (
                  <ListItemButton component={RouterLink} to="/backup" onClick={closeMenu}>
                    <ListItemIcon>
                      <StorageRoundedIcon />
                    </ListItemIcon>
                    <ListItemText primary="Backup" />
                  </ListItemButton>
                )}
                <Divider />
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

      {!online && (
        <Alert id="offline-banner" severity="warning">
          Sem conexão — as decisões ficam guardadas e são enviadas quando a rede voltar.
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

      <Container component="main" maxWidth="md" sx={{ pt: 1.5, pb: 10 }}>
        <Outlet context={{ setHealthBanner } satisfies LayoutContext} />
      </Container>

      <Box
        component="nav"
        className="tabbar"
        aria-label="Navegação principal"
        sx={{
          position: 'fixed',
          bottom: 0,
          left: 0,
          right: 0,
          zIndex: (theme) => theme.zIndex.appBar,
          borderTop: 1,
          borderColor: 'divider',
          bgcolor: 'background.paper',
        }}
      >
        <BottomNavigation value={activeTab} showLabels sx={{ maxWidth: { md: 640 }, mx: 'auto' }}>
          {TABS.map((tab) => (
            <BottomNavigationAction
              key={tab.to}
              component={RouterLink}
              to={`${tab.to}${carried}`}
              value={tab.to}
              label={tab.label}
              icon={tab.icon}
            />
          ))}
        </BottomNavigation>
      </Box>
    </>
  );
}
