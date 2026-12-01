/// <reference types="vite/client" />

interface BootstrapPayload {
  token: string
  version?: string
  backend_pid?: number
  port?: number
}

interface Window {
  __AW_BOOTSTRAP__?: BootstrapPayload
}
