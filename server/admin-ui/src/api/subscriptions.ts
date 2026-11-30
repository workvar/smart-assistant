// One shared graphql-ws connection for every live subscription.
import { createClient, type Client } from "graphql-ws";

let client: Client | null = null;

function wsUrl(): string {
  const proto = window.location.protocol === "https:" ? "wss" : "ws";
  return `${proto}://${window.location.host}/graphql`;
}

export function subscriptionClient(): Client {
  if (!client) {
    client = createClient({ url: wsUrl(), retryAttempts: Infinity, shouldRetry: () => true });
  }
  return client;
}

export function subscribe<T>(
  query: string,
  variables: Record<string, unknown>,
  onData: (data: T) => void,
  onError?: (err: unknown) => void,
): () => void {
  return subscriptionClient().subscribe<T>(
    { query, variables },
    {
      next: (msg) => msg.data && onData(msg.data as T),
      error: (err) => onError?.(err),
      complete: () => undefined,
    },
  );
}
