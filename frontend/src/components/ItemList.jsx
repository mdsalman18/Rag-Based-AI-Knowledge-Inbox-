import { useState } from "react";
import { fetchItem } from "../api/client.js";

export default function ItemList({ items, loading, error, onRefresh, onUpdate, onDelete }) {
  const [editingId, setEditingId] = useState(null);
  const [editTitle, setEditTitle] = useState("");
  const [editContent, setEditContent] = useState("");
  const [editType, setEditType] = useState("note");
  const [confirmDeleteId, setConfirmDeleteId] = useState(null);
  const [busyId, setBusyId] = useState(null);
  const [actionError, setActionError] = useState("");

  async function startEdit(item) {
    setActionError("");
    setConfirmDeleteId(null);
    setEditType(item.type);
    setEditTitle(item.title || "");
    if (item.type === "note") {
      setBusyId(item.id);
      try {
        const detail = await fetchItem(item.id);
        setEditContent(detail.content || "");
        setEditingId(item.id);
      } catch (err) {
        setActionError(err.message || "Failed to load note content.");
      } finally {
        setBusyId(null);
      }
    } else {
      setEditContent("");
      setEditingId(item.id);
    }
  }

  async function saveEdit(e, item) {
    e.preventDefault();
    const title = editTitle.trim();
    if (!title) {
      setActionError("Title cannot be blank.");
      return;
    }
    const payload = { title };
    if (item.type === "note") {
      const content = editContent.trim();
      if (!content) {
        setActionError("Note content cannot be blank.");
        return;
      }
      payload.content = content;
    }
    setBusyId(item.id);
    setActionError("");
    try {
      await onUpdate(item.id, payload);
      setEditingId(null);
    } catch (err) {
      setActionError(err.message || "Failed to update item.");
    } finally {
      setBusyId(null);
    }
  }

  async function confirmDelete(id) {
    setBusyId(id);
    setActionError("");
    try {
      await onDelete(id);
      setConfirmDeleteId(null);
    } catch (err) {
      setActionError(err.message || "Failed to delete item.");
    } finally {
      setBusyId(null);
    }
  }

  return (
    <section className="card">
      <div className="section-header">
        <h2>Saved Items ({items.length})</h2>
        <button type="button" className="ghost" onClick={() => onRefresh(false)} disabled={loading}>
          Refresh
        </button>
      </div>

      {loading && <p className="muted">Loading saved items...</p>}
      {error && <p className="status-msg err">{error}</p>}
      {actionError && <p className="status-msg err">{actionError}</p>}
      {!loading && !error && items.length === 0 && (
        <p className="muted">No items saved yet. Add a note or URL above to get started.</p>
      )}

      <ul className="item-list">
        {items.map((item) => (
          <li key={item.id} className="item-row">
            <div className="item-top">
              <span className="badge type">{item.type}</span>
              <span className={`badge status-${item.status}`}>{item.status}</span>
              <span className="muted small">{new Date(item.created_at).toLocaleString()}</span>
            </div>

            {editingId === item.id ? (
              <form onSubmit={(e) => saveEdit(e, item)} className="stack">
                <input
                  type="text"
                  maxLength={160}
                  value={editTitle}
                  onChange={(e) => setEditTitle(e.target.value)}
                  disabled={busyId === item.id}
                />
                {editType === "note" && (
                  <textarea
                    rows={4}
                    maxLength={20000}
                    value={editContent}
                    onChange={(e) => setEditContent(e.target.value)}
                    disabled={busyId === item.id}
                  />
                )}
                <div className="item-actions">
                  <button type="submit" className="primary" disabled={busyId === item.id}>
                    {busyId === item.id ? "Saving..." : "Save"}
                  </button>
                  <button type="button" className="ghost" onClick={() => setEditingId(null)} disabled={busyId === item.id}>
                    Cancel
                  </button>
                </div>
              </form>
            ) : (
              <>
                <div className="item-title">
                  {item.url ? (
                    <a href={item.url} target="_blank" rel="noreferrer">
                      {item.title || item.url}
                    </a>
                  ) : (
                    item.title
                  )}
                </div>

                {item.preview && <p className="item-preview">{item.preview}</p>}
                {(item.status === "pending" || item.status === "processing") && item.progress && (
                  <span className="muted small">{item.progress}</span>
                )}
                {item.status === "ready" && (
                  <span className="muted small">{item.chunk_count} chunks indexed</span>
                )}
                {item.status === "failed" && item.error && (
                  <p className="status-msg err small">Error: {item.error}</p>
                )}

                <div className="item-actions">
                  <button type="button" className="ghost" onClick={() => startEdit(item)} disabled={busyId === item.id}>
                    Edit
                  </button>
                  {confirmDeleteId === item.id ? (
                    <>
                      <button type="button" className="danger" onClick={() => confirmDelete(item.id)} disabled={busyId === item.id}>
                        {busyId === item.id ? "Deleting..." : "Confirm Delete"}
                      </button>
                      <button type="button" className="ghost" onClick={() => setConfirmDeleteId(null)} disabled={busyId === item.id}>
                        Cancel
                      </button>
                    </>
                  ) : (
                    <button type="button" className="ghost" onClick={() => setConfirmDeleteId(item.id)} disabled={busyId === item.id}>
                      Delete
                    </button>
                  )}
                </div>
              </>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}
