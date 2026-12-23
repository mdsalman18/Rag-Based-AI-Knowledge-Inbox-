import { useState } from "react";

export default function AskForm({ onAsk, loading, hasReadyItems }) {
  const [question, setQuestion] = useState("");
  const [localError, setLocalError] = useState("");

  function handleSubmit(e) {
    e.preventDefault();
    const cleaned = question.trim();
    if (cleaned.length < 3) {
      setLocalError("Please enter at least 3 characters.");
      return;
    }
    setLocalError("");
    onAsk(cleaned);
  }

  return (
    <section className="card">
      <h2>Ask a Question</h2>
      <form onSubmit={handleSubmit} className="stack">
        <div className="ask-row">
          <input
            type="text"
            maxLength={500}
            placeholder={
              hasReadyItems
                ? "Ask anything about your saved notes and links..."
                : "Save at least one ready item first..."
            }
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            disabled={loading || !hasReadyItems}
          />
          <button type="submit" className="primary" disabled={loading || !hasReadyItems}>
            {loading ? "Thinking..." : "Ask"}
          </button>
        </div>
        {localError && <span className="status-msg err">{localError}</span>}
      </form>
    </section>
  );
}

