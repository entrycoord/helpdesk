<template>
  <SettingsLayoutBase
    :title="__('Ticket Statuses')"
    :description="
      __('Configure ticket statuses, their SLA phases, and display order.')
    "
  >
    <template #header-actions>
      <Button
        :label="__('New')"
        class="rtl:flex-row-reverse"
        theme="gray"
        variant="solid"
        @click="openNewDialog"
      >
        <template #prefix>
          <LucidePlus class="size-4" />
        </template>
      </Button>
    </template>
    <template #content>
      <div class="grow">
        <div
          v-if="statuses.list.loading && !statuses.data?.length"
          class="flex items-center justify-center py-8"
        >
          <LoadingIndicator class="size-5" />
        </div>

        <ErrorMessage
          v-else-if="statuses.list.error && !statuses.data?.length"
          :message="extractErrorMessage(statuses.list.error)"
        />

        <EmptyState
          v-else-if="!statuses.list.loading && !statuses.data?.length"
          variant="badge"
          :icon="LucideCircleDot"
          :title="__('No ticket statuses found')"
          :description="__('Add one to get started.')"
        />

        <div v-else class="w-full -ms-2">
          <div
            class="grid grid-cols-12 items-center gap-3 text-sm text-ink-gray-5"
          >
            <div class="col-span-5 ms-2">{{ __("Status") }}</div>
            <div class="col-span-3 flex items-center gap-1">
              <span>{{ __("SLA Phase") }}</span>
              <Tooltip :text="slaPhaseTooltip" side="top">
                <LucideInfo
                  class="size-3.5 text-ink-gray-5 cursor-help shrink-0"
                />
              </Tooltip>
            </div>
            <div class="col-span-1">{{ __("Order") }}</div>
            <div class="col-span-2">{{ __("Color") }}</div>
            <div class="col-span-1" />
          </div>
          <hr class="mt-2 mx-2" />
          <div v-for="(status, index) in statuses.data" :key="status.name">
            <div
              class="grid grid-cols-12 items-center gap-3 cursor-pointer hover:bg-surface-sidebar rounded-4 h-12.5"
              @click="openEditDialog(status)"
            >
              <div class="col-span-5 py-3 ps-2 flex items-center gap-2 min-w-0">
                <IndicatorIcon
                  :class="parseColor(status.color || '')"
                  class="shrink-0"
                />
                <span class="text-base-medium text-ink-gray-7 truncate">
                  {{ __(status.label_agent || status.name) }}
                </span>
                <Badge
                  v-if="!status.enabled"
                  :label="__('Disabled')"
                  variant="subtle"
                  theme="gray"
                  class="shrink-0"
                />
              </div>
              <div class="col-span-3">
                <Badge
                  :label="slaPhaseLabel(status.category)"
                  variant="subtle"
                  theme="gray"
                />
              </div>
              <div class="col-span-1 text-base text-ink-gray-7">
                {{ status.order ?? 0 }}
              </div>
              <div class="col-span-2 text-base text-ink-gray-7 truncate">
                {{ status.color ? __(status.color) : __("None") }}
              </div>
              <div class="col-span-1 flex justify-end pe-2">
                <Button
                  variant="ghost"
                  :aria-label="__('Edit')"
                  @click.stop="openEditDialog(status)"
                >
                  <template #icon>
                    <LucidePencil class="size-4 text-ink-gray-6" />
                  </template>
                </Button>
              </div>
            </div>
            <hr v-if="index !== statuses.data.length - 1" class="mx-2" />
          </div>
        </div>
      </div>
    </template>
  </SettingsLayoutBase>

  <Dialog
    v-model:open="showDialog"
    :title="isEditing ? __('Edit Ticket Status') : __('New Ticket Status')"
  >
    <template #default>
      <form class="flex flex-col gap-4" @submit.prevent="saveStatus">
        <div v-if="!isEditing">
          <FormControl
            v-model="form.label_agent"
            type="text"
            :label="__('Label')"
            :placeholder="__('e.g. Waiting for Customer')"
            required
          />
        </div>
        <div v-else class="flex flex-col gap-1">
          <FormControl
            :model-value="form.label_agent"
            type="text"
            :label="__('Label')"
            disabled
          />
          <p class="text-p-xs text-ink-gray-5">
            {{
              __(
                "Renaming a status is done via Desk to preserve existing ticket links."
              )
            }}
          </p>
        </div>

        <p v-if="isClosedStatus" class="text-p-sm text-ink-gray-6">
          {{ __("Only Color and Order can be modified for the Closed status.") }}
        </p>

        <div class="flex flex-col gap-1.5">
          <div class="flex items-center gap-1 text-xs text-ink-gray-6">
            <span>{{ __("SLA Phase") }}</span>
            <Tooltip :text="slaPhaseTooltip" side="top">
              <LucideInfo
                class="size-3.5 text-ink-gray-5 cursor-help shrink-0"
              />
            </Tooltip>
          </div>
          <FormControl
            v-model="form.category"
            type="select"
            :options="categoryOptions"
            :disabled="isClosedStatus"
            required
          />
        </div>

        <div class="grid grid-cols-2 gap-4">
          <FormControl
            v-model="form.color"
            type="select"
            :label="__('Color')"
            :options="colorOptions"
          />
          <FormControl
            v-model="form.order"
            type="number"
            :label="__('Order')"
            :placeholder="__('0')"
          />
        </div>

        <div class="flex items-center justify-between pt-1">
          <span class="text-base-medium text-ink-gray-8">
            {{ __("Enabled") }}
          </span>
          <Switch v-model="form.enabled" :disabled="isClosedStatus" />
        </div>

        <div class="flex items-center justify-between">
          <span class="text-base-medium text-ink-gray-8">
            {{ __("Show end users a different view") }}
          </span>
          <Switch v-model="form.different_view" :disabled="isClosedStatus" />
        </div>

        <FormControl
          v-if="form.different_view"
          v-model="form.label_customer"
          type="text"
          :label="__('Label (customer view)')"
          :placeholder="__('e.g. Awaiting Response')"
          :disabled="isClosedStatus"
          required
        />

        <ErrorMessage v-if="formError" :message="formError" />
      </form>
    </template>
    <template #actions>
      <div class="flex justify-end gap-2">
        <Button
          icon-left="lucide-x"
          variant="subtle"
          theme="gray"
          :label="__('Cancel')"
          @click="showDialog = false"
        />
        <Button
          variant="solid"
          :icon-left="isEditing ? 'lucide-save' : 'lucide-plus'"
          :label="isEditing ? __('Save') : __('Create')"
          :loading="isSaving"
          :disabled="isSaving || (isEditing && editDoc?.get.loading)"
          @click="saveStatus"
        />
      </div>
    </template>
  </Dialog>
