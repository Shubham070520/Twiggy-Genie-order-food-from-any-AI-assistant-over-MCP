import { rupees, type PreviewCardData } from '../api';

/** From the dataset, never from what Genie says. */
function contents(allergens: string[]): string {
  return allergens.length > 0
    ? `Contains ${allergens.map((a) => a.replace('_', ' ')).join(', ')}`
    : 'None of the allergens we track';
}

export function PreviewCard({
  preview,
  actionable,
  stale,
  busy,
  onConfirm,
  onEdit,
}: {
  preview: PreviewCardData;
  actionable: boolean;
  stale: boolean;
  busy: boolean;
  onConfirm: () => void;
  onEdit: () => void;
}) {
  const cart = preview.cart;
  const total = preview.total ?? cart?.total ?? 0;
  const eta = preview.eta_minutes ?? cart?.eta_minutes ?? null;
  const second = preview.stage === 2;
  const notes = second ? (preview.reasons ?? []) : (preview.warnings ?? []);
  return (
    <section className={`preview ${second ? 'second' : ''}`} aria-label="Order preview">
      <header>
        <h3>{second ? 'Please confirm once more' : 'Order preview'}</h3>
        {cart?.restaurant && <span className="muted">{cart.restaurant.name}</span>}
      </header>
      {cart && (
        <ul>
          {cart.items.map((item) => (
            <li key={item.dish_id}>
              <span>
                {item.quantity} × {item.name}
                {item.allergens && (
                  <span className="muted small contents">{contents(item.allergens)}</span>
                )}
              </span>
              <span>{rupees(item.line_total)}</span>
            </li>
          ))}
        </ul>
      )}
      <div className="preview-total">
        <span>Total</span>
        <strong>{rupees(total)}</strong>
      </div>
      <p className="muted small">
        {eta !== null && <>About {eta} minutes. </>}
        {preview.address && <>To {preview.address}.</>}
      </p>
      {notes.map((note) => (
        <p key={note} className="warning">
          {note}
        </p>
      ))}
      {actionable && !stale && (
        <div className="preview-actions">
          <button type="button" className="button" disabled={busy} onClick={onConfirm}>
            {second ? 'Yes, place it' : 'Confirm order'}
          </button>
          <button type="button" className="button secondary" disabled={busy} onClick={onEdit}>
            Edit
          </button>
        </div>
      )}
      {actionable && stale && (
        <p className="muted small">The cart changed, so ask Genie for a new preview.</p>
      )}
    </section>
  );
}
