// Sends one chat turn and reads the server-sent events it streams back.

import { ApiError, problemFrom } from './api';

export type ChatEvent =
  | { type: 'text_delta'; data: { text: string } }
  | { type: 'tool_start'; data: { id: string; name: string } }
  | {
      type: 'tool_result';
      data: { id: string; name: string; ok: boolean; code: string | null; summary: string };
    }
  | { type: 'cart_updated'; data: { cart: unknown } }
  | { type: 'preview'; data: Record<string, unknown> }
  | {
      type: 'done';
      data: { conversation_id: string; message_id: number; awaiting_confirmation: boolean };
    }
  | { type: 'error'; data: { code: string; message: string } };

/** Splits a stream of text into SSE events. Comment lines (heartbeats) are skipped. */
export function parseEvents(buffer: string): { events: ChatEvent[]; rest: string } {
  const events: ChatEvent[] = [];
  const blocks = buffer.replace(/\r\n/g, '\n').split('\n\n');
  const rest = blocks.pop() ?? '';
  for (const block of blocks) {
    let type = '';
    const data: string[] = [];
    for (const line of block.split('\n')) {
      if (line.startsWith('event:')) type = line.slice(6).trim();
      else if (line.startsWith('data:')) data.push(line.slice(5).trimStart());
    }
    if (!type || data.length === 0) continue;
    try {
      events.push({ type, data: JSON.parse(data.join('\n')) as unknown } as ChatEvent);
    } catch {
      // A malformed event is skipped rather than ending the reply.
    }
  }
  return { events, rest };
}

export interface ChatTurn {
  conversationId: string | null;
  message: string;
  confirm?: boolean;
}

export async function sendTurn(
  turn: ChatTurn,
  onEvent: (event: ChatEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  let response: Response;
  try {
    response = await fetch('/api/chat', {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'content-type': 'application/json', accept: 'text/event-stream' },
      body: JSON.stringify({
        conversation_id: turn.conversationId,
        message: turn.message,
        confirm: turn.confirm ?? false,
      }),
      signal,
    });
  } catch (error) {
    if (signal?.aborted) throw error;
    throw new ApiError(0, {
      code: 'OFFLINE',
      message: 'Could not reach Twiggy. Check your connection and try again.',
    });
  }
  if (!response.ok || !response.body) throw await problemFrom(response);

  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = '';
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += value;
    const parsed = parseEvents(buffer);
    buffer = parsed.rest;
    parsed.events.forEach(onEvent);
  }
  parseEvents(buffer + '\n\n').events.forEach(onEvent);
}
