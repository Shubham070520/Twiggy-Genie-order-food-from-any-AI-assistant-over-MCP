// Listens to /api/events. The browser reconnects by itself; each time the stream opens again,
// onReady runs so the page can refetch whatever it might have missed.

import { useEffect, useRef, useState } from 'react';
import type { OrderStatus } from './api';

export type Connection = 'connecting' | 'live' | 'reconnecting';

export interface OrderUpdate {
  order_id: string;
  status: OrderStatus;
  at: string;
}

export function useOrderEvents(
  enabled: boolean,
  onUpdate: (update: OrderUpdate) => void,
  onReady: () => void,
): Connection {
  const [connection, setConnection] = useState<Connection>('connecting');
  const handlers = useRef({ onUpdate, onReady });
  useEffect(() => {
    handlers.current = { onUpdate, onReady };
  });

  useEffect(() => {
    if (!enabled) return;
    const source = new EventSource('/api/events');
    let opened = false;
    source.addEventListener('ready', () => {
      setConnection('live');
      if (opened) handlers.current.onReady(); // Only after a reconnect: the first load fetched.
      opened = true;
    });
    source.addEventListener('order_updated', (event: MessageEvent<string>) => {
      try {
        handlers.current.onUpdate(JSON.parse(event.data) as OrderUpdate);
      } catch {
        // Ignore a malformed event; the next refetch corrects the page.
      }
    });
    source.onerror = () => setConnection(opened ? 'reconnecting' : 'connecting');
    return () => source.close();
  }, [enabled]);

  return connection;
}
