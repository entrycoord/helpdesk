import { reactive } from "vue";
import { listDrafts, type DraftListItem } from "./emailDraftApi";

/** The drafts of one ticket, shared by the composer, its badge and the popup. */
export interface TicketDrafts {
  items: DraftListItem[];
  loading: boolean;
  /** The last load failed; `items` is the last good list. */
  failed: boolean;
  reload(): Promise<void>;
  remove(name: string): void;
}

const stores = new Map<string, TicketDrafts>();

export function useTicketDrafts(ticket: string): TicketDrafts {
  let store = stores.get(ticket);
  if (store) return store;
  let running: Promise<void> | null = null;
  let again = false;
  store = reactive<TicketDrafts>({
    items: [],
    loading: false,
    failed: false,
    // one request at a time; a reload asked for meanwhile runs once more afterwards
    reload() {
      if (running) {
        again = true;
        return running;
      }
      store!.loading = true;
      running = listDrafts(ticket)
        .then((items) => {
          store!.items = items;
          store!.failed = false;
        })
        .catch((error) => {
          store!.failed = true;
          console.warn("Email drafts could not be listed", error);
        })
        .finally(async () => {
          store!.loading = false;
          running = null;
          if (again) {
            again = false;
            await store!.reload();
          }
        });
      return running;
    },
    remove(name: string) {
      store!.items = store!.items.filter((item) => item.name !== name);
    },
  }) as TicketDrafts;
  stores.set(ticket, store);
  return store;
}
