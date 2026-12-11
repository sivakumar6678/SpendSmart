import './NoteDeck.css';

export default function NoteDeck() {
  return <div className="journal-notes" role="img" aria-label="Decorative rupee-note deck">
    {[10, 20, 50, 100].map(value => <div className={`journal-note journal-note-${value}`} key={value} aria-hidden="true">
      <span>₹{value}</span><i>₹</i><small>SPENDSMART</small><strong>₹{value}</strong>
    </div>)}
  </div>;
}
