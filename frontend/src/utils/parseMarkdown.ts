import DOMPurify from "dompurify";
import { marked } from "marked";

const SANITIZE_OPTIONS = {
  USE_PROFILES: { html: true },
  FORBID_TAGS: [
    "style",
    "form",
    "input",
    "button",
    "textarea",
    "select",
    "video",
    "audio",
    "source",
    "picture",
    "object",
  ],
  // style can cover the page or fetch a url(); id and name can shadow elements the app looks up.
  FORBID_ATTR: ["style", "id", "name", "srcset", "background"],
};

/** Renders a note to HTML that is safe to inject: notes may carry raw HTML. */
export const parseMarkdown = (src: string): string => {
  const preprocessed = src.replace(/<br\s*\/?>/gi, "\n");
  return DOMPurify.sanitize(marked.parse(preprocessed, { async: false }), SANITIZE_OPTIONS);
};
