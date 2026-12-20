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
      <AppBar
        position="sticky"
        sx={{ bgcolor: '#0f172a', color: 'common.white', border: 0 }}
      >
        <Toolbar
          sx={{
            minHeight: { xs: 56, sm: 64 },
            px: { xs: 1.5, sm: 2 },
            gap: 1,
          }}
        >
          <MuiLink
            component={RouterLink}
            to="/novos"
            underline="none"
            color="inherit"
            sx={{
              display: 'flex',
              alignItems: 'baseline',
              gap: 0.5,
              minWidth: 0,
              mr: 'auto',
            }}
          >
            <Typography
              component="span"
              noWrap
              sx={{
                fontWeight: 700,
                letterSpacing: '.2px',
                fontSize: { xs: '0.88rem', sm: '1.05rem' },
              }}
            >
              Imóveis Rio Claro
            </Typography>
            <Typography
              component="span"
              variant="caption"
              sx={{
                display: { xs: 'none', sm: 'inline' },
                opacity: 0.7,
                flexShrink: 0,
              }}
            >
              v{session?.version}
            </Typography>
          </MuiLink>

          {session?.authenticated ? (
            <Stack direction="row" spacing={{ xs: 0.25, sm: 0.5 }} sx={{ alignItems: 'center', flexShrink: 0 }}>
              <MuiLink
                component={RouterLink}
                to="/status"
                color="inherit"
                underline="hover"
                sx={{ px: { xs: 0.25, sm: 1 }, py: 0.75, fontSize: { xs: 12, sm: 14 } }}
              >
                status
              </MuiLink>
              <MuiLink
                component={RouterLink}
                to="/configuracoes/telegram"
                color="inherit"
                underline="hover"
                sx={{ px: { xs: 0.25, sm: 1 }, py: 0.75, fontSize: { xs: 12, sm: 14 } }}
              >
                telegram
              </MuiLink>
              {session.backup_enabled && (
                <MuiLink
                  component={RouterLink}
                  to="/backup"
                  color="inherit"
                  underline="hover"
                  sx={{ px: { xs: 0.25, sm: 1 }, py: 0.75, fontSize: { xs: 12, sm: 14 } }}
                >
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
                <Button
                  type="submit"
                  color="inherit"
                  size="small"
                  sx={{
                    minHeight: 36,
                    minWidth: 0,
                    px: { xs: 0.25, sm: 1 },
                    fontSize: { xs: 12, sm: 14 },
                    color: 'rgba(203, 213, 225, 0.95)',
                  }}
                >
                  sair
                </Button>
              </Box>
            </Stack>
          ) : (
            <Button
              component="a"
              href="/admin/login"
              color="inherit"
              size="small"
              sx={{ minHeight: 36, px: 1, fontSize: 13 }}
            >
              admin
            </Button>
          )}
        </Toolbar>
      </AppBar>

      {!online && (
        <Alert
          id="offline-banner"
          severity="warning"
          sx={{ borderRadius: 0, justifyContent: 'center', py: 0.5 }}
        >
          Sem conexão — as decisões ficam guardadas e são enviadas quando a rede voltar.
        </Alert>
      )}

      {healthBanner && (
        <Alert
          severity="warning"
          role="alert"
          sx={{ maxWidth: 720, mx: 'auto', mt: 1.5, px: 1.5 }}
          action={
            <MuiLink component={RouterLink} to="/status" color="inherit" underline="always">
              ver status
            </MuiLink>
          }
        >
          {healthBanner}
        </Alert>
      )}

      <Container
        component="main"
        maxWidth="md"
        sx={{
          maxWidth: 720,
          px: { xs: 1.5, sm: 2 },
          pt: 1.5,
          pb: 'calc(80px + env(safe-area-inset-bottom))',
        }}
      >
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
          pb: 'env(safe-area-inset-bottom)',
        }}
      >
        <BottomNavigation
          value={activeTab}
          showLabels
          sx={{
            height: 56,
            bgcolor: 'transparent',
            '& .MuiBottomNavigationAction-root': {
              minWidth: 0,
              px: 0,
              color: 'text.secondary',
            },
            '& .MuiBottomNavigationAction-label': {
              fontSize: { xs: '0.68rem', sm: '0.78rem' },
              whiteSpace: 'nowrap',
            },
            '& .MuiSvgIcon-root': {
              fontSize: { xs: 20, sm: 24 },
            },
          }}
        >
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
