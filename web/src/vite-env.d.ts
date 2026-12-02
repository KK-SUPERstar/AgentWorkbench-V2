/// <reference types="vite/client" />

interface BootstrapPayload {
  token: string
  version?: string
  mode?: string
  backend_pid?: number
  port?: number
}

interface Window {
  __AW_BOOTSTRAP__?: BootstrapPayload
}
