<template>
  <div class="flex gap-5 w-full">
    <FormControl
      type="combobox"
      :label="__('Default ticket status')"
      :options="defaultStatusOptions"
      class="flex-1"
      v-model="slaData.default_ticket_status"
    />
    <FormControl
      type="combobox"
      :label="__('Ticket reopen status')"
      :options="reopenStatusOptions"
      class="flex-1"
      v-model="slaData.reopen_ticket_status"
    />
  </div>
</template>

<script setup lang="ts">
import { computed } from "vue";
import { slaData } from "@/stores/sla";
import { useTicketStatusStore } from "@/stores/ticketStatus";
import { __ } from "@/translation";
import { HDTicketStatus } from "@/types/doctypes";

const { statuses } = useTicketStatusStore();

function getOpenStatusOptions(currentStatus?: string) {
  return (
    statuses?.data
      ?.filter(
        (s: HDTicketStatus) =>
          (s.category === "Open" && s.enabled) ||
          (currentStatus && s.label_agent === currentStatus)
      )
      ?.map((s: HDTicketStatus) => ({
        label: __(s.label_agent),
        value: s.label_agent,
      })) || []
  );
}

const defaultStatusOptions = computed(() =>
  getOpenStatusOptions(slaData.value.default_ticket_status)
);

const reopenStatusOptions = computed(() =>
  getOpenStatusOptions(slaData.value.reopen_ticket_status)
);
</script>
