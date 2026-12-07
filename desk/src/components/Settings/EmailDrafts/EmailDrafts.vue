<template>
  <SettingsLayoutBase
    :description="
      __(
        'Agents can save a reply as a draft on the server, list the drafts of a ticket and continue them on any computer.'
      )
    "
  >
    <template #title>
      <div class="flex items-center gap-2">
        <h1 class="text-md-semibold text-ink-gray-8">
          {{ __("Email drafts") }}
        </h1>
        <UnsavedBadge :show="isDirty" />
      </div>
    </template>
    <template #header-actions>
      <Transition name="fade">
        <div v-if="isDirty">
          <Button
            :label="__('Save')"
            variant="solid"
            icon-left="lucide-save"
            :loading="saveResource.loading"
            @click="save"
          />
        </div>
      </Transition>
    </template>
    <template #content>
      <div
        v-if="!loaded"
        class="absolute inset-x-0 bottom-0 top-5.5 flex items-center justify-center"
      >
        <LoadingIndicator class="w-4" />
      </div>
      <div v-else class="flex min-w-0 flex-col gap-6">
        <div class="flex items-center justify-between gap-4">
          <div class="flex min-w-0 flex-col gap-1">
            <span class="text-base-medium text-ink-gray-8">{{
              __("Enable email drafts")
            }}</span>
            <span class="text-p-sm text-ink-gray-6">{{
              __(
                "Off: the reply box only keeps its text in this browser, as before."
              )
            }}</span>
          </div>
          <Switch v-model="form.enabled" />
        </div>

        <template v-if="form.enabled">
          <div class="flex items-center justify-between gap-4">
            <div class="flex min-w-0 flex-col gap-1">
              <span class="text-base-medium text-ink-gray-8">{{
                __("Save drafts automatically")
              }}</span>
              <span class="text-p-sm text-ink-gray-6">{{
                __(
                  "Off: a draft is saved only when the agent presses Save draft or hides the reply box."
                )
              }}</span>
            </div>
            <Switch v-model="form.autosave" />
          </div>

          <FormControl
            v-if="form.autosave"
            v-model="form.autosaveSeconds"
            type="select"
            :label="__('Auto-save after')"
            :options="secondsOptions"
          />

          <hr />

          <div class="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <FormControl
              v-model="form.retentionDays"
              type="number"
              min="0"
              :label="__('Keep drafts for (days)')"
              :description="
                __(
                  'A draft not changed for this long is deleted. 0 keeps drafts for ever. Empty drafts go after one day.'
                )
              "
            />
            <FormControl
              v-if="Number(form.retentionDays) > 0"
              v-model="form.warningDays"
              type="number"
              min="0"
              :label="__('Warn before deletion (days)')"
              :description="
                __(
                  'Drafts about to expire are marked in the list, with a button to keep them. 0 = no warning period.'
                )
              "
              :error="warningError"
            />
          </div>

          <div class="flex min-w-0 flex-col gap-3">
            <div>
              <div class="text-base-semibold text-ink-gray-9">
                {{ __("Who is told about the cleanup") }}
              </div>
              <p class="mt-1 text-p-sm text-ink-gray-6">
                {{
                  __(
                    "They get one summary of each daily cleanup. When a cleanup fails and nobody is named, the System Managers are told."
                  )
                }}
              </p>
            </div>
            <MultiSelect
              v-model="form.notifyRoles"
              :options="roleOptions"
              :label="__('Roles')"
              :placeholder="__('Choose roles')"
            />
            <MultiSelect
              v-model="form.notifyUsers"
              :options="userOptions"
              :label="__('Users')"
              :placeholder="__('Choose users')"
            />
          </div>

          <div class="flex min-w-0 flex-col gap-2">
            <div class="flex items-center gap-2">
              <Button
                :label="__('Preview cleanup')"
                icon-left="lucide-list-checks"
                :loading="preview.loading"
                @click="preview.submit()"
              />
              <span
                v-if="previewText"
                class="min-w-0 text-p-sm text-ink-gray-7"
              >
                {{ previewText }}
              </span>
            </div>
            <p class="text-p-sm text-ink-gray-5">
              {{
                __(
                  "Shows what the next daily cleanup would delete or warn about. Nothing is changed."
                )
              }}
            </p>
          </div>

          <p class="flex items-start gap-2 text-p-sm text-ink-gray-5">
            <LucideInfo class="mt-0.5 size-4 shrink-0" />
            <span>
              {{
                __(
                  "Actions staged with a saved reply are not part of a draft; they stay in the agent's browser."
                )
              }}
            </span>
          </p>
        </template>
      </div>
    </template>
  </SettingsLayoutBase>
</template>

<script setup lang="ts">
import SettingsLayoutBase from "@/components/layouts/SettingsLayoutBase.vue";
import UnsavedBadge from "@/components/UnsavedBadge.vue";
import { __ } from "@/translation";
import { getErrorMessage } from "@/utils";
import {
  Button,
  createResource,
  FormControl,
  LoadingIndicator,
  MultiSelect,
  Switch,
  toast,
} from "frappe-ui";
import { computed, onBeforeUnmount, ref, watch } from "vue";
import LucideInfo from "~icons/lucide/info";
import { disableSettingModalOutsideClick } from "../settingsModal";

interface DraftSettingsForm {
  enabled: boolean;
  autosave: boolean;
  autosaveSeconds: string;
  retentionDays: string | number;
  warningDays: string | number;
  notifyRoles: string[];
  notifyUsers: string[];
}

