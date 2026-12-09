<template>
  <TabList ref="listRef" size="md" v-bind="$attrs">
    <!-- every tab is rendered so its width can be measured; one that does not fit sits invisible
         and out of the flow (it is in the "..." menu instead) -->
    <TabTrigger
      v-for="(tab, index) in tabs"
      :key="tab.value"
      :value="tab.value"
      :label="tab.label"
      :icon-left="tab.iconLeft"
      data-overflow-tab
      :aria-hidden="visibleSet.has(index) ? undefined : true"
      :class="
        visibleSet.has(index)
          ? ''
          : 'pointer-events-none invisible absolute left-0 top-0'
      "
    />
    <Dropdown
      v-if="overflowOptions.length"
      :options="overflowOptions"
      align="end"
    >
      <Button
        variant="ghost"
        class="shrink-0"
        :icon="LucideMoreHorizontal"
        :tooltip="__('More tabs')"
        :aria-label="__('More tabs')"
      />
    </Dropdown>
  </TabList>
</template>

<script setup lang="ts">
// The tab row of the ticket page (phone and desktop). Tabs that do not fit the width go to a "..."
// menu (the selected one always stays in the row), so no tab is cut off or hidden behind a scroll bar.
// Lives inside a frappe-ui <Tabs> root, like the TabList it replaces; selecting a menu entry emits
// `select` with the tab value (the parent switches the tab the same way as for a click on a trigger).
import { __ } from "@/translation";
import { planTabOverflow } from "@/composables/tabOverflow";
import { useResizeObserver } from "@vueuse/core";
import { Button, Dropdown, TabList, TabTrigger } from "frappe-ui";
import { computed, nextTick, onMounted, ref, watch } from "vue";
import LucideMoreHorizontal from "~icons/lucide/more-horizontal";

defineOptions({ inheritAttrs: false });

type OverflowTab = { value: string; label: string; iconLeft?: any };

const props = defineProps<{ tabs: OverflowTab[]; modelValue: string }>();
const emit = defineEmits<{ (e: "select", value: string): void }>();

const MORE_BUTTON_WIDTH = 28;

const listRef = ref<{ $el: HTMLElement } | null>(null);
const plan = ref<{ visible: number[] | null; overflow: number[] }>({
  visible: null,
  overflow: [],
});

const visibleSet = computed(
  () => new Set(plan.value.visible ?? props.tabs.map((_, index) => index))
);
const overflowOptions = computed(() =>
  plan.value.overflow
    .map((index) => props.tabs[index])
    .filter(Boolean)
    .map((tab) => ({
      label: tab.label,
      icon: tab.iconLeft,
      onClick: () => emit("select", tab.value),
    }))
);

function measure() {
  const bar = listRef.value?.$el;
  if (!bar) return;
  const style = getComputedStyle(bar);
  const available =
    bar.clientWidth -
    parseFloat(style.paddingLeft || "0") -
    parseFloat(style.paddingRight || "0");
  const gap = parseFloat(style.columnGap || "0") || 0;
  // an absolutely placed (hidden) tab keeps its natural width, so the widths stay stable
  const widths = Array.from(
    bar.querySelectorAll<HTMLElement>("[data-overflow-tab]")
  ).map((el) => el.offsetWidth);
  if (widths.length !== props.tabs.length || widths.some((w) => !w)) return;
  const activeIndex = props.tabs.findIndex(
    (tab) => tab.value === props.modelValue
  );
  const next = planTabOverflow(widths, {
    available,
    gap,
    moreWidth: MORE_BUTTON_WIDTH,
    activeIndex,
  });
  if (
    next.visible.join() !== (plan.value.visible || []).join() ||
    next.overflow.join() !== plan.value.overflow.join()
  ) {
    plan.value = next;
  }
}

useResizeObserver(
  () => listRef.value?.$el,
  () => measure()
);
watch(
  () => [
    props.tabs.map((tab) => tab.value + tab.label).join("|"),
    props.modelValue,
  ],
  () => nextTick(measure),
  { flush: "post" }
);
onMounted(() => {
  measure();
  // web fonts change the widths after the first paint
  document.fonts?.ready?.then(measure);
});
</script>
