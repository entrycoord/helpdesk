import { __ } from "./translation";

// the editor's own labels are fixed English: wrapped here so the portal's toolbars translate
const menuLabels = (): Record<string, string> => ({
  Paragraph: __("Paragraph"),
  Heading: __("Heading"),
  "Heading 2": __("Heading 2"),
  "Heading 3": __("Heading 3"),
  "Heading 4": __("Heading 4"),
  Bold: __("Bold"),
  Italic: __("Italic"),
  Strike: __("Strike"),
  Link: __("Link"),
  "Font Color": __("Font Color"),
  "Bullet List": __("Bullet List"),
  "Ordered List": __("Ordered List"),
  "Align Left": __("Align Left"),
  "Align Center": __("Align Center"),
  "Align Right": __("Align Right"),
  "Image / Gallery": __("Image / Gallery"),
  Video: __("Video"),
  Blockquote: __("Blockquote"),
  Code: __("Code"),
  "Horizontal Rule": __("Horizontal Rule"),
  Table: __("Table"),
  Undo: __("Undo"),
  Redo: __("Redo"),
});

/** The toolbar with its labels translated; call inside `computed` so a late dictionary applies. */
export function translatedMenu<T>(items: T[]): T[] {
  const labels = menuLabels();
  const translated = (item: any): any => ({
    ...item,
    ...(item.label && { label: labels[item.label] ?? item.label }),
    ...(item.items && { items: item.items.map(translated) }),
  });
  return items.map(translated);
}
