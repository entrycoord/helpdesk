import { parse as parseSfc } from "@vue/compiler-sfc";
import { parse as parseTemplate } from "@vue/compiler-dom";
import { readdirSync, readFileSync, statSync, existsSync } from "node:fs";
import { join } from "node:path";

// Finds every <Button> that shows a caption (label prop or slot text) but no icon.
// Used by tests/unit/buttonIconGuard.test.mjs (rule 14: every button has an icon).
// Same scanner as the CRM one (apps/crm/frontend/tests/helpers/buttonIconScan.js), kept in sync by hand.

const NODE_ELEMENT = 1;
const NODE_TEXT = 2;
const NODE_INTERPOLATION = 5;
const NODE_DIRECTIVE = 7;

export function vueFiles(dir) {
  if (!existsSync(dir)) return [];
  return readdirSync(dir).flatMap((name) => {
    if (name === "node_modules") return [];
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return vueFiles(path);
    return name.endsWith(".vue") ? [path] : [];
  });
}

const ICON_PROPS = new Set(["icon", "iconleft", "iconright"]);
const ICON_SLOTS = new Set(["prefix", "suffix", "icon"]);
const ICON_TAG = /icon|^svg$/i;

function propName(prop) {
  // static attribute: prop.name = 'icon'; directive v-bind: prop.arg.content = 'icon'
  const raw =
    prop.type === NODE_DIRECTIVE
      ? prop.name === "bind" && prop.arg?.content
      : prop.name;
  return typeof raw === "string" ? raw.replaceAll("-", "").toLowerCase() : "";
}

function slotNames(child) {
  if (child.type !== NODE_ELEMENT || child.tag !== "template") return [];
  return child.props
    .filter((p) => p.type === NODE_DIRECTIVE && p.name === "slot")
    .map((p) => p.arg?.content);
}

function hasIcon(node) {
  const byProp = node.props.some((p) => ICON_PROPS.has(propName(p)));
  if (byProp) return true;
  return node.children.some((child) => {
    if (slotNames(child).some((name) => ICON_SLOTS.has(name))) return true;
    // default slot with an icon component or svg next to the text
    return child.type === NODE_ELEMENT && ICON_TAG.test(child.tag);
  });
}

function hasCaption(node) {
  const label = node.props.find((p) => propName(p) === "label");
  if (label) {
    // a static empty label is no caption; a bound label counts (it can be text)
    if (label.type !== NODE_DIRECTIVE) return Boolean(label.value?.content);
    return label.exp?.content !== "''" && label.exp?.content !== '""';
  }
  return node.children.some((child) => {
    if (child.type === NODE_INTERPOLATION) return true;
    if (child.type === NODE_TEXT) return child.content.trim() !== "";
    return false;
  });
}

function walk(node, visit) {
  if (node.type === NODE_ELEMENT) visit(node);
  for (const child of node.children || []) walk(child, visit);
}

/** [{ line, label, offset, source }] for the icon-less captioned Buttons of one .vue source */
export function iconlessButtons(source) {
  const { descriptor } = parseSfc(source);
  const template = descriptor.template;
  if (!template) return [];
  const ast = parseTemplate(template.content);
  const found = [];
  walk(ast, (node) => {
    if (node.tag !== "Button") return;
    if (hasIcon(node) || !hasCaption(node)) return;
    found.push({
      line: template.loc.start.line + node.loc.start.line - 1,
      label: node.loc.source.split("\n")[0].trim().slice(0, 90),
      // absolute offset of "<Button" in the file, and the element source (for codemods)
      offset: template.loc.start.offset + node.loc.start.offset,
      source: node.loc.source,
    });
  });
  return found;
}

/** All offenders of a source root: ['relative/path.vue:12 <Button ...>'] */
export function scanRoot(root) {
  return vueFiles(root).flatMap((file) =>
    iconlessButtons(readFileSync(file, "utf8")).map(
      ({ line, label }) => `${file.slice(root.length + 1)}:${line} ${label}`
    )
  );
}
