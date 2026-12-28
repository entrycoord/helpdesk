<template>
  <SettingsLayoutBase
    :title="__('Ticket Types')"
    :description="__('Configure the ticket types agents and customers can choose from.')"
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
          v-if="types.list.loading && !types.data?.length"
          class="flex items-center justify-center py-8"
        >
          <LoadingIndicator class="size-5" />
        </div>

        <ErrorMessage
          v-else-if="types.list.error && !types.data?.length"
          :message="extractErrorMessage(types.list.error)"
        />

        <EmptyState
          v-else-if="!types.list.loading && !types.data?.length"
          variant="badge"
          :icon="LucideTag"
          :title="__('No ticket types found')"
          :description="__('Add one to get started.')"
        />

        <div v-else class="w-full -ms-2">
          <div
            class="grid grid-cols-12 items-center gap-3 text-sm text-ink-gray-5"
          >
            <div class="col-span-4 ms-2">{{ __("Type") }}</div>
            <div class="col-span-5">{{ __("Description") }}</div>
            <div class="col-span-2">{{ __("Priority") }}</div>
            <div class="col-span-1" />
          </div>
          <hr class="mt-2 mx-2" />
          <div v-for="(type, index) in types.data" :key="type.name">
            <div
              class="grid grid-cols-12 items-center gap-3 cursor-pointer hover:bg-surface-sidebar rounded-4 h-12.5"
              @click="openEditDialog(type)"
            >
              <div class="col-span-4 py-3 ps-2 flex items-center gap-2 min-w-0">
                <span class="text-base-medium text-ink-gray-7 truncate">
                  {{ __(type.name) }}
                </span>
                <Badge
                  v-if="type.is_system"
                  :label="__('System')"
                  variant="subtle"
                  theme="blue"
                  class="shrink-0"
                />
                <Badge
                  v-if="type.disabled"
                  :label="__('Disabled')"
                  variant="subtle"
                  theme="gray"
                  class="shrink-0"
                />
              </div>
              <div class="col-span-5 text-base text-ink-gray-7 truncate">
                {{ type.description || "-" }}
              </div>
              <div class="col-span-2 text-base text-ink-gray-7 truncate">
                {{ type.priority ? __(type.priority) : "-" }}
              </div>
              <div class="col-span-1 flex justify-end pe-2">
                <Button
                  variant="ghost"
                  :aria-label="__('Edit')"
                  @click.stop="openEditDialog(type)"
                >
                  <template #icon>
                    <LucidePencil class="size-4 text-ink-gray-6" />
                  </template>
                </Button>
              </div>
            </div>
            <hr v-if="index !== types.data.length - 1" class="mx-2" />
          </div>
        </div>
      </div>
    </template>
  </SettingsLayoutBase>

  <Dialog
    v-model:open="showDialog"
    :title="isEditing ? __('Edit Ticket Type') : __('New Ticket Type')"
  >
    <template #default>
      <form class="flex flex-col gap-4" @submit.prevent="saveType">
        <div v-if="!isEditing">
          <FormControl
            v-model="form.name"
            type="text"
            :label="__('Name')"
            :placeholder="__('e.g. Question')"
            required
          />
        </div>
        <div v-else class="flex flex-col gap-1">
          <FormControl
            :model-value="form.name"
            type="text"
            :label="__('Name')"
            disabled
          />
          <p class="text-p-xs text-ink-gray-5">
            {{
              __(
                "Renaming a type is done via Desk to preserve existing ticket links. The displayed name can be translated with a Translation record."
              )
            }}
          </p>
        </div>

        <FormControl
          v-model="form.description"
          type="textarea"
          :label="__('Description')"
        />

        <FormControl
          v-model="form.priority"
          type="select"
          :label="__('Priority')"
          :options="priorityOptions"
        />

        <div class="flex items-center justify-between pt-1">
          <span class="text-base-medium text-ink-gray-8">
            {{ __("Enabled") }}
          </span>
          <Switch v-model="form.enabled" />
        </div>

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
          @click="saveType"
        />
      </div>
    </template>
  </Dialog>
