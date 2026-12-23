export default function SourceCard({ source, highlighted }) {
  return (
    <article
      id={`source-${source.marker}`}
      className={highlighted ? "source-card highlighted" : "source-card"}
    >
      <div className="source-header">
        <span className="source-marker">[{source.marker}]</span>
        {source.url ? (
          <a href={source.url} target="_blank" rel="noreferrer" className="source-title">
            {source.title}
          </a>
        ) : (
          <span className="source-title">{source.title}</span>
        )}
      </div>

      <p className="source-snippet">{source.snippet}</p>

      <div className="source-meta">
        <span>Similarity: {(source.similarity * 100).toFixed(1)}%</span>
        <span>Matched by: {source.matched_by.join(" + ")}</span>
      </div>
    </article>
  );
}

