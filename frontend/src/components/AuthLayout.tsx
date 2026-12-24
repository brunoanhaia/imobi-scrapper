import type { ReactNode } from 'react';
import {
  AppBar,
  Container,
  Link as MuiLink,
  Paper,
  Toolbar,
  Typography,
} from '@mui/material';
import { Link as RouterLink } from 'react-router-dom';
import { appName } from '../pageTitle';
import { ThemeModeToggle } from './ThemeModeToggle';

interface AuthLayoutProps {
  version?: string;
  city?: string;
  title: string;
  subtitle: string;
  children: ReactNode;
}

export function AuthLayout({ version, city, title, subtitle, children }: Readonly<AuthLayoutProps>) {
  return (
    <>
      <AppBar position="sticky">
        <Toolbar>
          <MuiLink
            component={RouterLink}
            to="/novos"
            underline="none"
            color="primary"
            sx={{ display: 'flex', alignItems: 'baseline', gap: 0.5, mr: 'auto' }}
          >
            <Typography variant="subtitle1" component="span" sx={{ fontWeight: 700 }}>
              {appName(city)}
            </Typography>
            {version && (
              <Typography
                component="span"
                variant="caption"
                sx={{ color: 'text.secondary', display: { xs: 'none', sm: 'inline' } }}
              >
                v{version}
              </Typography>
            )}
          </MuiLink>
          <ThemeModeToggle />
        </Toolbar>
      </AppBar>
      <Container maxWidth="xs" sx={{ pt: { xs: 4, sm: 8 } }}>
        <Paper
          variant="outlined"
          sx={{ p: { xs: 3, sm: 4 }, boxShadow: '0 4px 12px rgba(0, 0, 0, 0.06)' }}
        >
          <Typography variant="h4" component="h1" sx={{ mb: 1 }}>
            {title}
          </Typography>
          <Typography variant="body2" sx={{ color: 'text.secondary', mb: 3 }}>
            {subtitle}
          </Typography>
          {children}
        </Paper>
      </Container>
    </>
  );
}