</template>

<script setup lang="ts">
import EmptyState from "@helpdesk/shared/EmptyState.vue";
import { IndicatorIcon } from "@/components/icons";
import SettingsLayoutBase from "@/components/layouts/SettingsLayoutBase.vue";
import { parseColor, useTicketStatusStore } from "@/stores/ticketStatus";
import { __ } from "@/translation";
import type { HDTicketStatus } from "@/types/doctypes";
import {
  Badge,
  Button,
  createDocumentResource,
  createListResource,
  createResource,
  Dialog,
  ErrorMessage,
  FormControl,
  LoadingIndicator,
  Switch,
  Tooltip,
  toast,
} from "frappe-ui";
import { computed, reactive, ref } from "vue";
import LucideCircleDot from "~icons/lucide/circle-dot";
import LucideInfo from "~icons/lucide/info";
import LucidePencil from "~icons/lucide/pencil";
import LucidePlus from "~icons/lucide/plus";

const STATUS_COLORS = [
  "Black",
  "Gray",
  "Blue",
  "Green",
  "Red",
  "Pink",
  "Orange",
  "Amber",
  "Yellow",
  "Cyan",
  "Teal",
  "Violet",
  "Purple",
] as const;

const ticketStatusStore = useTicketStatusStore();

const statuses = createListResource<HDTicketStatus>({
  doctype: "HD Ticket Status",
  fields: [
    "name",
    "label_agent",
    "label_customer",
    "different_view",
    "category",
    "color",
    "order",
    "enabled",
  ],
  orderBy: "`tabHD Ticket Status`.order asc",
  pageLength: 1000,
  auto: true,
});

const slaPhaseTooltip = computed(() =>
  __(
    "Fixed system phases that control the SLA timer: Active (timer running), Paused (timer paused), Completed (stops the SLA timer)."
  )
);

