import type { SpellError } from "../types";

type SpellErrorsListProps = {
  spellErrors: SpellError[];
  onReplace: (error: SpellError, suggestion: string) => void;
};

export function SpellErrorsList({ spellErrors, onReplace }: SpellErrorsListProps) {
  if (spellErrors.length === 0) return null;

  return (
    <div className="error suggestion-list" id="input-content-errata">
      {spellErrors.map((err, errorIdx) =>
        err.suggestions.length > 0 ? (
          <div key={`${err.word}-${errorIdx}`} className="suggestion-list__row">
            <strong>{err.word}:</strong>{" "}
            {err.suggestions.map((suggestion) => (
              <button
                key={suggestion}
                type="button"
                className="suggestion-btn"
                onClick={(e) => {
                  e.preventDefault();
                  onReplace(err, suggestion);
                }}
              >
                {suggestion}
              </button>
            ))}
          </div>
        ) : (
          <div key={`${err.word}-${errorIdx}`} className="suggestion-list__row">
            {err.word} (исправлений нет)
          </div>
        ),
      )}
    </div>
  );
}
