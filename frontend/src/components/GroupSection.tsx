import { Chip, Link as MuiLink, Paper, Stack, Typography } from '@mui/material';
import { Link as RouterLink } from 'react-router-dom';
import { brl, intOrDash, safeHttpUrl } from '../format';
import type { GroupListing } from '../types';

export function GroupSection({ group }: Readonly<{ group: GroupListing[] }>) {
  if (group.length === 0) return null;
  return (
    <Paper component="section" variant="outlined" sx={{ p: 2, mb: 2 }}>
      <Typography variant="h6" component="h2">
        Também anunciado em
      </Typography>
      <Stack component="ul" spacing={1} sx={{ listStyle: 'none', m: 0, p: 0 }}>
        {group.map((other) => {
          const url = safeHttpUrl(other.url);
          return (
            <Stack
              component="li"
              key={other.id}
              direction="row"
              spacing={1}
              useFlexGap
              sx={{ flexWrap: 'wrap', alignItems: 'center' }}
            >
              <Chip label={other.source_id} size="small" />
              <Typography variant="body2" sx={{ whiteSpace: 'nowrap' }}>
                R$ {brl(other.price)}
              </Typography>
              {other.price_per_sqm && (
                <Typography variant="body2" sx={{ whiteSpace: 'nowrap' }}>
                  {brl(other.price_per_sqm)}/m²
                </Typography>
              )}
              {other.area_usable && (
                <Typography variant="body2" sx={{ whiteSpace: 'nowrap' }}>
                  {intOrDash(other.area_usable)} m²
                </Typography>
              )}
              <MuiLink component={RouterLink} to={`/imovel/${other.id}`} sx={{ ml: 'auto' }}>
                ver aqui
              </MuiLink>
              {url !== '#' && (
                <MuiLink href={url} target="_blank" rel="noopener">
                  abrir ↗
                </MuiLink>
              )}
            </Stack>
          );
        })}
      </Stack>
    </Paper>
  );
}
