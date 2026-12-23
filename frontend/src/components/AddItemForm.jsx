import { useEffect, useState } from "react";

export default function AddItemForm({ onAdd, items = [] }) {
  const [type, setType] = useState("note");
  const [content, setContent] = useState("");
  const [url, setUrl] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [feedback, setFeedback] = useState("");
  const [lastSubmittedId, setLastSubmittedId] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!lastSubmittedId) return;
    const match = items.find((item) => item.id === lastSubmittedId);
    if (match && (match.status === "ready" || match.status === "failed")) {
      setFeedback("");
      setLastSubmittedId(null);
    }
  }, [items, lastSubmittedId]);

  async function handleSubmit(e) {
    e.preventDefault();
    setError("");
    setFeedback("");

    const payload =
      type === "note"
        ? { type: "note", content: content.trim() }
        : { type: "url", url: url.trim() };

    if (type === "note" && !payload.content) {
      setError("Please enter a note before saving.");
      return;
    }
    if (type === "url" && !payload.url) {
      setError("Please enter a URL before saving.");
      return;
    }

    setSubmitting(true);
    try {
      const res = await onAdd(payload);
      if (res.duplicate) {
        setFeedback(`Already saved (status: ${res.status}).`);
        setLastSubmittedId(null);
      } else {
        setFeedback("Queued for indexing...");
        setLastSubmittedId(res.id);
        if (type === "note") setContent("");
        else setUrl("");
      }
    } catch (err) {
      setError(err.message || "Failed to save item.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <section className="card">
      <h2>Save to Inbox</h2>
      <div className="tabs" role="tablist">
        <button
          type="button"
          className={type === "note" ? "tab active" : "tab"}
          onClick={() => { setType("note"); setError(""); setFeedback(""); }}
        >
          Text Note
        </button>
        <button
          type="button"
          className={type === "url" ? "tab active" : "tab"}
          onClick={() => { setType("url"); setError(""); setFeedback(""); }}
        >
          Web URL
        </button>
      </div>

      <form onSubmit={handleSubmit} className="stack">
        {type === "note" ? (
          <textarea
            rows={5}
            maxLength={20000}
            placeholder="Paste or write a note (up to 20,000 characters)..."
            value={content}
            onChange={(e) => setContent(e.target.value)}
            disabled={submitting}
          />
        ) : (
          <input
            type="url"
            placeholder="https://example.com/article"
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            disabled={submitting}
          />
        )}

        <div className="form-footer">
          <button type="submit" className="primary" disabled={submitting}>
            {submitting ? "Saving..." : "Save"}
          </button>
          {feedback && <span className="status-msg ok">{feedback}</span>}
          {error && <span className="status-msg err">{error}</span>}
        </div>
      </form>
    </section>
  );
}