const emptyForm = (): DraftSettingsForm => ({
  enabled: false,
  autosave: true,
  autosaveSeconds: "5",
  retentionDays: 90,
  warningDays: 14,
  notifyRoles: [],
  notifyUsers: [],
});

const form = ref<DraftSettingsForm>(emptyForm());
const initial = ref<string | null>(null);
const loaded = computed(() => initial.value !== null);

// a setting that is missing (removed field, older database) shows its default
const numberOr = (value: unknown, fallback: number) =>
  value === null || value === undefined || value === ""
    ? fallback
    : Number(value);

const toForm = (data: Record<string, any>): DraftSettingsForm => ({
  enabled: Boolean(Number(data.enable_email_drafts)),
  autosave:
    data.email_draft_autosave == null
      ? true
      : Boolean(Number(data.email_draft_autosave)),
  autosaveSeconds: String(data.email_draft_autosave_seconds || "5"),
  retentionDays: numberOr(data.email_draft_retention_days, 90),
  warningDays: numberOr(data.email_draft_expiry_warning_days, 14),
  notifyRoles: (data.email_draft_notify_roles || []).map(
    (row: { role: string }) => row.role
  ),
  notifyUsers: (data.email_draft_notify_users || []).map(
    (row: { user: string }) => row.user
  ),
});

function applyData(data: Record<string, any>) {
  form.value = toForm(data);
  initial.value = JSON.stringify(form.value);
}

createResource({
  url: "frappe.client.get",
  params: { doctype: "HD Settings", name: "HD Settings" },
  auto: true,
  onSuccess: applyData,
});

const secondsOptions = computed(() =>
  [5, 10, 30, 60].map((seconds) => ({
    label: __("{0} seconds", [seconds]),
    value: String(seconds),
  }))
);

// What exists is picked, never typed: roles and agents come from the site.
const roles = createResource({
  url: "frappe.client.get_list",
  params: {
    doctype: "Role",
    fields: ["name"],
    filters: { disabled: 0, desk_access: 1 },
    order_by: "name asc",
    limit_page_length: 0,
  },
  auto: true,
});
const users = createResource({
  url: "frappe.client.get_list",
  params: {
    doctype: "User",
    fields: ["name", "full_name"],
    filters: { enabled: 1, user_type: "System User" },
    order_by: "full_name asc",
    limit_page_length: 0,
  },
  auto: true,
});

// a saved name that no longer exists in the list keeps a row of its own, so it can be removed
function withSaved(
  options: { label: string; value: string }[],
  saved: string[]
) {
  const known = new Set(options.map((option) => option.value));
  return [
    ...saved
      .filter((value) => !known.has(value))
      .map((value) => ({ label: value, value })),
    ...options,
  ];
}
const roleOptions = computed(() =>
  withSaved(
    (roles.data || []).map((row: { name: string }) => ({
      label: __(row.name),
      value: row.name,
    })),
    form.value.notifyRoles
  )
);
const userOptions = computed(() =>
  withSaved(
    (users.data || []).map((row: { name: string; full_name?: string }) => ({
      label: row.full_name ? `${row.full_name} (${row.name})` : row.name,
      value: row.name,
    })),
    form.value.notifyUsers
  )
);

const warningError = computed(() => {
  const retention = Number(form.value.retentionDays);
  const warning = Number(form.value.warningDays);
  if (retention > 0 && warning >= retention) {
    return __(
      "The warning period must be shorter than the time drafts are kept."
    );
  }
  return "";
});

const saveResource = createResource({
  url: "frappe.client.set_value",
  makeParams: () => ({
    doctype: "HD Settings",
    name: "HD Settings",
    fieldname: {
      enable_email_drafts: form.value.enabled ? 1 : 0,
      email_draft_autosave: form.value.autosave ? 1 : 0,
      email_draft_autosave_seconds: form.value.autosaveSeconds,
      email_draft_retention_days: Number(form.value.retentionDays) || 0,
      email_draft_expiry_warning_days: Number(form.value.warningDays) || 0,
      email_draft_notify_roles: form.value.notifyRoles.map((role) => ({
        role,
      })),
      email_draft_notify_users: form.value.notifyUsers.map((user) => ({
        user,
      })),
    },
  }),
  onSuccess(data: Record<string, any>) {
    applyData(data);
    toast.success(__("Settings updated"));
  },
  onError: (error: unknown) => getErrorMessage(error, true),
});

const isDirty = computed(
  () => loaded.value && JSON.stringify(form.value) !== initial.value
);

// Blocks outside clicks and warns on tab change while changes are unsaved.
watch(isDirty, (dirty) => (disableSettingModalOutsideClick.value = dirty));
onBeforeUnmount(() => (disableSettingModalOutsideClick.value = false));

function save() {
  if (warningError.value) {
    toast.error(warningError.value);
    return;
  }
  saveResource.submit();
}

// the dry run of the retention job (System Manager): what it would delete or warn about now
const preview = createResource({
  url: "helpdesk.api.email_draft.preview_cleanup",
  onError: (error: unknown) => getErrorMessage(error, true),
});
const previewText = computed(() => {
  const plan = preview.data;
  if (!plan) return "";
  const toDelete = (plan.to_delete || []).length;
  const warned = (plan.warned || []).length;
  if (!toDelete && !warned)
    return __("Nothing would be deleted or warned about.");
  return __("Would delete {0} and warn about {1}.", [toDelete, warned]);
});
</script>
