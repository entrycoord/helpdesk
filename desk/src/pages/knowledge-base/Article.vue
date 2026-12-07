<template>
  <div>
    <LayoutHeader>
      <template #left-header>
        <div class="flex gap-2 items-center crumbs max-w-[50vw]">
          <Breadcrumbs :items="breadcrumbs" class="-ms-0.5 truncate" />
          <Badge
            v-if="!article.loading"
            variant="subtle"
            :theme="article.data?.status === 'Draft' ? 'amber' : 'green'"
            size="md"
            >{{ __(article.data?.status) }}</Badge
          >
          <Badge
            v-if="!article.loading && article.data?.visibility === 'Internal'"
            variant="subtle"
            theme="gray"
            size="md"
          >
            <template #prefix>
              <LucideLock class="size-3 text-ink-gray-6" />
            </template>
            {{ __("Internal") }}
          </Badge>
        </div>
      </template>
      <template #right-header v-if="!isCustomerPortal">
        <!-- Default Buttons -->
        <div class="flex gap-2" v-if="!editable && !article.loading">
          <Button
            :label="
              article.data?.status === 'Draft' ? __('Publish') : __('Unpublish')
            "
            :iconLeft="article.data?.status !== 'Published' && 'lucide-globe'"
            @click="toggleStatus()"
          />
        </div>
      </template>
    </LayoutHeader>

    <div
      class="py-4 mx-auto w-full max-w-3xl px-5 flex flex-col"
      v-if="!article.loading"
    >
      <!-- article Info -->
      <div
        class="flex flex-col gap-3 p-4 w-full"
        :class="editable && 'border rounded-6 overflow-hidden'"
      >
        <!-- Top Element -->
        <div class="flex flex-col gap-3">
          <!-- Title -->
          <div class="flex sm:flex-row flex-col justify-between">
            <div class="w-full">
              <textarea
                ref="titleRef"
                class="w-full resize-none border-0 text-3xl-bold bg-transparent placeholder-ink-gray-3 p-0 focus:ring-0 overflow-hidden"
                v-model="title"
                :placeholder="__('Title')"
                rows="1"
                wrap="soft"
                maxlength="140"
                autofocus
                :disabled="!editable"
              />
              <div
                v-if="!editable && isCustomerPortal"
                class="flex gap-1 items-center pt-1.5"
              >
                <!-- Avatar -->
                <div class="flex gap-2 pb-1.5 items-center justify-center">
                  <Avatar
                    :image="article.data.author.image"
                    :label="article.data.author.name"
                    size="md"
                  />
                  <div class="flex gap-1 items-end">
                    <p class="truncate capitalize text-base text-ink-gray-7">
                      {{ article.data.author.name }}
                    </p>
                    <IconDot class="h-4 w-4 text-ink-gray-5" />
                    <div class="text-base text-ink-gray-7">
                      {{
                        dayjsLocal(article.data.modified).format(
                          "MMM D, h:mm A"
                        )
                      }}
                    </div>
                  </div>
                </div>
              </div>
              <div
                v-if="!editable && !isCustomerPortal && !isMobileView"
                class="text-p-sm text-ink-gray-4 items-center"
              >
                <span>{{ views }} {{ __("views") }}</span>
              </div>
            </div>
            <div class="flex gap-4 justify-between sm:items-start">
              <div class="flex gap-4 text-p-sm items-center">
                <div
                  class="flex items-center gap-2"
                  v-if="!editable && !isCustomerPortal"
                >
                  <Button
                    variant="ghost"
                    size="md"
                    class="flex shrink-0 !w-auto"
                    :disabled="!isCustomerPortal"
                  >
                    <template #suffix>
                      {{ likes }}
                    </template>
                    <template #icon>
                      <ThumbsUpFilledIcon
                        v-if="feedback === 1 && isCustomerPortal"
                        class="size-4"
                      />
                      <ThumbsUpIcon v-else class="size-4" />
                    </template>
                  </Button>
                  <Button
                    variant="ghost"
                    size="md"
                    class="flex shrink-0 !w-auto"
                    :disabled="!isCustomerPortal"
                  >
                    <template #suffix>
                      {{ dislikes }}
                    </template>
                    <template #icon>
                      <ThumbsDownFilledIcon
                        v-if="feedback === 2 && isCustomerPortal"
                        class="size-4"
                      />
                      <ThumbsDownIcon v-else class="size-4" />
                    </template>
                  </Button>
                </div>
              </div>
              <div class="flex gap-1 items-start justify-between">
                <Dropdown
                  :options="articleActions"
                  v-if="!editable && !isCustomerPortal"
                  @update:open="
                    (open) => open && (isConfirmingDeleteArticle = false)
                  "
                >
                  <Button size="md" variant="ghost">
                    <template #icon>
                      <IconMoreHorizontal class="h-4 w-4" />
                    </template>
                  </Button>
                </Dropdown>
                <div class="flex items-center gap-2" v-if="editable">
                  <Select
                    v-if="!isCustomerPortal"
                    v-model="visibility"
                    :options="visibilityOptions"
                    :aria-label="__('Visibility')"
                    class="w-32"
                  >
                    <template #prefix>
                      <component
                        :is="visibility === 'Internal' ? LucideLock : LucideGlobe"
                        class="size-3.5 text-ink-gray-6"
                      />
                    </template>
                  </Select>
                  <DiscardButton
                    :disabled="!isDirty"
                    :hide-dialog="!isDirty"
                    :title="__('Discard changes?')"
                    :message="__('Are you sure you want to discard changes?')"
                    @discard="handleDiscard"
                  />

                  <Button
                    icon-left="lucide-save"
                    :label="__('Save')"
                    @click="handleSave"
                    variant="solid"
                  />
                </div>
              </div>
            </div>
          </div>
        </div>

        <!-- Article Content -->
        <Editor
          ref="editorRef"
          :model-value="textEditorContentWithIDs"
          :extensions="extensions"
          :editable="editable"
          :upload-function="
            (file: any, options: any) =>
              uploadFunction(file, 'HD Article', articleId, true, options)
          "
          @change="(event:string) => { content = event; }"
          :placeholder="__('Write your article here...')"
        >
          <template #default>
            <!-- Scroll here so selected nodes aren't clipped. -->
            <div :class="editorScrollClass">
              <EditorContent class="rounded-b-6 max-w-[unset] prose-sm" />
            </div>
            <EditorFixedMenu
              v-if="editable"
              class="-ms-1 overflow-x-auto w-full"
              :items="fullToolbar"
            />
            <EditorTableMenu v-if="editable" />
          </template>
        </Editor>
        <div
          v-if="!editable && !isCustomerPortal"
          class="flex gap-1 items-center pt-1.5 mt-4"
        >
          <!-- Avatar -->
          <div class="flex gap-2 items-center justify-center">
            <Avatar
              :image="article.data.author.image"
              :label="article.data.author.name"
              size="lg"
            />
            <div class="flex flex-col justify-start gap-1">
              <p class="truncate capitalize text-p-base-medium text-ink-gray-9">
                <span class="text-base text-ink-gray-5"
                  >{{ __("published by") }}
                </span>
                {{ article.data.author.name }}
              </p>
              <div class="flex items-center gap-1">
                <span class="text-p-xs text-ink-gray-6">
                  {{
                    dayjsLocal(article.data.modified).format("MMM D, h:mm A")
                  }}
                </span>
                <IconDot
                  v-if="!editable && !isCustomerPortal && isMobileView"
                  class="h-4 w-4 text-ink-gray-5"
                />

                <span
                  v-if="!editable && !isCustomerPortal && isMobileView"
                  class="text-p-xs text-ink-gray-4 items-center"
                  >{{ views }} {{ __("views") }}</span
                >
              </div>
            </div>
          </div>
        </div>
      </div>

      <div class="p-4" v-if="isCustomerPortal">
        <ArticleFeedback :feedback="feedback" :article-id="articleId" />
      </div>
    </div>
    <!-- Loading State -->
    <div
      v-if="article.loading"
      class="w-full h-screen flex items-center justify-center"
    >
      <LoadingIndicator class="size-10" />
    </div>
    <MoveToCategoryModal
      v-model="moveToModal"
      @move="handleMoveToCategory"
      :exclude-category="article.data?.category_id"
    />
    <CategoryModal
      :edit="editTitle"
      v-model:title="category.title"
      v-model="showCategoryModal"
      @create="handleCategoryCreate"
    />
    <Dialog
      v-if="!isCustomerPortal"
      v-model:open="showHistoryDialog"
      :title="__('History')"
      size="xl"
    >
      <template #default>
        <div
          v-if="articleVersions.loading"
          class="flex items-center justify-center py-8"
        >
          <LoadingIndicator class="size-6" />
        </div>
        <div
          v-else-if="!articleVersions.data?.length"
          class="py-8 text-center text-p-sm text-ink-gray-5"
        >
          {{ __("No version history found.") }}
        </div>
        <div v-else class="flex max-h-[60vh] flex-col gap-3 overflow-y-auto">
          <div
            v-for="ver in articleVersions.data"
            :key="ver.name"
            class="flex flex-col gap-2 rounded-lg border border-outline-gray-2 bg-surface-white p-3"
          >
            <div class="flex flex-wrap items-center justify-between gap-2">
              <div class="flex items-center gap-2">
                <Avatar
                  :image="ver.owner?.image"
                  :label="ver.owner?.name || ''"
                  size="sm"
                />
                <span class="text-sm font-medium text-ink-gray-9">
                  {{ ver.owner?.name }}
                </span>
                <span class="text-xs text-ink-gray-5">
                  {{ dayjsLocal(ver.creation).format("YYYY. MM. DD. HH:mm") }}
                </span>
              </div>
              <div class="flex items-center gap-1.5">
                <template v-if="confirmRestoreVersion === ver.name">
                  <Button
                    icon-left="lucide-check"
                    size="sm"
                    variant="solid"
                    :loading="restoreVersion.loading"
                    :label="__('Confirm Restore')"
                    @click="handleRestoreVersion(ver.name)"
                  />
                  <Button
                    icon-left="lucide-x"
                    size="sm"
                    variant="ghost"
                    :label="__('Cancel')"
                    @click="confirmRestoreVersion = null"
                  />
                </template>
                <Button
                  icon-left="lucide-undo-2"
                  v-else-if="hasRestorableChanges(ver.changes)"
                  size="sm"
                  variant="outline"
                  :label="__('Restore to Draft')"
                  @click="confirmRestoreVersion = ver.name"
                />
              </div>
            </div>
            <div v-if="ver.changes?.length" class="flex flex-col gap-1.5">
              <div
                v-for="(change, idx) in ver.changes"
                :key="`${ver.name}-${idx}`"
                class="flex flex-wrap items-baseline gap-2 rounded bg-surface-gray-1 px-2.5 py-1.5 text-xs text-ink-gray-7"
              >
                <Badge variant="subtle" theme="gray" size="sm">
                  {{ versionFieldLabel(change.field, change.label) }}
                </Badge>
                <span class="truncate text-ink-gray-5">
                  {{ formatVersionPreview(change.field, change.old) }}
                </span>
                <span class="text-ink-gray-4">→</span>
                <span class="truncate text-ink-gray-8">
                  {{ formatVersionPreview(change.field, change.new) }}
                </span>
              </div>
            </div>
          </div>
        </div>
      </template>
    </Dialog>
  </div>