function slaPhaseLabel(category: string): string {
  if (category === "Open") return __("Active", null, "sla_phase");
  if (category === "Paused") return __("Paused", null, "sla_phase");
  if (category === "Resolved") return __("Completed", null, "sla_phase");
  return __(category);
}

const categoryOptions = computed(() => [
  { label: slaPhaseLabel("Open"), value: "Open" },
  { label: slaPhaseLabel("Paused"), value: "Paused" },
  { label: slaPhaseLabel("Resolved"), value: "Resolved" },
]);

const colorOptions = computed(() => [
  { label: __("None"), value: "" },
  ...STATUS_COLORS.map((color) => ({ label: __(color), value: color })),
]);

const showDialog = ref(false);
const isEditing = ref(false);
const editingName = ref("");
const formError = ref("");
const editDoc = ref<ReturnType<typeof createDocumentResource> | null>(null);

const form = reactive({
  label_agent: "",
  category: "Open" as HDTicketStatus["category"],
  color: "",
  order: 0 as number | string,
  enabled: true,
  different_view: false,
  label_customer: "",
});

const isClosedStatus = computed(
  () => isEditing.value && editingName.value === "Closed"
);

function extractErrorMessage(error: any): string {
  if (!error) return __("Something went wrong");
  if (typeof error === "string") return error;
  if (Array.isArray(error.messages) && error.messages.length) {
    return error.messages.join("\n");
  }
  return error.message || __("Something went wrong");
}

function resetForm() {
  form.label_agent = "";
  form.category = "Open";
  form.color = "";
  form.order = 0;
  form.enabled = true;
  form.different_view = false;
  form.label_customer = "";
  formError.value = "";
}

function openNewDialog() {
  isEditing.value = false;
  editingName.value = "";
  editDoc.value = null;
  resetForm();
  showDialog.value = true;
}

function openEditDialog(status: HDTicketStatus) {
  isEditing.value = true;
  editingName.value = status.name;
  formError.value = "";
  form.label_agent = status.label_agent || status.name;
  form.category = status.category;
  form.color = status.color || "";
  form.order = status.order ?? 0;
  form.enabled = Boolean(status.enabled);
  form.different_view = Boolean(status.different_view);
  form.label_customer = status.label_customer || "";
  editDoc.value = createDocumentResource({
    doctype: "HD Ticket Status",
    name: status.name,
    auto: true,
  });
  showDialog.value = true;
}

function reloadStatuses() {
  statuses.reload();
  ticketStatusStore.statuses.reload();
}

const createStatus = createResource({
  url: "frappe.client.insert",
  makeParams: () => ({
    doc: {
      doctype: "HD Ticket Status",
      label_agent: form.label_agent.trim(),
      category: form.category,
      color: form.color || "",
      order: Number(form.order) || 0,
      enabled: form.enabled ? 1 : 0,
      different_view: form.different_view ? 1 : 0,
      label_customer: form.different_view ? form.label_customer.trim() : "",
    },
  }),
  onSuccess() {
    showDialog.value = false;
    toast.success(__("Ticket status created"));
    reloadStatuses();
  },
  onError(error: any) {
    formError.value = extractErrorMessage(error);
  },
});

const isSaving = computed(
  () => createStatus.loading || Boolean(editDoc.value?.setValue.loading)
);

function saveStatus() {
  formError.value = "";
  if (!isEditing.value && !form.label_agent.trim()) {
    formError.value = __("Label is required.");
    return;
  }
  if (!form.category) {
    formError.value = __("SLA Phase is required.");
    return;
  }
  if (!isClosedStatus.value && form.different_view && !form.label_customer.trim()) {
    formError.value = __("Customer view label is required.");
    return;
  }

  if (!isEditing.value) {
    createStatus.submit();
    return;
  }

  if (!editDoc.value) return;
  const payload = isClosedStatus.value
    ? {
        color: form.color || "",
        order: Number(form.order) || 0,
      }
    : {
        category: form.category,
        color: form.color || "",
        order: Number(form.order) || 0,
        enabled: form.enabled ? 1 : 0,
        different_view: form.different_view ? 1 : 0,
        label_customer: form.different_view ? form.label_customer.trim() : "",
      };

  editDoc.value.setValue.submit(payload, {
    onSuccess() {
      showDialog.value = false;
      toast.success(__("Ticket status updated"));
      reloadStatuses();
    },
    onError(error: any) {
      formError.value = extractErrorMessage(error);
    },
  });
}
</script>
