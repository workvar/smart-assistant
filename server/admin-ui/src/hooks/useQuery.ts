import { useCallback, useEffect, useState } from "react";
import { gql } from "../api/client";

export interface QueryState<T> {
  data: T | null;
  error: string | null;
  loading: boolean;
  reload: () => Promise<void>;
}

/** Run a query on mount (and whenever `reload` is called). */
export function useQuery<T>(query: string, variables: Record<string, unknown> = {}): QueryState<T> {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const key = JSON.stringify(variables);

  const reload = useCallback(async () => {
    try {
      setData(await gql<T>(query, JSON.parse(key)));
      setError(null);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }, [query, key]);

  useEffect(() => {
    void reload();
  }, [reload]);

  return { data, error, loading, reload };
}
