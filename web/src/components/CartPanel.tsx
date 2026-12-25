import { useState } from 'react';
import { api, rupees, type Cart, type HostGroup } from '../api';
import { ErrorNote, messageOf } from '../ui';

const MAX_QUANTITY = 50; // The server's limit per dish.

export function CartPanel({
  cart,
  addedBy,
  loading,
  onChange,
}: {
  cart: Cart | null;
  addedBy: HostGroup['added'];
  loading: boolean;
  onChange: (cart: Cart) => void;
}) {
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function run(key: string, action: () => Promise<Cart>) {
    setBusy(key);
    setError(null);
    try {
      onChange(await action());
    } catch (failure) {
      setError(messageOf(failure));
    } finally {
      setBusy(null);
    }
  }

  if (loading && !cart) return <p className="muted">Loading your cart…</p>;
  if (!cart || cart.items.length === 0) {
    return (
      <div className="empty">
        <p>Your cart is empty.</p>
        <p className="muted">Ask Genie for something, like “a spicy veg biryani under ₹300”.</p>
      </div>
    );
  }

  return (
    <div className="cart">
      {cart.restaurant && (
        <p className="cart-restaurant">
          From <strong>{cart.restaurant.name}</strong>
          {!cart.restaurant.is_open && <span className="tag warn">Closed now</span>}
        </p>
      )}
      <ul className="cart-items">
        {cart.items.map((item) => (
          <li key={item.dish_id} className="cart-item">
            <div className="cart-item-name">
              <span>{item.name}</span>
              <span className="muted">{rupees(item.unit_price)} each</span>
              {addedBy
                .filter((added) => added.dish_id === item.dish_id)
                .map((added, i) => (
                  <span key={i} className="muted small">
                    {added.quantity} added by {added.name}
                  </span>
                ))}
              {item.conflict && <span className="conflict">{item.conflict.message}</span>}
            </div>
            <div className="stepper" role="group" aria-label={`Quantity of ${item.name}`}>
              <button
                type="button"
                aria-label={item.quantity === 1 ? `Remove ${item.name}` : `One less ${item.name}`}
                disabled={busy !== null}
                onClick={() =>
                  void run(item.dish_id, () => api.setQuantity(item.dish_id, item.quantity - 1))
                }
              >
                {item.quantity === 1 ? '×' : '−'}
              </button>
              <span aria-live="polite">{item.quantity}</span>
              <button
                type="button"
                aria-label={`One more ${item.name}`}
                disabled={busy !== null || item.quantity >= MAX_QUANTITY}
                onClick={() =>
                  void run(item.dish_id, () => api.setQuantity(item.dish_id, item.quantity + 1))
                }
              >
                +
              </button>
            </div>
            <span className="cart-line-total">{rupees(item.line_total)}</span>
          </li>
        ))}
      </ul>
      <div className="cart-total">
        <span>Total</span>
        <strong>{rupees(cart.total)}</strong>
      </div>
      {cart.eta_minutes !== null && (
        <p className="muted">Arrives in about {cart.eta_minutes} minutes.</p>
      )}
      {cart.problems.map((problem) => (
        <p key={problem.code + problem.message} className="conflict">
          {problem.message}
        </p>
      ))}
      {cart.warnings.map((warning) => (
        <p key={warning} className="warning">
          {warning}
        </p>
      ))}
      {error && <ErrorNote message={error} />}
      <p className="muted small">To order, ask Genie to place it. You’ll see a preview first.</p>
      <button
        type="button"
        className="button link"
        disabled={busy !== null}
        onClick={() => void run('empty', api.emptyCart)}
      >
        Empty the cart
      </button>
    </div>
  );
}
