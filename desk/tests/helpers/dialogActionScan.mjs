import { parse as parseSfc } from "@vue/compiler-sfc";
import ts from "typescript";
import { readdirSync, readFileSync, statSync, existsSync } from "node:fs";
import { join } from "node:path";

// Finds dialog action objects (`actions: [{ label: ..., ... }]`, the buttons of $dialog / <Dialog>)
// that show a label but carry no icon. Used by tests/unit/buttonIconGuard.test.mjs (rule 14).
// Spread elements and non-literal arrays are not looked into; the runtime fallback of
// createDialog (src/buttonIcons.ts) covers those.

const ICON_KEYS = new Set(["icon", "iconleft", "iconright"]);

export function scriptFiles(dir) {
  if (!existsSync(dir)) return [];
  return readdirSync(dir).flatMap((name) => {
    if (name === "node_modules") return [];
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return scriptFiles(path);
    return /\.(vue|ts|tsx|js|jsx|mjs)$/.test(name) &&
      !/\.test\.[mc]?[jt]s$/.test(name)
      ? [path]
      : [];
  });
}

function propertyKey(prop) {
  const name = prop.name;
  if (!name) return "";
  if (ts.isIdentifier(name) || ts.isStringLiteral(name)) {
    return name.text.toLowerCase();
  }
  return "";
}

/** [{ line, label }] for the icon-less labelled dialog actions of one source text. */
export function iconlessDialogActions(source, fileName) {
  let text = source;
  let firstLine = 1;
  let kind = ts.ScriptKind.TS;
  if (fileName.endsWith(".vue")) {
    const { descriptor } = parseSfc(source);
    const block = descriptor.scriptSetup || descriptor.script;
    if (!block) return [];
    text = block.content;
    firstLine = block.loc.start.line;
  } else if (/\.(jsx|tsx)$/.test(fileName)) {
    kind = ts.ScriptKind.TSX;
  } else if (/\.m?js$/.test(fileName)) {
    kind = ts.ScriptKind.JS;
  }
  const sf = ts.createSourceFile(
    fileName,
    text,
    ts.ScriptTarget.ES2022,
    true,
    kind
  );
  const found = [];
  const visit = (node) => {
    if (
      ts.isPropertyAssignment(node) &&
      propertyKey(node) === "actions" &&
      ts.isArrayLiteralExpression(node.initializer)
    ) {
      for (const element of node.initializer.elements) {
        if (!ts.isObjectLiteralExpression(element)) continue;
        const keys = element.properties.map(propertyKey);
        if (!keys.includes("label")) continue;
        if (keys.some((key) => ICON_KEYS.has(key))) continue;
        // an element with a spread may bring the icon along: not decidable here
        if (element.properties.some((p) => ts.isSpreadAssignment(p))) continue;
        const { line } = sf.getLineAndCharacterOfPosition(element.getStart());
        found.push({
          line: firstLine + line,
          label: element.getText().split("\n")[0].slice(0, 90),
        });
      }
    }
    ts.forEachChild(node, visit);
  };
  visit(sf);
  return found;
}

/** ['relative/path:12 { label: ... }'] for a source root */
export function scanDialogActions(root) {
  return scriptFiles(root).flatMap((file) =>
    iconlessDialogActions(readFileSync(file, "utf8"), file).map(
      ({ line, label }) => `${file.slice(root.length + 1)}:${line} ${label}`
    )
  );
}
