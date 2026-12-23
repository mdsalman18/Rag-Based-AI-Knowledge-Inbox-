import { useState } from "react";
import SourceCard from "./SourceCard.jsx";

function renderAnswerWithCitations(answer, validMarkers, onSelectMarker) {
  const parts = answer.split(/(\[\d+\])/g);
  return parts.map((part, index) => {
    const match = part.match(/^\[(\d+)\]$/);
    if (match) {
      const num = Number(match[1]);
      if (validMarkers.has(num)) {
        return (
          <button
            key={index}
            type="button"
            className="citation-btn"
            onClick={() => onSelectMarker(num)}
            title={`Highlight source [${num}]`}
          >
            [{num}]
          </button>
        );
      }
    }
    return <span key={index}>{part}</span>;
  });
}

export default function AnswerView({ result, loading, error }) {
  const [selectedMarker, setSelectedMarker] = useState(null);

  function handleSelectMarker(num) {
    setSelectedMarker(num);
    const el = document.getElementById(`source-${num}`);
    if (el) {
      el.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
  }

  return (
    <section className="card">
      <h2>Answer</h2>

      {loading && <p className="muted">Searching saved knowledge and generating answer...</p>}
      {error && <p className="status-msg err">{error}</p>}
      {!loading && !error && !result && (
        <p className="muted">Ask a question to see a grounded answer with cited sources.</p>
      )}

      {!loading && result && (
        <div className="stack">
          <div className={result.answered ? "answer-box" : "answer-box unanswered"}>
            {renderAnswerWithCitations(
              result.answer,
              new Set(result.sources.map((s) => s.marker)),
              handleSelectMarker
            )}
          </div>

          <div className="timings">
            Timings: embed {result.timings_ms.embed} ms · retrieve {result.timings_ms.retrieve} ms · generate {result.timings_ms.generate} ms
          </div>

          {result.sources.length > 0 && (
            <div className="sources-section">
              <h3>Cited Sources ({result.sources.length})</h3>
              <div className="stack">
                {result.sources.map((source) => (
                  <SourceCard
                    key={source.marker}
                    source={source}
                    highlighted={selectedMarker === source.marker}
                  />
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </section>
  );
}

