import { ListingCard } from '../components/ListingCard';
import type { Card, TriageDecision } from '../types';
import type { Callback } from '../callbacks';

interface CardsGridProps {
  cards: Card[];
  busyIds: Set<number>;
  onDecide: Callback<[Card, TriageDecision]>;
}

export function CardsGrid({ cards, busyIds, onDecide }: Readonly<CardsGridProps>) {
  return (
    <>
      {cards.map((card) => (
        <ListingCard
          key={card.id}
          card={card}
          busy={busyIds.has(card.id)}
          onDecide={(decision) => {
            onDecide(card, decision);
          }}
        />
      ))}
    </>
  );
}
