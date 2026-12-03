import TicketPriority from "@/components/TicketPriority.vue";
import { router } from "@/router";
import { __ } from "@/translation";
import { isCustomerPortal } from "@/utils";
import LucideBookOpen from "~icons/lucide/book-open";
import { GROUP, stripTags, type Command, type SearchItem } from "./paletteTypes";

/** Server full-text hits; `rank` keeps the server's relevance order. */
export function searchCommands(items: SearchItem[]): Command[] {
  return items.map((item, index): Command => {
    const isArticle = item.doctype === "HD Article";
    return {
      id: `search-${item.doctype}-${item.name}`,
      title: stripTags(item.title || item.content || item.name),
      // The index's own highlighting — it knows which words matched.
      marked: item.title || item.content || item.name,
      subtitle: searchSubtitle(item),
      icon: isArticle ? LucideBookOpen : TicketPriority,
      ...(isArticle
        ? {}
        : { iconProps: { priority: item.priority, iconOnly: true } }),
      group: GROUP.results,
      rank: 950 - index,
      perform: () => router.push(routeForSearchItem(item)),
    };
  });
}

/** "Open · #0484" — enough to tell apart tickets sharing a subject. */
function searchSubtitle(item: SearchItem): string {
  if (item.doctype === "HD Article") {
    return __("Article");
  }
  const ticketId = ticketIdOf(item);
  return [item.status && __(item.status), ticketId && `#${ticketId}`]
    .filter(Boolean)
    .join(" · ");
}

function ticketIdOf(item: SearchItem): string {
  if (item.doctype === "HD Ticket") return item.name;
  return item.reference_ticket || item.reference_name || "";
}

function routeForSearchItem(item: SearchItem) {
  if (item.doctype === "HD Article") {
    return {
      name: isCustomerPortal.value ? "ArticlePublic" : "Article",
      params: { articleId: item.name },
    };
  }
  const ticketId = ticketIdOf(item);
  if (item.doctype === "HD Ticket") {
    return { name: "TicketAgent", params: { ticketId } };
  }
  const prefix =
    item.doctype === "Comment" ? "comment" : "communication";
  return {
    name: "TicketAgent",
    params: { ticketId },
    hash: "#activity",
    query: { highlight: `${prefix}-${item.name}` },
  };
}
