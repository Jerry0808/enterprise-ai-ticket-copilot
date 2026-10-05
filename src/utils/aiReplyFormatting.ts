// Compatibility for saved AI drafts; never apply to customer input or human edits.
export function normalizeAiReplyNewlines(reply: string): string {
  return reply.replace(/\\r\\n/g, '\n').replace(/\\n/g, '\n')
}
