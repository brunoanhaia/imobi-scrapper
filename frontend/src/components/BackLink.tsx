import { AppButton as Button } from './AppButton';
import ArrowBackRoundedIcon from '@mui/icons-material/ArrowBackRounded';

interface BackLinkProps {
  onBack: () => void;
}

export function BackLink({ onBack }: Readonly<BackLinkProps>) {
  return (
    <Button
      href="/novos"
      startIcon={<ArrowBackRoundedIcon />}
      onClick={(event) => {
        event.preventDefault();
        onBack();
      }}
      sx={{ mb: 1 }}
    >
      voltar
    </Button>
  );
}
