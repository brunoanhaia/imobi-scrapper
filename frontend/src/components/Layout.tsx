import {
  Alert,
  AppBar,
  BottomNavigation,
  BottomNavigationAction,
  Box,
  Button,
  Container,
  Link as MuiLink,
  Stack,
  Toolbar,
  Typography,
} from '@mui/material';
import CloseRoundedIcon from '@mui/icons-material/CloseRounded';
import FavoriteBorderRoundedIcon from '@mui/icons-material/FavoriteBorderRounded';
import FormatListBulletedRoundedIcon from '@mui/icons-material/FormatListBulletedRounded';
import StarBorderRoundedIcon from '@mui/icons-material/StarBorderRounded';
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
  const carried = carryQuery(location.search);
  const mode = modeForPath(location.pathname);
  const activeTab = TABS.find((tab) => mode !== undefined && tab.modes.includes(mode))?.to ?? null;

  const handleLogout = () => {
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
            color="inherit"
            sx={{ display: 'flex', alignItems: 'baseline', gap: 0.5, minWidth: 0, mr: 'auto' }}
          >
            <Typography variant="subtitle2" noWrap component="span">
              Imóveis Rio Claro
            </Typography>
            <Typography variant="caption" component="span" sx={{ display: { xs: 'none', sm: 'inline' } }}>
              v{session?.version}
            </Typography>
          </MuiLink>

          {session?.authenticated ? (
            <Stack direction="row" spacing={0.5} sx={{ flexShrink: 0 }}>
              <MuiLink component={RouterLink} to="/status" color="inherit" underline="hover" variant="body2">
                status
              </MuiLink>
              <MuiLink component={RouterLink} to="/configuracoes/telegram" color="inherit" underline="hover" variant="body2">
                telegram
              </MuiLink>
              {session.backup_enabled && (
                <MuiLink component={RouterLink} to="/backup" color="inherit" underline="hover" variant="body2">
                  backup
                </MuiLink>
              )}
              <Box
                component="form"
                className="logout-form"
                onSubmit={(event) => {
                  event.preventDefault();
                  handleLogout();
                }}
                sx={{ m: 0 }}
              >
                <Button type="submit" color="inherit" size="small">
                  sair
                </Button>
              </Box>
            </Stack>
          ) : (
            <Button component="a" href="/admin/login" color="inherit" size="small">
              admin
            </Button>
          )}
        </Toolbar>
      </AppBar>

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
        sx={{ position: 'fixed', bottom: 0, left: 0, right: 0, zIndex: (theme) => theme.zIndex.appBar }}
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
            />
          ))}
        </BottomNavigation>
      </Box>
    </>
  );
}
