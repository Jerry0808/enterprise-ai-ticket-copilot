export interface AiPipelineState {
  stage: 'analysis' | 'knowledge' | 'reply'
  status: 'processing' | 'error'
  message: string
  retryAllowed?: boolean
}
