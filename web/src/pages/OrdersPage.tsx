import { useCallback, useEffect, useState } from 'react';
import { api, rupees, STATUS_LABEL, type Order, type OrderSummary } from '../api';
import { OrderProgress } from '../components/ActiveOrders';
import { ErrorNote, messageOf, Spinner } from '../ui';
import { useOrderEvents } from '../useOrderEvents';
import { ConnectionBadge } from './ChatPage';

export function OrdersPage() {
  const [orders, setOrders] = useState<OrderSummary[] | null>(null);
  const [open, setOpen] = useState<Order | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [cancelling, setCancelling] = useState(false);

  const load = useCallback(async () => {
    setError(null);
    try {
      setOrders(await api.orders());
    } catch (failure) {
      setError(messageOf(failure));
    }
  }, []);

  const show = useCallback(async (id: string) => {
    setActionError(null);
    try {
      setOpen(await api.order(id));
    } catch (failure) {
      setActionError(messageOf(failure));
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const connection = useOrderEvents(
    orders !== null,
    (update) => {
      void load();
      if (open?.id === update.order_id) void show(update.order_id);
    },
    () => {
      void load();
      if (open) void show(open.id);
    },
  );

  async function cancel(order: Order) {
    setCancelling(true);
    setActionError(null);
    try {
      await api.cancelOrder(order.id);
      await Promise.all([load(), show(order.id)]);
    } catch (failure) {
      setActionError(messageOf(failure));
    } finally {
      setCancelling(false);
    }
  }

  if (error) return <ErrorNote message={error} onRetry={() => void load()} />;
  if (orders === null) return <Spinner label="Loading your orders…" />;

  return (
    <main className="page">
      <div className="page-head">
        <h1>Your orders</h1>
        <ConnectionBadge connection={connection} />
      </div>
      {orders.length === 0 ? (
        <div className="panel empty">
          <p>No orders yet.</p>
          <p className="muted">Orders you place with Genie or a connected assistant show here.</p>
        </div>
      ) : (
        <ul className="order-list">
          {orders.map((summary) => {
            const expanded = open?.id === summary.id;
            return (
              <li key={summary.id} className="panel">
                <button
                  type="button"
                  className="order-row"
                  aria-expanded={expanded}
                  onClick={() => (expanded ? setOpen(null) : void show(summary.id))}
                >
                  <span>
                    <strong>{summary.restaurant_name}</strong>
                    <span className="muted small">
                      {' '}
                      ·{' '}
                      {new Date(summary.placed_at).toLocaleString('en-IN', {
                        dateStyle: 'medium',
                        timeStyle: 'short',
                      })}
                    </span>
                  </span>
                  <span className={`tag status-${summary.status.toLowerCase()}`}>
                    {STATUS_LABEL[summary.status]}
                  </span>
                  <span>{rupees(summary.total)}</span>
                </button>
                {expanded && open && (
                  <div className="order-detail">
                    <OrderProgress order={open} />
                    <ul className="plain">
                      {open.items.map((item) => (
                        <li key={item.dish_id}>
                          {item.quantity} × {item.name} · {rupees(item.line_total)}
                        </li>
                      ))}
                    </ul>
                    <p className="muted small">
                      To {open.address}
                      {open.eta_minutes !== null && <> · about {open.eta_minutes} min left</>}
                    </p>
                    {actionError && <ErrorNote message={actionError} />}
                    {open.can_cancel && (
                      <button
                        type="button"
                        className="button secondary"
                        disabled={cancelling}
                        onClick={() => void cancel(open)}
                      >
                        {cancelling ? 'Cancelling…' : 'Cancel order'}
                      </button>
                    )}
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </main>
  );
}
