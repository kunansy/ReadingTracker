import React, { useRef, useState } from "react";
import { useAltchHotkeys } from "../hooks/useAltchHotkeys";
import { useSpellChecker } from "../hooks/useSpellChecker";
import { useSpellCheckEnabled } from "../lib/spellCheckPreference";
import { SpellErrorsList } from "./SpellErrorsList";

import "../styles/spell_textarea.css";

type SpellTextareaProps = {
  value: string;
  onChange: (value: string) => void;
  className?: string;
  placeholder?: string;
  style?: React.CSSProperties;
  disabled?: boolean;
  readOnly?: boolean;
  name?: string;
  id?: string;
  "aria-label"?: string;
  required?: boolean;
  maxLength?: number;
};

export function SpellTextarea({
  value,
  onChange,
  className,
  placeholder,
  style,
  disabled,
  readOnly,
  name,
  id,
  "aria-label": ariaLabel,
  required,
  maxLength,
}: SpellTextareaProps) {
  const contentRef = useRef<HTMLTextAreaElement>(null);

  const [hotkeyError, setHotkeyError] = useState<string | null>(null);
  const [isSpellCheckEnabled, setIsSpellCheckEnabled] = useSpellCheckEnabled();

  useAltchHotkeys(contentRef, value, onChange, {
    disabled: disabled ?? false,
    readOnly: readOnly ?? false,
    isMarkdown: true,
    onError: setHotkeyError,
  });

  const { spellErrors, replaceWord } = useSpellChecker(value, onChange, isSpellCheckEnabled);

  return (
    <div className="spell-textarea">
      <textarea
        aria-label={ariaLabel}
        ref={contentRef}
        className={className}
        placeholder={placeholder}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        style={style}
        disabled={disabled}
        readOnly={readOnly}
        name={name}
        id={id}
        required={required}
        maxLength={maxLength}
      />

      <label className="spell-textarea__toggle">
        <input
          type="checkbox"
          checked={isSpellCheckEnabled}
          onChange={(e) => setIsSpellCheckEnabled(e.target.checked)}
        />
        Check spelling (sends the text to Yandex Speller)
      </label>
      {hotkeyError ? (
        <p className="error" role="alert">
          {hotkeyError}
        </p>
      ) : null}

      <SpellErrorsList spellErrors={spellErrors} onReplace={replaceWord} />
    </div>
  );
}
