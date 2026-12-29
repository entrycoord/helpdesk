import DOMPurify from "dompurify";

/**
 * A mail or reply body is whatever a stranger sent. Clean it before any code of this document parses
 * it with `innerHTML` (the framework's colour strip does): a sandboxed iframe is too late by then.
 */
export function sanitizeEmailHtml(html: string | null | undefined): string {
  // FORCE_BODY keeps a leading <style> of the mail
  return DOMPurify.sanitize(html ?? "", { ADD_ATTR: ["target"], FORCE_BODY: true });
}

/** Search hits: only the highlighter's <mark> survives. */
export function sanitizeHighlight(html: string | null | undefined): string {
  return DOMPurify.sanitize(html ?? "", { ALLOWED_TAGS: ["mark"], ALLOWED_ATTR: [] });
}

/** Article bodies keep their embeds (iframe) and heading ids, not handlers or script URLs. */
export function sanitizeArticleHtml(html: string | null | undefined): string {
  return DOMPurify.sanitize(html ?? "", {
    ADD_TAGS: ["iframe"],
    ADD_ATTR: ["allow", "allowfullscreen", "frameborder", "scrolling", "target"],
    FORCE_BODY: true,
    // headings like "title" or "location" would otherwise lose their anchor
    SANITIZE_DOM: false,
  });
}
