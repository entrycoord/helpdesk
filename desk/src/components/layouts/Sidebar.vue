<template>
  <AppSidebar :profile-settings="profileSettings" :user-settings="userSettings">
    <template #footer="{ isCollapsed }">
      <div class="flex flex-col gap-2" :class="isCollapsed && 'items-center'">
        <NoticeStack :is-sidebar-collapsed="isCollapsed">
          <CustomerPortalPermissionBanner
            v-if="isBannerVisible('customer_portal_permission')"
            key="customer_portal_permission"
            :isSidebarCollapsed="isCollapsed"
          />
          <TicketFieldPermissionBanner
            v-if="isBannerVisible('ticket_field_permission')"
            key="ticket_field_permission"
            :isSidebarCollapsed="isCollapsed"
          />
          <TicketSourceBanner
            v-if="isBannerVisible('ticket_source')"
            key="ticket_source"
            :isSidebarCollapsed="isCollapsed"
          />
        </NoticeStack>
      </div>
    </template>
  </AppSidebar>

  <SettingsModal v-model="showSettingsModal" />
  <AvailabilityDialog v-model:open="showAvailabilityDialog" start-custom />
  <ShortcutsModal v-model="showShortcutsModal" />
</template>

<script setup lang="ts">
import CustomerPortalPermissionBanner from "@/components/banners/CustomerPortalPermissionBanner.vue";
import TicketFieldPermissionBanner from "@/components/banners/TicketFieldPermissionBanner.vue";
import TicketSourceBanner from "@/components/banners/TicketSourceBanner.vue";
import AvailabilityDialog from "@/components/AvailabilityDialog.vue";
import ShortcutsModal from "@/components/modals/ShortcutsModal.vue";
import SettingsModal from "@/components/Settings/SettingsModal.vue";
import { useApps } from "@/composables/useApps";
import { useAvailabilityMenu } from "@/composables/availabilityMenu";
import { useBanners } from "@/composables/useBanners";
import { useHelpUrl } from "@/composables/useHelpUrl";
import { useAuthStore } from "@/stores/auth";
import { CUSTOMER_PORTAL_ROOT } from "@/utils";
import { HelpIcon } from "frappe-ui/icons";
import { computed, h, onMounted, ref } from "vue";
import { useThemeMenuItem } from "@helpdesk/shared/themeMenu";
import { useRouter } from "vue-router";
import AppSidebar from "./AppSidebar.vue";
import NoticeStack from "./NoticeStack.vue";
import { showShortcutsModal } from "./layoutSettings";

import { useShortcut } from "@helpdesk/shared/shortcuts";
import { __ } from "@/translation";
import LucideKeyboard from "~icons/lucide/keyboard";
import {
  setActiveSettingsTab,
  showSettingsModal,
} from "../Settings/settingsModal";

const router = useRouter();
const authStore = useAuthStore();
const { isVisible: isBannerVisible } = useBanners();
const { helpUrl, hasHelp } = useHelpUrl();

const { appsMenuOption } = useApps();
const themeMenuItem = useThemeMenuItem();
const showAvailabilityDialog = ref(false);
const { availabilityMenuItem } = useAvailabilityMenu(
  () => (showAvailabilityDialog.value = true)
);

// no vendor help links: the docs entry exists only with a configured help URL
const helpMenuOption = computed(() => ({
  label: __("Help"),
  icon: HelpIcon,
  submenu: [
    {
      label: __("Docs"),
      icon: "lucide-book-open",
      onClick: () => window.open(helpUrl.value),
    },
  ],
}));

const profileSettings = computed(() => [
  {
    group: __("App"),
    hideLabel: true,
    options: [
      appsMenuOption.value,
      {
        label: __("Customer portal"),
        icon: "lucide-users",
        onClick: () => window.open(CUSTOMER_PORTAL_ROOT),
      },
      {
        label: __("Shortcuts"),
        icon: h(LucideKeyboard),
        onClick: () => (showShortcutsModal.value = true),
      },
      {
        label: __("Settings"),
        icon: "lucide-settings",
        onClick: () => (showSettingsModal.value = true),
      },
    ],
  },
  ...(hasHelp.value
    ? [{ group: __("Help"), hideLabel: true, options: [helpMenuOption.value] }]
    : []),
]);

const userSettings = computed(() => [
  {
    label: __("My settings"),
    icon: "lucide-circle-user",
    onClick: () => {
      setActiveSettingsTab("Profile");
      showSettingsModal.value = true;
    },
  },
  ...(authStore.hasAgentRecord ? [availabilityMenuItem.value] : []),
  themeMenuItem.value,
]);

onMounted(() => {
  useShortcut({ key: ",", meta: true }, () => {
    showSettingsModal.value = !showSettingsModal.value;
  });
  // back from provider sign-in: the Email Accounts panel reads ?email_oauth itself
  if (router.currentRoute.value.query.email_oauth) {
    setActiveSettingsTab("Email Accounts");
    showSettingsModal.value = true;
  }
});
</script>
