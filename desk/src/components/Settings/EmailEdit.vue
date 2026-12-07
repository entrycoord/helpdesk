<template>
  <SettingsLayoutBase
    :title="__('Edit Email')"
    :description="__('Edit your email account')"
  >
    <template #content>
      <div class="flex h-full flex-col gap-4">
        <div class="overflow-y-auto flex flex-col gap-4 p-0.5">
          <div class="w-fit">
            <EmailProviderIcon
              :logo="emailIcon[state.service || accountData.service]"
              :service-name="state.service || accountData.service"
            />
          </div>
          <!-- banner for setting up email account -->
          <div
            v-if="helpUrl || deskEditUrl"
            class="flex items-center gap-2 rounded-5 p-2 ring-1 ring-outline-elevation-2"
          >
            <CircleAlert
              class="h-6 w-5 w-min-5 w-max-5 min-h-5 max-w-5 text-ink-blue-5"
            />
            <div class="text-wrap text-xs text-ink-gray-7 flex flex-col gap-1">
              <span v-if="helpUrl">
                {{ info.description }}
                <a
                  :href="helpUrl"
                  target="_blank"
                  class="text-ink-blue-5 underline"
                  >{{ __("here") }}</a
                >.
              </span>
              <span v-if="deskEditUrl" class="flex items-center gap-1">
                <a
                  :href="deskEditUrl"
                  target="_blank"
                  class="text-ink-blue-5 underline"
                >
                  {{ __("Open in Desk") }}
                </a>
              </span>
            </div>
          </div>
          <!-- fields -->
          <div class="flex flex-col gap-4">
            <div class="grid grid-cols-1 gap-4">
              <div
                v-for="field in fields"
                :key="field.name"
                class="flex flex-col gap-1"
              >
                <div v-if="field.name === 'domain'" class="flex flex-col gap-2">
                  <Link
                    v-model="customState.domain"
                    :label="field.label"
                    :placeholder="field.placeholder"
                    doctype="Email Domain"
                    :onCreate="handleCreateDomainClick"
                  />
                  <div v-if="customState.domain" class="flex gap-2">
                    <Button
                      icon-left="lucide-pencil"
                      size="sm"
                      variant="subtle"
                      theme="gray"
                      :label="__('Edit Domain')"
                      @click="handleEditDomainClick"
                    />
                  </div>
                </div>
                <FormControl
                  v-else
                  v-model="state[field.name]"
                  :label="field.label"
                  :name="field.name"
                  :type="field.type"
                  :placeholder="field.placeholder"
                />
              </div>
            </div>
            <div
              v-if="isCustomProvider"
              class="grid grid-cols-1 md:grid-cols-2 gap-4"
            >
              <div class="flex flex-col gap-4">
                <div
                  v-for="field in customIncomingFields"
                  :key="field.name"
                  class="flex flex-col gap-1"
                >
                  <FormControl
                    v-model="customState[field.name]"
                    :label="field.label"
                    :name="field.name"
                    :type="field.type"
                    :placeholder="field.placeholder"
                  />
                </div>
              </div>
              <div class="flex flex-col gap-4">
                <div
                  v-for="field in customOutgoingFields"
                  :key="field.name"
                  class="flex flex-col gap-1"
                >
                  <FormControl
                    v-model="customState[field.name]"
                    :label="field.label"
                    :name="field.name"
                    :type="field.type"
                    :placeholder="field.placeholder"
                  />
                </div>
              </div>
            </div>
            <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
              <div
                v-for="field in incomingOutgoingFields"
                :key="field.name"
                class="flex flex-col gap-1"
              >
                <FormControl
                  v-model="state[field.name]"
                  :label="field.label"
                  :name="field.name"
                  :type="field.type"
                />
                <p class="text-p-sm text-ink-gray-4">{{ field.description }}</p>
              </div>
            </div>
            <div class="flex flex-col gap-2" data-testid="email-signature">
              <FormControl
                v-model="state.add_signature"
                type="checkbox"
                :label="__('Add signature')"
                name="add_signature"
              />
              <p class="text-p-sm text-ink-gray-4">
                {{
                  __(
                    "If enabled, the signature below is added to emails sent from this account."
                  )
                }}
              </p>
              <span class="text-p-sm text-ink-gray-6">{{
                __("Signature")
              }}</span>
              <CompactEditor
                v-model="state.signature"
                :placeholder="__('Write the signature of this account here.')"
              />
            </div>
            <ErrorMessage v-if="error" class="ms-1" :message="error" />
          </div>
        </div>

        <!-- action buttons -->
        <div class="mt-auto flex justify-between -mb-8">
          <Button
            icon-left="lucide-arrow-left"
            :label="__('Back')"
            theme="gray"
            variant="outline"
            :disabled="loading"
            @click="emit('update:step', 'email-list')"
          />
          <div class="flex gap-2">
            <Button
              icon-left="lucide-check"
              v-if="hasChanges"
              :label="__('Update Account')"
              variant="solid"
              @click="updateAccount"
              :loading="loading"
            />
            <Button
              icon-left="lucide-inbox"
              v-if="accountData.enable_incoming"
              :label="__('Pull Emails')"
              variant="subtle"
              @click="pullEmails"
              :loading="loadingPull"
              :disabled="loading"
            />
          </div>
        </div>
      </div>
    </template>
  </SettingsLayoutBase>
