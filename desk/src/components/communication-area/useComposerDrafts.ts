import { isContentEmpty } from "@/utils";
import { useStorage } from "@vueuse/core";
import { computed, ref, watch } from "vue";

/**
 * The email, quoted reply and comment being written on a ticket. The comment is
 * kept in local storage here; the email and its quote are kept by the email
 * drafts (a user-scoped local copy, see `useComposerEmailDrafts`). The signature
 * is never part of the body: the server adds it when the reply is sent.
 */
export function useComposerDrafts(options: {
  ticketId: string;
  onTyping: () => void;
  onEmailCleared: () => void;
}) {
  const { ticketId, onTyping, onEmailCleared } = options;

  const emailBody = ref<string>("");
  const quotedContent = ref<string | null>(null);
  const commentBody = useStorage<string | null>(
    "commentBoxContent" + ticketId,
    null
  );

  const hasTypedEmail = computed(() => !isContentEmpty(emailBody.value));
  const hasEmailDraft = computed(
    () => hasTypedEmail.value || !!quotedContent.value
  );
  const hasCommentDraft = computed(() => !isContentEmpty(commentBody.value));

  watch(emailBody, (value, oldValue) => {
    if (value !== oldValue && hasTypedEmail.value) {
      onTyping();
    }
    if (!value) {
      onEmailCleared();
    }
  });

  watch(commentBody, (value, oldValue) => {
    if (value !== oldValue && value) {
      onTyping();
    }
  });

  return {
    emailBody,
    quotedContent,
    commentBody,
    hasTypedEmail,
    hasEmailDraft,
    hasCommentDraft,
  };
}
