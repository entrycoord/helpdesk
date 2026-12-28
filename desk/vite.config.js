import frameworkUI from "@framework/ui/vite";
import vue from "@vitejs/plugin-vue";
import vueJsx from "@vitejs/plugin-vue-jsx";
import path from "path";
import { defineConfig } from "vite";
import { VitePWA } from "vite-plugin-pwa";
import frameworkI18nPatch from "./vite-plugins/frameworkI18nPatch.js";
import {
  getLocalFrappeUIDevConfig,
  importFrappeUIPlugin,
} from "./vite-helpers";
import { whatsappUISource } from "./whatsapp-ui";

// Renders the `helpdesk_head_stylesheets` hook hrefs (see www/helpdesk/index.py).
// Runs after Vite injected the app CSS link, so the links come last in <head>
// and win ties over the app styles. Build only: the dev server has no Jinja.
function headStylesheets() {
  return {
    name: "helpdesk-head-stylesheets",
    transformIndexHtml: {
      order: "post",
      handler(html, context) {
        if (context.server) return html;
        const end = html.lastIndexOf("</head>");
        if (end === -1) {
          throw new Error("helpdesk-head-stylesheets: no </head> in index.html");
        }
        return (
          html.slice(0, end) +
          `{% for href in head_stylesheets or [] %}<link rel="stylesheet" href="{{ href | e }}">{% endfor %}` +
          html.slice(end)
        );
      },
    },
  };
}

// Renders the `helpdesk_head_scripts` hook srcs (see www/helpdesk/index.py) as
// deferred <script src> tags after the head stylesheets. Build only, like above.
function headScripts() {
  return {
    name: "helpdesk-head-scripts",
    transformIndexHtml: {
      order: "post",
      handler(html, context) {
        if (context.server) return html;
        const end = html.lastIndexOf("</head>");
        if (end === -1) {
          throw new Error("helpdesk-head-scripts: no </head> in index.html");
        }
        return (
          html.slice(0, end) +
          `{% for src in head_scripts or [] %}<script src="{{ src | e }}" defer></script>{% endfor %}` +
          html.slice(end)
        );
      },
    },
  };
}

export default defineConfig(async ({ mode }) => {
  const { useLocalFrappeUI, localFrappeUIAliases } = getLocalFrappeUIDevConfig({
    mode,
    rootDir: __dirname,
  });

  const frappeui = await importFrappeUIPlugin({ useLocalFrappeUI });
  const config = {
    plugins: [
      frappeui({
        frappeProxy: true,
        lucideIcons: true,
        jinjaBootData: true,
        buildConfig: {
          outDir: `../helpdesk/public/desk`,
          emptyOutDir: true,
          indexHtmlPath: "../helpdesk/www/helpdesk/index.html",
        },
        frappeTypes: {
          input: {
            helpdesk: [
              "hd_ticket_status",
              "hd_ticket",
              "hd_service_holiday_list",
              "hd_service_level_agreement",
              "hd_agent",
              "hd_team",
              "hd_customer",
            ],
            frappe: ["assignment_rule", "contact"],
          },
        },
      }),
      frameworkUI(),
      frameworkI18nPatch(),
      headStylesheets(),
      headScripts(),

      vue(),
      vueJsx(),
      VitePWA({
        registerType: "autoUpdate",
        devOptions: {
          enabled: true,
        },
        workbox: {
          cleanupOutdatedCaches: true,
          maximumFileSizeToCacheInBytes: 5 * 1024 * 1024,
        },
        manifest: {
          display: "standalone",
          name: "Ügyfélszolgálat",
          short_name: "Ügyfélszolgálat",
          start_url: "/helpdesk",
          description: "Ügyfélszolgálati jegykezelő",
          lang: "hu",
          icons: [
            {
              src: "/assets/helpdesk/desk/manifest/manifest-icon-192.maskable.png",
              sizes: "192x192",
              type: "image/png",
              purpose: "any",
            },
            {
              src: "/assets/helpdesk/desk/manifest/manifest-icon-192.maskable.png",
              sizes: "192x192",
              type: "image/png",
              purpose: "maskable",
            },
            {
              src: "/assets/helpdesk/desk/manifest/manifest-icon-512.maskable.png",
              sizes: "512x512",
              type: "image/png",
              purpose: "any",
            },
            {
              src: "/assets/helpdesk/desk/manifest/manifest-icon-512.maskable.png",
              sizes: "512x512",
              type: "image/png",
              purpose: "maskable",
            },
          ],
        },
      }),
    ],
    server: {
      allowedHosts: true,
      fs: {
        // ".." = apps/helpdesk; "../.." = apps/, so the linked @framework/ui
        // (apps/frappe/ui) can be served from source in dev.
        allow: ["..", "../.."],
      },
    },
    resolve: {
      alias: {
        "@": path.resolve(__dirname, "src"),
        "tailwind.config.js": path.resolve(__dirname, "tailwind.config.js"),
        "@whatsapp/ui": whatsappUISource(),
        // @whatsapp/ui imports @framework/ui source paths its exports map leaves out
        "@framework/ui/components": path.resolve(
          __dirname,
          "node_modules/@framework/ui/src/components"
        ),
        // @framework/ui still imports the `frappe-ui/editor-style.css` subpath,
        // dropped in frappe-ui 1.0.0-beta.63 (the editor entrypoint pulls its
        // own stylesheet now). Point it at the real file until frappe drops it.
        "frappe-ui/editor-style.css": path.resolve(
          __dirname,
          "node_modules/frappe-ui/src/molecules/editor/style.css"
        ),
        // ...localFrappeUIAliases,
      },
      // frappe-ui is served from source (excluded from optimizeDeps) and the
      // submodule ships its own node_modules with older tiptap/ProseMirror.
      // Force a single copy of each so the editor doesn't load two
      // prosemirror-state instances (RangeError: different instances of a keyed plugin).
      dedupe: [
        // @framework/ui imports from vue/frappe-ui; force a single instance of
        // each so its Combobox shares helpdesk's frappe-ui, not a second copy.
        // vue-router and dompurify are peers of @framework/ui, so they have
        // to come from helpdesk's copies
        "vue",
        "vue-router",
        "frappe-ui",
        // studio's NewTicketForm imports it from outside desk/
        "@framework/ui",
        "dompurify",
        "reka-ui",
        "@tiptap/core",
        "@tiptap/pm",
        // shared/ imports these from outside desk/
        "@tiptap/extension-table",
        "@tiptap/extension-text-align",
        "@tiptap/extension-text-style",
        "@tiptap/starter-kit",
        "prosemirror-state",
        "prosemirror-model",
        "prosemirror-transform",
        "prosemirror-view",
        "prosemirror-keymap",
        "prosemirror-commands",
        "prosemirror-history",
        "prosemirror-gapcursor",
        "prosemirror-tables",
        // shared/ imports it from outside desk/
        "vuedraggable",
        // @whatsapp/ui imports these from a whatsapp checkout, which has no node_modules
        "@vueuse/core",
        "@codemirror/autocomplete",
        "@codemirror/state",
        "@codemirror/view",
      ],
    },
    optimizeDeps: {
      include: [
        "tailwind.config.js",
        "prosemirror-state",
        "prosemirror-view",
        "prosemirror-gapcursor",
        "prosemirror-tables",
        "lowlight",
        "interactjs",
      ],
      exclude: [
        "frappe-ui",
        "@framework/ui",
        "@helpdesk/shared",
        "@whatsapp/ui",
      ],
    },
  };
  return config;
});