</template>

<script setup lang="ts">
import DiscardButton from "@/components/DiscardButton.vue";
import LayoutHeader from "@/components/LayoutHeader.vue";
import { buildEditorExtensions, fullToolbar } from "@/components/editor/config";
import {
  ThumbsDownFilledIcon,
  ThumbsDownIcon,
  ThumbsUpFilledIcon,
  ThumbsUpIcon,
} from "@/components/icons";
import ArticleFeedback from "@/components/knowledge-base/ArticleFeedback.vue";
import CategoryModal from "@/components/knowledge-base/CategoryModal.vue";
import MoveToCategoryModal from "@/components/knowledge-base/MoveToCategoryModal.vue";
import { useScreenSize } from "@/composables/screen";
import { useAuthStore } from "@/stores/auth";
import {
  deleteRes as deleteArticle,
  incrementView,
  moveToCategory,
  newCategory,
  updateRes as updateArticle,
} from "@/stores/knowledgeBase";
import { capture } from "@/telemetry";
import { __ } from "@/translation";
import { Article, Breadcrumb, Error, FeedbackAction, Resource } from "@/types";
import {
  ConfirmDelete,
  copyToClipboard,
  isCustomerPortal,
  uploadFunction,
} from "@/utils";
import {
  Avatar,
  Badge,
  Breadcrumbs,
  Button,
  createResource,
  dayjsLocal,
  debounce,
  Dialog,
  Dropdown,
  LoadingIndicator,
  Select,
  toast,
  usePageMeta,
} from "frappe-ui";
import LucideGlobe from "~icons/lucide/globe";
import LucideHistory from "~icons/lucide/history";
import LucideLock from "~icons/lucide/lock";
import {
  Editor,
  EditorContent,
  EditorFixedMenu,
  EditorTableMenu,
} from "frappe-ui/editor";
import { computed, nextTick, onMounted, reactive, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import IconDot from "~icons/lucide/dot";
import IconMoreHorizontal from "~icons/lucide/more-horizontal";

const extensions = buildEditorExtensions();
const { isMobileView } = useScreenSize();

const props = defineProps({
  articleId: {
    type: String,
    required: true,
  },
});

const showCategoryModal = ref(false);
const editTitle = ref(false);

function handleCategoryCreate() {
  newCategory.submit(
    {
      title: category.title,
    },
    {
      onSuccess: (data: any) => {
        showCategoryModal.value = false;
        router.push({
          name: "Article",
          params: {
            articleId: data.article,
          },
          query: {
            category: data.category,
            title: category.title,
            isEdit: 1,
          },
        });
        //update category name in breadcrumb
        article.data.category_name = category.title;
        toast.success(__("Category created successfully."));
      },
      onError: (error: string) => {
        toast.error(error);
      },
    }
  );
}

const category = reactive({
  title: "",
  id: "",
});

const router = useRouter();
const route = useRoute();
const authStore = useAuthStore();

const editorRef = ref(null);
const editable = ref(route.query.isEdit ?? false);
const likes = ref(0);
const dislikes = ref(0);
const views = ref(0);
const content = ref("");
const title = ref("");
const visibility = ref<string>("Public");
const feedback = ref<FeedbackAction>();

const visibilityOptions = computed(() => [
  { label: __("Public"), value: "Public" },
  { label: __("Internal"), value: "Internal" },
]);

const titleRef = ref(null);
watch(
  () => titleRef.value,
  (newVal) => {
    if (!newVal) return;

    if (newVal.scrollHeight > newVal.clientHeight) {
      newVal.style.height = newVal.scrollHeight + "px";
    }
  }
);

const categories = createResource({
  url: "frappe.client.get_count",
  makeParams: () => ({
    doctype: "HD Article Category",
  }),
  auto: true,
});

const article: Resource<Article> = createResource({
  url: "helpdesk.api.knowledge_base.get_article",
  params: {
    name: props.articleId,
  },
  auto: true,
  onSuccess: (data: Article) => {
    content.value = data.content;
    title.value = data.title;
    visibility.value = data.visibility || "Public";
    feedback.value = data.feedback;
    if (isCustomerPortal.value) {
      capture("article_viewed", {
        data: {
          user: authStore.userId,
          article: data.name,
          title: data.title,
        },
      });
      incrementArticleViews(data.name);
    }
  },
  onError: (err: Error) => {
    if (err.exc_type === "PermissionError") {
      router.replace({
        name: "CustomerKnowledgeBase",
      });
    }
  },
});

const articleStats = createResource({
  url: "helpdesk.api.article.get_article_stats",
  params: { article_name: props.articleId },
  onSuccess(data) {
    likes.value = data.likes;
    dislikes.value = data.dislikes;
    views.value = data.views;
  },
  auto: true,
});

function incrementArticleViews(articleId: string) {
  incrementView.submit(
    {
      article: articleId,
    },
    {
      onError: (err: Error) => {
        if (err.exc_type === "RateLimitExceededError") {
          return;
        }
      },
    }
  );
}

const toggleStatus = debounce(() => {
  const status = article.data?.status === "Published" ? "Draft" : "Published";
  updateArticle.submit(
    {
      doctype: "HD Article",
      name: article.data.name,
      fieldname: "status",
      value: status,
    },
    {
      onSuccess: () => {
        if (status === "Published")
          toast.success(__("Article published successfully."));
        else toast.success(__("Article unpublished successfully."));
        article.reload();
      },
    }
  );
}, 300);
const isDirty = ref(false);

const moveToModal = ref(false);

function handleMoveToCategory(category: string) {
  moveToCategory.submit(
    {
      category,
      articles: [props.articleId],
    },
    {
      onSuccess: () => {
        article.reload();
        moveToModal.value = false;
        toast.success(__(`Article has been successfully moved.`));
      },
      onError: (error: Error) => {
        let msg = error?.messages?.[0] || error.message;
        toast.error(msg);
        moveToModal.value = false;
      },
    }
  );
}

function handleEditMode() {
  editable.value = true;
  editorRef.value.editor.chain().focus("end").run();
}

function handleDiscard() {
  editable.value = false;
  isDirty.value = false;
  title.value = article.data.title;
  content.value = article.data.content;
  visibility.value = article.data?.visibility || "Public";
  const original = addLinksToHeadings(article.data.content);
  textEditorContentWithIDs.value = null;
  nextTick(() => {
    textEditorContentWithIDs.value = original;
  });
}

function hasParagraphContent(html: string) {
  if (!html) return false;
  const parser = new DOMParser();
  const doc = parser.parseFromString(html, "text/html");
  const paragraphs = doc.querySelectorAll("p");
  return Array.from(paragraphs).some((p) => {
    return p.textContent.trim().length > 0;
  });
}

function handleSave() {
  const titleVal = title.value?.trim();
  const bodyText = hasParagraphContent(content.value);

  if (!titleVal) {
    toast.error(__("Article title cannot be set as empty"));
    return;
  }

  if (!bodyText) {
    toast.error(__("Article body cannot be set as empty."));
    return;
  }

  editable.value = false;
  handleArticleUpdate();
}

function handleArticleUpdate() {
  if (!isDirty.value) return;
  updateArticle.submit(
    {
      doctype: "HD Article",
      name: article.data.name,
      fieldname: {
        content: content.value,
        title: title.value,
        visibility: visibility.value,
      },
    },
    {
      onSuccess: () => {
        capture("article_updated", {
          data: {
            category: props.articleId,
          },
        });
        toast.success(__("Article updated successfully."));
        isDirty.value = false;
        article.reload();
      },
    }
  );
}

function handleDelete() {
  deleteArticle.submit(
    { doctype: "HD Article", name: article.data.name },
    {
      onSuccess: () => {
        toast.success(__("Article deleted successfully."));
        router.push({ name: "AgentKnowledgeBase" });
      },
    }
  );
}
const textEditorContentWithIDs = ref(null);
watch(
  () => article.data?.content,
  (newContent) => {
    if (newContent) {
      textEditorContentWithIDs.value = addLinksToHeadings(newContent);
    }
  },
  { immediate: true }
);

function addLinksToHeadings(content: string) {
  const parser = new DOMParser();
  const doc = parser.parseFromString(content, "text/html");
  const headings = doc.querySelectorAll("h2, h3, h4, h5, h6");
  headings.forEach((heading) => {
    const text = heading.textContent.trim();
    const id = text.replace(/[^a-z0-9]+/gi, "-").toLowerCase();
    heading.setAttribute("id", id);
  });
  return doc.body.innerHTML;
}
function scrollToHeading() {
  const articleHeading = window.location.hash;
  if (!articleHeading) return;
  const headingElement = document.querySelector(articleHeading) as HTMLElement;
  if (!headingElement) return;
  headingElement.scrollIntoView({ behavior: "smooth" });
  headingElement.classList.add("transition-all");
  const fontSize = headingElement.style.fontSize;
  setTimeout(() => {
    headingElement.style.fontSize = "1.5rem";
    setTimeout(() => {
      headingElement.style.fontSize = fontSize;
    }, 500);
  }, 500);
}

watch(
  () => articleStats.data,
  (stats) => {
    if (stats) {
      likes.value = stats.likes;
      dislikes.value = stats.dislikes;
    }
  }
);

watch(
  [() => content.value, () => title.value, () => visibility.value],
  ([newContent, newTitle, newVisibility]) => {
    isDirty.value =
      newContent !== article.data?.content ||
      newTitle !== article.data?.title ||
      newVisibility !== (article.data?.visibility || "Public");
  }
);

const editorScrollClass = computed(
  () =>
    editable.value &&
    "-mx-4 px-4 overflow-auto h-[calc(100vh-340px)] sm:h-[calc(100vh-250px)]"
);

const isConfirmingDeleteArticle = ref(false);
const showHistoryDialog = ref(false);
const confirmRestoreVersion = ref<string | null>(null);
const RESTORABLE_FIELDS = new Set(["title", "content", "category", "visibility"]);

const articleVersions = createResource({
  url: "helpdesk.api.knowledge_base.get_article_versions",
  makeParams: () => ({ name: props.articleId }),
  auto: false,
});

const restoreVersion = createResource({
  url: "helpdesk.api.knowledge_base.restore_article_version",
  onSuccess: () => {
    showHistoryDialog.value = false;
    confirmRestoreVersion.value = null;
    toast.success(__("Article restored to Draft."));
    article.reload();
  },
  onError: (err: Error) => {
    toast.error(err?.messages?.[0] || err.message || __("Failed to restore article."));
  },
});

function openHistoryDialog() {
  confirmRestoreVersion.value = null;
  showHistoryDialog.value = true;
  articleVersions.fetch();
}

function handleRestoreVersion(versionName: string) {
  restoreVersion.submit({ name: props.articleId, version_name: versionName });
}

function hasRestorableChanges(changes: Array<{ field: string }>) {
  return (changes || []).some((c) => RESTORABLE_FIELDS.has(c.field));
}

function versionFieldLabel(field: string, metaLabel?: string) {
  const labels: Record<string, string> = {
    title: __("Title"),
    content: __("Content"),
    category: __("Category"),
    visibility: __("Visibility"),
    status: __("Status"),
    published_on: __("Published On"),
    author: __("Author"),
    views: __("Views"),
    idx: __("Order"),
  };
  return labels[field] || (metaLabel ? __(metaLabel) : field);
}

function formatVersionPreview(field: string, value: unknown) {
  if (value === null || value === undefined || value === "") return __("(empty)");
  let text = String(value);
  if (field === "content") {
    const doc = new DOMParser().parseFromString(text, "text/html");
    text = (doc.body.textContent || "").replace(/\s+/g, " ").trim();
  } else if (field === "status" || field === "visibility") {
    text = __(text);
  }
  return text.length > 100 ? `${text.slice(0, 100)}…` : text || __("(empty)");
}

const articleActions = computed(() => [
  {
    label: __("Edit"),
    icon: "lucide-edit",
    onClick: () => {
      handleEditMode();
    },
  },
  {
    label: __("History"),
    icon: LucideHistory,
    onClick: openHistoryDialog,
  },

  ...(categories.data && categories.data > 1
    ? [
        {
          label: __("Move To"),
          icon: "lucide-corner-up-right",
          onClick: () => (moveToModal.value = true),
        },
      ]
    : [
        {
          label: __("Add Category"),
          icon: "lucide-folder-plus",
          onClick: () => (showCategoryModal.value = true),
        },
      ]),
  {
    label: __("Share"),
    icon: "lucide-link",
    onClick: () => {
      const url = new URL(window.location.href);
      url.pathname = `/helpdesk/kb-public/articles/${props.articleId}`;
      copyToClipboard(url.toString(), __("Article link copied to clipboard"));
    },
  },
  {
    group: __("Danger"),
    hideLabel: true,
    options: [
      ...ConfirmDelete({
        onConfirmDelete: handleDelete,
        isConfirmingDelete: isConfirmingDeleteArticle,
      }),
    ],
  },
]);

const breadcrumbs = computed(() => {
  const items: Breadcrumb[] = [
    {
      label: isMobileView.value ? __("KB") : __("Knowledge Base"),
      route: {
        name: isCustomerPortal.value
          ? "CustomerKnowledgeBase"
          : "AgentKnowledgeBase",
      },
    },
  ];
  if (article.data?.category_name) {
    let item = {
      label: article.data?.category_name,
    };
    if (isCustomerPortal.value) {
      item["route"] = {
        name: "Articles",
        params: {
          categoryId: article.data?.category_id,
        },
      };
    } else {
      item["route"] = {
        name: "AgentKnowledgeBase",
      };
    }
    items.push(item);
  }
  if (article.data?.title) {
    items.push({
      label: article.data?.title,
      route: { name: "Article" },
    });
  }
  return items;
});

onMounted(() => {
  setTimeout(() => {
    scrollToHeading();
  }, 100);
});

usePageMeta(() => {
  return {
    title: article.data?.title + ` - ${article.data?.category_name} `,
  };
});
</script>