</template>

<script setup lang="ts">
import { EmailAccount, EmailStep } from "@/types";
import { useStorage } from "@vueuse/core";
import { call, toast } from "frappe-ui";
import { computed, h, reactive, ref, watch } from "vue";
import CircleAlert from "~icons/lucide/circle-alert";
import EmailProviderIcon from "./EmailProviderIcon.vue";
import { Link } from "@/components";
import CompactEditor from "@/components/CompactEditor.vue";
import {
  emailIcon,
  getCustomIncomingFields,
  getCustomOutgoingFields,
  getCustomProviderTopFields,
  getFrappeMailFields,
  getIncomingOutgoingFields,
  getPopularProviderFields,
  getServices,
  validateInputs,
} from "./emailConfig";
import { __ } from "@/translation";
import { useHelpUrl } from "@/composables/useHelpUrl";

// emailConfig builds its labels lazily so that `__()` runs after the
// translation dictionary has loaded
const customIncomingFields = computed(() => getCustomIncomingFields());
const customOutgoingFields = computed(() => getCustomOutgoingFields());
const customProviderTopFields = computed(() => getCustomProviderTopFields());
const frappeMailFields = computed(() => getFrappeMailFields());
const incomingOutgoingFields = computed(() => getIncomingOutgoingFields());
const popularProviderFields = computed(() => getPopularProviderFields());
// An existing "Frappe Mail" account still has to be editable, so its tile is
// part of this list although it is no longer offered when adding an account.
const services = computed(() => getServices({ includeLegacy: true }));
const { helpUrl } = useHelpUrl();
import SettingsLayoutBase from "@/components/layouts/SettingsLayoutBase.vue";

interface EmailAccountBaseState {
  email_account_name: string;
  service: string;
  email_id: string;
  enable_incoming: boolean;
  enable_outgoing: boolean;
  default_outgoing: boolean;
  default_incoming: boolean;
  add_signature: boolean;
  signature: string;
}

interface EmailAccountProviderAuthState extends EmailAccountBaseState {
  api_key?: string | null;
  api_secret?: string | null;
  password?: string | null;
  frappe_mail_site?: string;
}

type CustomEmailAccountState = {
  [key: string]: string | number | boolean | undefined;
  domain?: string;
  email_server?: string;
  smtp_server?: string;
  incoming_port?: string | number;
  smtp_port?: string | number;
  use_ssl?: boolean | number;
  use_starttls?: boolean | number;
  use_tls?: boolean | number;
  use_ssl_for_outgoing?: boolean | number;
  validate_ssl_certificate?: boolean | number;
  validate_ssl_certificate_for_outgoing?: boolean | number;
  attachment_limit?: string | number;
  append_emails_to_sent_folder?: boolean | number;
  sent_folder_name?: string;
};

interface P {
  accountData: EmailAccount;
}

interface E {
  (event: "update:step", step: EmailStep): void;
}

const props = withDefaults(defineProps<P>(), {
  accountData: null,
});

const emit = defineEmits<E>();

const getInitialState = (): EmailAccountProviderAuthState => ({
  email_account_name: props.accountData.email_account_name || "",
  service: props.accountData.service || "",
  email_id: props.accountData.email_id || "",
  api_key: props.accountData?.api_key || null,
  api_secret: props.accountData?.api_secret || null,
  password: props.accountData?.password || null,
  frappe_mail_site: props.accountData?.frappe_mail_site || "",
  enable_incoming: props.accountData.enable_incoming || false,
  enable_outgoing: props.accountData.enable_outgoing || false,
  default_outgoing: props.accountData.default_outgoing || false,
  default_incoming: props.accountData.default_incoming || false,
  add_signature: Boolean(props.accountData.add_signature),
  signature: props.accountData.signature || "",
});

