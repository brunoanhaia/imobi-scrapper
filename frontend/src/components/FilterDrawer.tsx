import { Box, Drawer, Stack, Tooltip, Typography } from '@mui/material';
import { AppButton as Button } from './AppButton';
import { AppIconButton as IconButton } from './AppIconButton';
import CloseRoundedIcon from '@mui/icons-material/CloseRounded';
import { FilterForm } from './FilterForm';
import { SavedFilters } from './SavedFilters';
import type { FiltersPayload, Options, SavedFilter } from '../types';
import type { Callback } from '../callbacks';

interface FilterDrawerProps {
  open: boolean;
  onClose: () => void;
  filters: FiltersPayload;
  options: Options;
  savedFilters?: SavedFilter[];
  query: string;
  sort: string;
  onApply: Callback<[URLSearchParams]>;
  onClear: () => void;
  onSavedChange?: () => void;
  showSavedSearches?: boolean;
}

export function FilterDrawer({
  open,
  onClose,
  filters,
  options,
  savedFilters = [],
  query,
  sort,
  onApply,
  onClear,
  onSavedChange,
  showSavedSearches = false,
}: Readonly<FilterDrawerProps>) {
  return (
    <Drawer
      anchor="right"
      open={open}
      onClose={onClose}
      slotProps={{ paper: { 'aria-labelledby': 'filter-drawer-title' } }}
    >
      <Box
        role="presentation"
        sx={{
          width: { xs: '100vw', sm: 400 },
          height: '100%',
          display: 'flex',
          flexDirection: 'column',
          boxSizing: 'border-box',
        }}
      >
        <Stack
          direction="row"
          spacing={1}
          sx={{ alignItems: 'center', justifyContent: 'space-between', p: 2, pb: 1 }}
        >
          <Typography id="filter-drawer-title" variant="h6" component="h2">
            Buscar e filtrar
          </Typography>
          <Tooltip title="Fechar filtros">
            <IconButton aria-label="Fechar filtros" onClick={onClose}>
              <CloseRoundedIcon />
            </IconButton>
          </Tooltip>
        </Stack>
        <Box sx={{ flex: 1, overflowY: 'auto', px: 2, pt: 1, pb: 2 }}>
          <FilterForm
            key={query || 'empty'}
            formId="filter-form"
            filters={filters}
            options={options}
            sort={sort}
            onApply={onApply}
            singleColumn
          />
          {showSavedSearches && (
            <Box sx={{ mt: 2 }}>
              <SavedFilters
                savedFilters={savedFilters}
                query={query}
                onSavedChange={onSavedChange ?? (() => undefined)}
                onNavigate={onClose}
              />
            </Box>
          )}
        </Box>
        <Stack
          direction="row"
          spacing={1}
          sx={{
            p: 2,
            pb: 'calc(16px + env(safe-area-inset-bottom))',
            borderTop: 1,
            borderColor: 'divider',
            bgcolor: 'background.paper',
          }}
        >
          <Button variant="contained" type="submit" form="filter-form" sx={{ flex: 1 }}>
            Aplicar
          </Button>
          <Button variant="outlined" onClick={onClear}>
            Limpar
          </Button>
        </Stack>
      </Box>
    </Drawer>
  );
}
