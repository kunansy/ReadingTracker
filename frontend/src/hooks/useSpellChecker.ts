import { useEffect, useRef, useState, useCallback } from "react";
import { SpellError } from "../types";

const DEBOUNCE_MS = 750;
const REGEXP_SPECIAL = /[.*+?^${}()|[\]\\]/g;

/** Matches `word` only where it is not a part of a longer word, in any alphabet. */
function wholeWord(word: string): RegExp {
    const escaped = word.replace(REGEXP_SPECIAL, "\\$&");
    return new RegExp(`(?<![\\p{L}\\p{N}])${escaped}(?![\\p{L}\\p{N}])`, "gu");
}

function isStringArray(value: unknown): value is string[] {
    return Array.isArray(value) && value.every((item) => typeof item === "string");
}

/** The speller answers with a list of `{ word, s: suggestions }`; anything else reads as no errors. */
function parseErrata(body: unknown): SpellError[] {
    if (!Array.isArray(body)) {
        return [];
    }
    return body.flatMap((item: unknown) => {
        if (item === null || typeof item !== "object" || !("word" in item)) {
            return [];
        }
        if (typeof item.word !== "string") {
            return [];
        }
        const suggestions = "s" in item && isStringArray(item.s) ? item.s : [];
        return [{ word: item.word, suggestions }];
    });
}

export function useSpellChecker(
    content: string,
    setContent: (content: string) => void,
    isEnabled: boolean,
) {
    const [spellErrors, setSpellErrors] = useState<SpellError[]>([]);
    const spellAbortRef = useRef<AbortController | null>(null);
    const debounceRef = useRef<number | null>(null);

    const replaceWord = useCallback((error: SpellError, suggestion: string) => {
        const newContent = content.replace(wholeWord(error.word), () => suggestion);
        setContent(newContent);

        setSpellErrors(prevErrors => prevErrors.filter(e => e.word !== error.word));
    }, [content, setContent]);

    useEffect(() => {
        if (debounceRef.current !== null) {
            window.clearTimeout(debounceRef.current);
            debounceRef.current = null;
        }
        spellAbortRef.current?.abort();
        spellAbortRef.current = null;

        const text = content.trim();
        if (!isEnabled || !text) {
            setSpellErrors([]);
            return;
        }

        const check = async () => {
            const controller = new AbortController();
            spellAbortRef.current = controller;

            try {
                const resp = await fetch(
                    `https://speller.yandex.net/services/spellservice.json/checkText?text=${encodeURIComponent(content)}`,
                    { method: "GET", signal: controller.signal }
                );

                if (!resp.ok) throw new Error(`Spell checker failed: ${resp.status}`);

                const errata = parseErrata(await resp.json());

                if (!controller.signal.aborted) {
                    setSpellErrors(errata);
                }
            } catch (e: unknown) {
                if (!(e instanceof DOMException && e.name === "AbortError")) setSpellErrors([]);
            } finally {
                if (spellAbortRef.current === controller) spellAbortRef.current = null;
            }
        };
        debounceRef.current = window.setTimeout(() => {
            void check();
        }, DEBOUNCE_MS);

        return () => {
            if (debounceRef.current !== null) {
                window.clearTimeout(debounceRef.current);
                debounceRef.current = null;
            }
            spellAbortRef.current?.abort();
        };
    }, [content, isEnabled]);

    return { spellErrors, replaceWord };
}
