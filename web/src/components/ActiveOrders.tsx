import { rupees, STATUS_LABEL, type Order, type OrderStatus } from '../api';

const STEPS: OrderStatus[] = ['PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY', 'DELIVERED'];

export function OrderProgress({ order }: { order: Order }) {
  if (order.status === 'CANCELLED') return <p className="tag warn">Cancelled</p>;
  const reached = STEPS.indexOf(order.status);
  return (
    <ol className="progress" aria-label="Order progress">
      {STEPS.map((step, index) => (
        <li
          key={step}
          className={index < reached ? 'done' : index === reached ? 'current' : ''}
          aria-current={index === reached ? 'step' : undefined}
        >
          {STATUS_LABEL[step]}
        </li>
      ))}
    </ol>
  );
}

export function ActiveOrders({ orders }: { orders: Order[] }) {
  if (orders.length === 0) return null;
  return (
    <div className="active-orders">
      {orders.map((order) => (
        <div key={order.id} className="active-order">
          <p>
            <strong>{order.restaurant_name}</strong> · {rupees(order.total)}
          </p>
          <p className="muted small">
            {STATUS_LABEL[order.status]}
            {order.eta_minutes !== null && <> · about {order.eta_minutes} min left</>}
          </p>
          <OrderProgress order={order} />
        </div>
      ))}
    </div>
  );
}
