import { useCallback, useEffect, useState } from "react";
import { deleteItem, fetchItems, ingestItem, updateItem } from "../api/client.js";

const POLL_INTERVAL_MS = 1500;

export function useItems() {
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const refresh = useCallback(async (silent = false) => {
    if (!silent) {
      setLoading(true);
    }
    try {
      const data = await fetchItems();
      setItems(data.items || []);
      setError("");
    } catch (err) {
      setError(err.message || "Failed to load saved items.");
    } finally {
      if (!silent) {
        setLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    refresh(false);
  }, [refresh]);

  const hasPending = items.some(
    (item) => item.status === "pending" || item.status === "processing"
  );

  useEffect(() => {
    if (!hasPending) {
      return undefined;
    }
    const timer = setInterval(() => {
      refresh(true);
    }, POLL_INTERVAL_MS);
    return () => clearInterval(timer);
  }, [hasPending, refresh]);

  const addItem = useCallback(
    async (payload) => {
      const result = await ingestItem(payload);
      await refresh(true);
      return result;
    },
    [refresh]
  );

  const editItem = useCallback(
    async (id, payload) => {
      const updated = await updateItem(id, payload);
      await refresh(true);
      return updated;
    },
    [refresh]
  );

  const removeItem = useCallback(
    async (id) => {
      await deleteItem(id);
      setItems((prev) => prev.filter((item) => item.id !== id));
    },
    []
  );

  return { items, loading, error, refresh, addItem, editItem, removeItem };
}

