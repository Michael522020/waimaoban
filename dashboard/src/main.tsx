/** 控制台入口。 */

import { StrictMode } from "react"
import { createRoot } from "react-dom/client"

import { App } from "./App"
import "antd/dist/reset.css"
import "./styles.css"

const root = document.getElementById("root")
if (!root) {
  throw new Error("页面根节点不存在")
}

createRoot(root).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
