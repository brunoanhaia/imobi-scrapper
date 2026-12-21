import { useCallback, useRef, useState, type FormEvent } from 'react';
import {
  Accordion,
  AccordionDetails,
  AccordionSummary,
  Alert,
  Box,
  Checkbox,
  Chip,
  FormControlLabel,
  Link as MuiLink,
  Stack,
  TextField,
  Typography,
} from '@mui/material';
import { AppButton as Button } from './AppButton';
import ExpandMoreRoundedIcon from '@mui/icons-material/ExpandMoreRounded';
import { Link as RouterLink } from 'react-router-dom';
import { api, ApiError } from '../api';
import type { SavedFilter } from '../types';

interface SavedFiltersProps {
  savedFilters: SavedFilter[];
  query: string;
  onSavedChange: () => void;
  onNavigate?: () => void;
}

export function SavedFilters({
  savedFilters,
  query,
  onSavedChange,
  onNavigate,
}: Readonly<SavedFiltersProps>) {
  const [savedName, setSavedName] = useState('');
  const [savedDefault, setSavedDefault] = useState(false);
  const [savedError, setSavedError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const savingRef = useRef(false);
  const [error, setError] = useState<string | null>(null);

  const runAction = useCallback(
    async (action: () => Promise<unknown>) => {
      setError(null);
      try {
        await action();
        onSavedChange();
      } catch (err) {
        setError(err instanceof ApiError ? err.message : 'Não foi possível concluir a ação.');
      }
    },
    [onSavedChange],
  );

  const saveSearch = async () => {
    if (savingRef.current) return;
    const name = savedName.trim();
    if (!name) return;
    savingRef.current = true;
    setSaving(true);
    setSavedError(null);
    try {
      await api('/api/saved-filters', {
        method: 'POST',
        json: { name, query, is_default: savedDefault },
      });
      setSavedName('');
      setSavedDefault(false);
      onSavedChange();
    } catch (err) {
      setSavedError(err instanceof ApiError ? err.message : 'Não foi possível salvar.');
    } finally {
      savingRef.current = false;
      setSaving(false);
    }
  };

  const handleSave = (event: FormEvent) => {
    event.preventDefault();
    void saveSearch();
  };

  return (
    <Stack spacing={2}>
      {savedFilters.length > 0 && (
        <Accordion variant="outlined" disableGutters>
          <AccordionSummary expandIcon={<ExpandMoreRoundedIcon />}>
            <Typography>Buscas salvas</Typography>
          </AccordionSummary>
          <AccordionDetails>
            <Stack component="ul" spacing={1} sx={{ listStyle: 'none', m: 0, p: 0 }}>
              {savedFilters.map((saved) => (
                <Stack
                  component="li"
                  key={saved.id}
                  direction="row"
                  spacing={1}
                  sx={{ flexWrap: 'wrap', alignItems: 'center' }}
                >
                  <MuiLink
                    component={RouterLink}
                    to={saved.query ? `?${saved.query}` : '?'}
                    onClick={() => {
                      onNavigate?.();
                    }}
                  >
                    {saved.name}
                  </MuiLink>
                  {saved.is_default && <Chip label="padrão" size="small" />}
                  <Button
                    size="small"
                    onClick={() => {
                      void runAction(() =>
                        api(`/api/saved-filters/${saved.id}/default`, {
                          method: 'POST',
                          json: {},
                        }),
                      );
                    }}
                  >
                    padrão
                  </Button>
                  <Button
                    size="small"
                    color="error"
                    onClick={() => {
                      void runAction(() =>
                        api(`/api/saved-filters/${saved.id}`, { method: 'DELETE' }),
                      );
                    }}
                  >
                    excluir
                  </Button>
                </Stack>
              ))}
            </Stack>
            {error && (
              <Alert severity="warning" sx={{ mt: 1 }}>
                {error}
              </Alert>
            )}
          </AccordionDetails>
        </Accordion>
      )}

      <Accordion variant="outlined" disableGutters>
        <AccordionSummary expandIcon={<ExpandMoreRoundedIcon />}>
          <Typography>Salvar busca atual</Typography>
        </AccordionSummary>
        <AccordionDetails>
          <Box component="form" onSubmit={handleSave}>
            <Stack
              direction={{ xs: 'column', sm: 'row' }}
              spacing={1}
              sx={{ alignItems: { sm: 'center' } }}
            >
              <TextField
                id="saved-filter-name"
                name="name"
                label="Nome"
                placeholder="Ex.: casas 3q Centro"
                size="small"
                required
                value={savedName}
                slotProps={{ htmlInput: { maxLength: 120 } }}
                onChange={(event) => {
                  setSavedName(event.target.value);
                }}
                sx={{ flex: 1 }}
              />
              <FormControlLabel
                control={
                  <Checkbox
                    checked={savedDefault}
                    onChange={(event) => {
                      setSavedDefault(event.target.checked);
                    }}
                  />
                }
                label="padrão"
              />
              <Button
                variant="outlined"
                type="submit"
                disabled={saving}
                sx={{ flexShrink: 0, height: 40 }}
              >
                Salvar
              </Button>
            </Stack>
            {savedError && (
              <Alert severity="warning" sx={{ mt: 1 }}>
                {savedError}
              </Alert>
            )}
          </Box>
        </AccordionDetails>
      </Accordion>
    </Stack>
  );
}
