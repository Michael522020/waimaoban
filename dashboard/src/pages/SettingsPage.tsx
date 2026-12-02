/** 账号信息，以及 MCP 服务的登记、测试和专家绑定。 */

import { App, Button, Card, Descriptions, Empty, Form, Input, Modal, Select, Space, Switch, Table, Typography } from "antd"
import { useEffect, useState } from "react"

import { ApiError, api } from "../api"
import { useAuth } from "../auth"
import { formatTime, mcpStatus, roleLabel } from "../labels"
import type { Expert, McpServerInfo } from "../types"

interface McpValues {
  name?: string
  transport?: string
  command?: string
  args_text?: string
  url?: string
  credential?: string
  require_approval?: boolean
  expert_ids?: string[]
}

export function SettingsPage() {
  const { message, modal } = App.useApp()
  const { account } = useAuth()
  const [servers, setServers] = useState<McpServerInfo[]>([])
  const [experts, setExperts] = useState<Expert[]>([])
  const [error, setError] = useState("")
  const [open, setOpen] = useState(false)
  const [form] = Form.useForm<McpValues>()
  const transport = Form.useWatch("transport", form)

  async function reload(): Promise<void> {
    const [serverBody, expertBody] = await Promise.all([
      api<{ servers: McpServerInfo[] }>("/api/mcp"),
      api<{ experts: Expert[] }>("/api/experts"),
    ])
    setServers(serverBody.servers)
    setExperts(expertBody.experts)
    setError("")
  }

  useEffect(() => {
    void reload().catch((caught: unknown) => {
      setError(caught instanceof ApiError ? caught.message : "MCP 服务加载失败")
    })
  }, [])

  async function createServer(values: McpValues): Promise<void> {
    try {
      await api<McpServerInfo>("/api/mcp", {
        method: "POST",
        body: JSON.stringify({
          name: values.name?.trim() ?? "",
          transport: values.transport ?? "stdio",
          command: values.command?.trim() ?? "",
          args: splitArgs(values.args_text ?? ""),
          url: values.url?.trim() ?? "",
          credential: values.credential ?? "",
          require_approval: Boolean(values.require_approval),
          expert_ids: values.expert_ids ?? [],
        }),
      })
      message.success("MCP 服务已登记")
      setOpen(false)
      form.resetFields()
      await reload()
    } catch (caught) {
      message.error(caught instanceof ApiError ? caught.message : "登记失败")
    }
  }

  async function toggle(server: McpServerInfo, enabled: boolean): Promise<void> {
    try {
      await api(`/api/mcp/${server.id}`, { method: "PATCH", body: JSON.stringify({ enabled }) })
      message.success(enabled ? "MCP 服务已启用" : "MCP 服务已停用")
      await reload()
    } catch (caught) {
      message.error(caught instanceof ApiError ? caught.message : "更新失败")
    }
  }

  async function testServer(server: McpServerInfo): Promise<void> {
    try {
      const body = await api<{ tools: { name: string; description: string }[] }>(`/api/mcp/${server.id}/test`, {
        method: "POST",
      })
      const names = body.tools.map((item) => item.name).join("、")
      message.success(names ? `已发现工具：${names}` : "已连接，没有发现工具")
      await reload()
    } catch (caught) {
      message.error(caught instanceof ApiError ? caught.message : "连接测试失败")
    }
  }

  function remove(server: McpServerInfo): void {
    modal.confirm({
      title: "删除 MCP 服务",
      content: `将删除「${server.name}」，已绑定的专家不再调用它的工具。`,
      okText: "删除",
      cancelText: "取消",
      okButtonProps: { danger: true },
      onOk: async () => {
        await api(`/api/mcp/${server.id}`, { method: "DELETE" })
        message.success("MCP 服务已删除")
        await reload()
      },
    })
  }

  return (
    <Space direction="vertical" size="middle" style={{ width: "100%" }}>
      <Card title="设置">
        <Descriptions column={1} title="当前账号">
          <Descriptions.Item label="用户名">{account?.username}</Descriptions.Item>
          <Descriptions.Item label="角色">{account ? roleLabel(account.role) : ""}</Descriptions.Item>
          <Descriptions.Item label="创建时间">
            {account ? formatTime(account.created_at) : ""}
          </Descriptions.Item>
        </Descriptions>
      </Card>
      <Card
        title="MCP 服务"
        extra={
          <Button type="primary" aria-label="登记 MCP 服务" onClick={() => setOpen(true)}>
            登记服务
          </Button>
        }
      >
        {error ? <Typography.Paragraph type="danger">{error}</Typography.Paragraph> : null}
        {servers.length === 0 && !error ? <Empty description="还没有登记 MCP 服务" /> : null}
        {servers.length > 0 ? (
          <Table
            rowKey="id"
            dataSource={servers}
            pagination={false}
            columns={[
              { title: "名称", dataIndex: "name" },
              {
                title: "传输",
                dataIndex: "transport",
                render: (value: string) => (value === "http" ? "HTTP" : "stdio"),
              },
              { title: "状态", dataIndex: "status", render: (value: string) => mcpStatus(value) },
              {
                title: "工具",
                dataIndex: "tools",
                render: (tools: McpServerInfo["tools"]) =>
                  tools.length > 0 ? tools.map((item) => item.name).join("、") : "—",
              },
              {
                title: "启用",
                dataIndex: "enabled",
                render: (_value: boolean, server: McpServerInfo) => (
                  <Switch
                    aria-label={`${server.name}启用开关`}
                    checked={server.enabled}
                    onChange={(checked) => void toggle(server, checked)}
                  />
                ),
              },
              {
                title: "操作",
                render: (_value: unknown, server: McpServerInfo) => (
                  <Space>
                    <Button aria-label={`测试${server.name}`} onClick={() => void testServer(server)}>
                      测试
                    </Button>
                    <Button danger aria-label={`删除${server.name}`} onClick={() => remove(server)}>
                      删除
                    </Button>
                  </Space>
                ),
              },
            ]}
          />
        ) : null}
        <Typography.Paragraph type="secondary" style={{ marginTop: 16 }}>
          其余系统设置仍在建设中。
        </Typography.Paragraph>
      </Card>
      <Modal
        title="登记 MCP 服务"
        open={open}
        onCancel={() => setOpen(false)}
        onOk={() => form.submit()}
        okText="登记"
        cancelText="取消"
        destroyOnClose
      >
        <Form
          form={form}
          layout="vertical"
          initialValues={{ transport: "stdio" }}
          onFinish={(values) => void createServer(values)}
        >
          <Form.Item label="名称" name="name" rules={[{ required: true, message: "请填写 MCP 服务名称" }]}>
            <Input aria-label="MCP 服务名称" maxLength={40} placeholder="例如：回显服务" />
          </Form.Item>
          <Form.Item label="传输方式" name="transport">
            <Select
              aria-label="传输方式"
              options={[
                { value: "stdio", label: "stdio（本地命令）" },
                { value: "http", label: "HTTP" },
              ]}
            />
          </Form.Item>
          {transport !== "http" ? (
            <>
              <Form.Item label="启动命令" name="command" rules={[{ required: true, message: "请填写启动命令" }]}>
                <Input aria-label="启动命令" placeholder="可执行文件路径" />
              </Form.Item>
              <Form.Item label="参数" name="args_text">
                <Input.TextArea aria-label="启动参数" rows={3} placeholder="每行一个参数" />
              </Form.Item>
            </>
          ) : (
            <Form.Item label="服务地址" name="url" rules={[{ required: true, message: "请填写服务地址" }]}>
              <Input aria-label="服务地址" placeholder="https://example.com/mcp" />
            </Form.Item>
          )}
          <Form.Item label="凭证" name="credential">
            <Input.Password aria-label="MCP 凭证" placeholder="可选，只保存在本机" />
          </Form.Item>
          <Form.Item label="绑定专家" name="expert_ids">
            <Select
              aria-label="绑定专家"
              mode="multiple"
              allowClear
              placeholder="选择可以使用这些工具的专家"
              options={experts.map((item) => ({ value: item.id, label: item.name }))}
            />
          </Form.Item>
          <Form.Item label="调用前必须审批" name="require_approval" valuePropName="checked">
            <Switch aria-label="强制审批" />
          </Form.Item>
        </Form>
      </Modal>
    </Space>
  )
}

function splitArgs(value: string): string[] {
  return value
    .split(/\r?\n/)
    .map((item) => item.trim())
    .filter((item) => item.length > 0)
}