const state = reactive<EmailAccountProviderAuthState>(getInitialState());

const getInitialCustomState = (): CustomEmailAccountState => ({
  domain: props.accountData?.domain || "",
  email_server: props.accountData?.email_server || "",
  smtp_server: props.accountData?.smtp_server || "",
  incoming_port: props.accountData?.incoming_port || "",
  smtp_port: props.accountData?.smtp_port || "",
  use_ssl: props.accountData?.use_ssl || false,
  use_starttls: props.accountData?.use_starttls || false,
  use_tls: props.accountData?.use_tls || false,
  use_ssl_for_outgoing: props.accountData?.use_ssl_for_outgoing || false,
  validate_ssl_certificate: props.accountData?.validate_ssl_certificate ?? true,
  validate_ssl_certificate_for_outgoing:
    props.accountData?.validate_ssl_certificate_for_outgoing ?? true,
  attachment_limit: (props.accountData as any)?.attachment_limit || "",
  append_emails_to_sent_folder:
    (props.accountData as any)?.append_emails_to_sent_folder || false,
  sent_folder_name: (props.accountData as any)?.sent_folder_name || "",
});

const customState = reactive<CustomEmailAccountState>(getInitialCustomState());

const info = {
  description: __("To know more about setting up email accounts, click"),
};

const deskEditUrl = computed(() => {
  const name = state.email_account_name || props.accountData.email_account_name;
  if (!name) return "";
  return `/desk/email-account/${encodeURIComponent(name)}`;
});

const currentServiceName = computed(
  () => state.service || props.accountData.service || ""
);

const serviceDef = computed(() => {
  const currentService = currentServiceName.value;
  return services.value.find((s) => s.name === currentService);
});

const isCustomProvider = computed(() => {
  const currentService = currentServiceName.value;
  if (currentService === "Custom") {
    return true;
  }
  if (currentService) {
    return false;
  }
  // Many existing custom accounts store service as blank; detect by server fields.
  return Boolean(
    customState.email_server ||
      customState.smtp_server ||
      props.accountData.email_server ||
      props.accountData.smtp_server
  );
});

const fields = computed(() => {
  if (isCustomProvider.value) {
    return customProviderTopFields.value;
  }
  if (!serviceDef.value) {
    return popularProviderFields.value;
  }
  if (serviceDef.value.name === "Frappe Mail") {
    return frappeMailFields.value;
  }
  return popularProviderFields.value;
});

const error = ref<string | undefined>();
const loading = ref(false);
const loadingPull = useStorage(
  `loading-emails-${state.email_account_name}`,
  false
);
async function updateAccount() {
  const validationState = { ...state, ...customState };
  const validationService = isCustomProvider.value
    ? "Custom"
    : currentServiceName.value;
  error.value = validateInputs(validationState, validationService, true);
  if (error.value) return;

  if (nameChanged.value) {
    try {
      loading.value = true;
      await callRenameDoc();
      succesHandler();
    } catch (err) {
      errorHandler();
    }
  }
  if (isDirty.value) {
    try {
      loading.value = true;
      await callSetValue(buildUpdatePayload());
      succesHandler();
    } catch (err) {
      errorHandler();
    }
  }
}

function buildUpdatePayload() {
  const commonPayload = {
    email_id: state.email_id,
    service: state.service,
    enable_incoming: state.enable_incoming,
    enable_outgoing: state.enable_outgoing,
    default_incoming: state.default_incoming,
    default_outgoing: state.default_outgoing,
    add_signature: state.add_signature,
    signature: state.signature,
  };

  if (currentServiceName.value === "Frappe Mail") {
    return {
      ...commonPayload,
      frappe_mail_site: state.frappe_mail_site,
      api_key: state.api_key,
      api_secret: state.api_secret,
    };
  }

  if (isCustomProvider.value) {
    return {
      ...commonPayload,
      password: state.password,
      ...customState,
    };
  }

  return {
    ...commonPayload,
    password: state.password,
  };
}

function pullEmails() {
  loadingPull.value = true;

  toast(__("Pulling emails, this may take a few minutes."), {
    icon: () => h(CircleAlert, { class: "text-ink-blue-5" }),
  });

  call("frappe.email.doctype.email_account.email_account.pull_emails", {
    email_account: state.email_account_name,
  })
    .then(() => {
      localStorage.removeItem(`loading-emails-${state.email_account_name}`);
      loadingPull.value = null;
      toast.success(__("Emails pulled successfully"));
    })
    .catch(() => {
      localStorage.removeItem(`loading-emails-${state.email_account_name}`);
      loadingPull.value = null;
      error.value = __("Failed to pull emails");
    });
}

