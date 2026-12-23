import { useCallback, useState } from "react";
import { queryKnowledgeBase } from "../api/client.js";

export function useQuery() {
  const [result, setResult] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const ask = useCallback(async (question) => {
    setLoading(true);
    setError("");
    try {
      const data = await queryKnowledgeBase(question);
      setResult(data);
    } catch (err) {
      setError(err.message || "Failed to answer question.");
      setResult(null);
    } finally {
      setLoading(false);
    }
  }, []);

  return { result, loading, error, ask };
}