</template>

<script setup lang="ts">
import EmptyState from "@helpdesk/shared/EmptyState.vue";
import SettingsLayoutBase from "@/components/layouts/SettingsLayoutBase.vue";
import { __ } from "@/translation";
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
  toast,
} from "frappe-ui";
import { computed, reactive, ref } from "vue";
import LucidePencil from "~icons/lucide/pencil";
import LucidePlus from "~icons/lucide/plus";
import LucideTag from "~icons/lucide/tag";

interface TicketTypeRow {
  name: string;
  description?: string;
  priority?: string;
  is_system?: 0 | 1;
  disabled?: 0 | 1;
}

const types = createListResource<TicketTypeRow>({
  doctype: "HD Ticket Type",
  fields: ["name", "description", "priority", "is_system", "disabled"],
  orderBy: "`tabHD Ticket Type`.name asc",
  pageLength: 1000,
  auto: true,
});

const priorities = createListResource<{ name: string }>({
  doctype: "HD Ticket Priority",
  fields: ["name"],
  pageLength: 100,
  auto: true,
});

const priorityOptions = computed(() => [
  { label: __("None"), value: "" },
  ...(priorities.data || []).map((p) => ({ label: __(p.name), value: p.name })),
]);

const showDialog = ref(false);
const isEditing = ref(false);
const editingName = ref("");
const formError = ref("");
const editDoc = ref<ReturnType<typeof createDocumentResource> | null>(null);

const form = reactive({
  name: "",
  description: "",
  priority: "",
  enabled: true,
});

function extractErrorMessage(error: any): string {
  if (!error) return __("Something went wrong");
  if (typeof error === "string") return error;
  if (Array.isArray(error.messages) && error.messages.length) {
    return error.messages.join("\n");
  }
  return error.message || __("Something went wrong");
}

function resetForm() {
  form.name = "";
  form.description = "";
  form.priority = "";
  form.enabled = true;
  formError.value = "";
}

function openNewDialog() {
  isEditing.value = false;
  editingName.value = "";
  editDoc.value = null;
  resetForm();
  showDialog.value = true;
}

function openEditDialog(type: TicketTypeRow) {
  isEditing.value = true;
  editingName.value = type.name;
  formError.value = "";
  form.name = type.name;
  form.description = type.description || "";
  form.priority = type.priority || "";
  form.enabled = !type.disabled;
  editDoc.value = createDocumentResource({
    doctype: "HD Ticket Type",
    name: type.name,
    auto: true,
  });
  showDialog.value = true;
}

const createType = createResource({
  url: "frappe.client.insert",
  makeParams: () => ({
    doc: {
      doctype: "HD Ticket Type",
      __newname: form.name.trim(),
      description: form.description,
      priority: form.priority || null,
      disabled: form.enabled ? 0 : 1,
    },
  }),
  onSuccess() {
    showDialog.value = false;
    toast.success(__("Ticket type created"));
    types.reload();
  },
  onError(error: any) {
    formError.value = extractErrorMessage(error);
  },
});

const isSaving = computed(
  () => createType.loading || Boolean(editDoc.value?.setValue.loading)
);

function saveType() {
  formError.value = "";
  if (!isEditing.value && !form.name.trim()) {
    formError.value = __("Name is required.");
    return;
  }
  if (!isEditing.value) {
    createType.submit();
    return;
  }
  if (!editDoc.value) return;
  editDoc.value.setValue.submit(
    {
      description: form.description,
      priority: form.priority || null,
      disabled: form.enabled ? 0 : 1,
    },
    {
      onSuccess() {
        showDialog.value = false;
        toast.success(__("Ticket type updated"));
        types.reload();
      },
      onError(error: any) {
        formError.value = extractErrorMessage(error);
      },
    }
  );
}
</script>
