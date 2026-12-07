<template>
  <div v-if="normalActions.length" class="flex gap-2">
    <!-- onClick rides along in `action`; binding it twice would run it twice -->
    <Button
      v-for="action in normalActions"
      :key="action.label"
      :label="action.label"
      v-bind="action"
      :icon-left="customActionIconLeft(action)"
    >
      <template v-if="action.icon" #prefix>
        <Icon :icon="action.icon" class="h-4 w-4" />
      </template>
    </Button>
  </div>
  <div v-if="groupedWithLabelActions.length">
    <div v-for="g in groupedWithLabelActions" :key="g.label">
      <Dropdown v-slot="{ open }" :options="g.action">
        <Button
          :label="g.label"
          :icon-left="
            resolveButtonIcon(g.icon, g.label, GROUP_BUTTON_FALLBACK_ICON)
          "
        >
          <template #suffix>
            <component
              :is="open ? LucideChevronUp : LucideChevronDown"
              class="h-4"
            />
          </template>
        </Button>
      </Dropdown>
    </div>
  </div>
  <Dropdown v-if="groupedActions.length" :options="groupedActions">
    <Button icon="lucide-more-horizontal" variant="ghost" />
  </Dropdown>
</template>

<script setup>
import LucideChevronUp from "~icons/lucide/chevron-up";
import LucideChevronDown from "~icons/lucide/chevron-down";
import Icon from "@/components/Icon.vue";
import {
  customActionIconLeft,
  resolveButtonIcon,
  GROUP_BUTTON_FALLBACK_ICON,
} from "@/buttonIcons";
import { Dropdown } from "frappe-ui";
import { computed } from "vue";

const props = defineProps({
  actions: {
    type: Object,
    required: true,
  },
});

const normalActions = computed(() => {
  return props.actions.filter((action) => !action.group);
});

const groupedWithLabelActions = computed(() => {
  let _actions = [];

  props.actions
    .filter((action) => action.buttonLabel && action.group)
    .forEach((action) => {
      let groupIndex = _actions.findIndex(
        (a) => a.label === action.buttonLabel
      );
      if (groupIndex > -1) {
        _actions[groupIndex].action.push(action);
        if (!_actions[groupIndex].icon) {
          _actions[groupIndex].icon = action.buttonIcon;
        }
      } else {
        _actions.push({
          label: action.buttonLabel,
          icon: action.buttonIcon,
          action: [action],
        });
      }
    });
  return _actions;
});

const groupedActions = computed(() => {
  let _actions = [];
  _actions = _actions.concat(
    props.actions.filter((action) => action.group && !action.buttonLabel)
  );
  return _actions;
});
</script>