// Compare against the initial values rather than the account itself. The form
// normalises what the server sends (a 0 becomes false, a null becomes ""), so
// comparing straight to the account reported every custom account as changed.
// Renaming goes through a separate API, so it is tracked by nameChanged.
const isDirty = computed(() => {
  const initialState = getInitialState();
  const baseChanged = (
    Object.keys(initialState) as (keyof EmailAccountProviderAuthState)[]
  ).some(
    (field) =>
      field !== "email_account_name" && state[field] !== initialState[field]
  );
  if (baseChanged || !isCustomProvider.value) return baseChanged;

  const initialCustomState = getInitialCustomState();
  return (
    Object.keys(initialCustomState) as (keyof CustomEmailAccountState)[]
  ).some((field) => customState[field] !== initialCustomState[field]);
});

const nameChanged = computed(
  () => state.email_account_name !== getInitialState().email_account_name
);

const hasChanges = computed(() => nameChanged.value || isDirty.value);

async function callRenameDoc() {
  return call("frappe.client.rename_doc", {
    doctype: "Email Account",
    old_name: props.accountData.email_account_name,
    new_name: state.email_account_name,
  });
}

async function callSetValue(values: Record<string, any>) {
  const d = await call("frappe.client.set_value", {
    doctype: "Email Account",
    name: state.email_account_name,
    fieldname: values,
  });
  return d.name;
}

function succesHandler() {
  emit("update:step", "email-list");
  toast.success(__("Email account updated successfully"));
}

function errorHandler() {
  loading.value = false;
  error.value = __("Failed to update email account, Invalid credentials");
}

watch(
  () => props.accountData,
  (val) => {
    if (!val) return;
    if (val.email_id && state.email_id !== val.email_id) {
      state.email_id = val.email_id;
    }
    if (!customState.domain && val.domain) {
      customState.domain = val.domain;
    }
  },
  { deep: true, immediate: true }
);

watch(
  () => customState.domain,
  async (val) => {
    if (!isCustomProvider.value) return;
    if (!val) return;
    try {
      const doc = await call("frappe.client.get", {
        doctype: "Email Domain",
        name: val,
      });
      syncAccountFieldsFromDomain(doc);
    } catch (err) {
      console.warn("Failed to load Email Domain", err);
    }
  }
);

function syncAccountFieldsFromDomain(payload: Record<string, any>) {
  customState.email_server = payload.email_server ?? customState.email_server;
  customState.smtp_server = payload.smtp_server ?? customState.smtp_server;
  customState.incoming_port =
    payload.incoming_port ?? customState.incoming_port;
  customState.smtp_port = payload.smtp_port ?? customState.smtp_port;
  customState.use_ssl = Boolean(payload.use_ssl ?? customState.use_ssl);
  customState.use_starttls = Boolean(
    payload.use_starttls ?? customState.use_starttls
  );
  customState.use_tls = Boolean(payload.use_tls ?? customState.use_tls);
  customState.use_ssl_for_outgoing = Boolean(
    payload.use_ssl_for_outgoing ?? customState.use_ssl_for_outgoing
  );
  customState.validate_ssl_certificate = Boolean(
    payload.validate_ssl_certificate ?? customState.validate_ssl_certificate
  );
  customState.validate_ssl_certificate_for_outgoing = Boolean(
    payload.validate_ssl_certificate_for_outgoing ??
      customState.validate_ssl_certificate_for_outgoing
  );
  customState.append_emails_to_sent_folder = Boolean(
    payload.append_emails_to_sent_folder ??
      customState.append_emails_to_sent_folder
  );
  customState.sent_folder_name =
    payload.sent_folder_name || customState.sent_folder_name;
  customState.attachment_limit =
    payload.attachment_limit || customState.attachment_limit;
}

function handleCreateDomainClick(value: any, close?: () => void) {
  close?.();
  window.open(
    "/desk/email-domain/new-email-domain",
    "_blank",
    "noopener,noreferrer"
  );
}

function handleEditDomainClick() {
  if (!customState.domain) return;
  window.open(
    `/desk/email-domain/${encodeURIComponent(customState.domain)}`,
    "_blank",
    "noopener,noreferrer"
  );
}
</script>
