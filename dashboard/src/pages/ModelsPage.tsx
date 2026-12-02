/** 登记模型、连通测试和用量。密钥只在输入时出现，列表里不回显。支持编辑与删除（被引用时后端拦截）。 */

import { App, Button, Card, Form, Input, Modal, Popconfirm, Select, Space, Statistic, Table, Tag } from "antd"
import { useEffect, useState } from "react"

import { ApiError, api } from "../api"
import { providerLabel } from "../labels"
import type { ModelInfo, UsageInfo } from "../types"

interface ModelForm {
  provider: string
  base_url?: string
  api_key?: string
  model_name: string
}

export function ModelsPage() {
  const { message } = App.useApp()
  const [models, setModels] = useState<ModelInfo[]>([])
  const [usage, setUsage] = useState<UsageInfo | null>(null)
  const [open, setOpen] = useState(false)
  const [editing, setEditing] = useState<ModelInfo | null>(null)
  const [form] = Form.useForm<ModelForm>()
  const provider = Form.useWatch("provider", form)

  async function reload(): Promise<void> {
    const [listed, used] = await Promise.all([
      api<{ models: ModelInfo[] }>("/api/models"),
      api<UsageInfo>("/api/models/usage"),
    ])
    setModels(listed.models)
    setUsage(used)
  }

  useEffect(() => {
    void reload().catch((error: unknown) => {
      message.error(error instanceof ApiError ? error.message : "模型加载失败")
    })
  }, [])

  function openCreate(): void {
    setEditing(null)
    form.resetFields()
    form.setFieldValue("provider", "openai_compatible")
    setOpen(true)
  }

  function openEdit(model: ModelInfo): void {
    setEditing(model)
    form.setFieldsValue({
      provider: model.provider,
      base_url: model.base_url,
      model_name: model.model_name,
      api_key: "",
    })
    setOpen(true)
  }

  async function save(values: ModelForm): Promise<void> {
    const payload = JSON.stringify({
      provider: values.provider,
      base_url: values.base_url?.trim() ?? "",
      api_key: values.api_key?.trim() ?? "",
      model_name: values.model_name.trim(),
    })
    try {
      if (editing) {
        await api(`/api/models/${editing.id}`, { method: "PUT", body: payload })
        message.success("模型已更新")
      } else {
        await api("/api/models", { method: "POST", body: payload })
        message.success("模型已登记")
      }
      setOpen(false)
      setEditing(null)
      form.resetFields()
      await reload()
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : editing ? "更新失败" : "登记失败")
    }
  }

  async function removeModel(model: ModelInfo): Promise<void> {
    try {
      await api(`/api/models/${model.id}`, { method: "DELETE" })
      message.success("模型已删除")
      await reload()
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : "删除失败")
    }
  }

  async function testModel(model: ModelInfo): Promise<void> {
    try {
      const result = await api<{ text: string }>(`/api/models/${model.id}/test`, { method: "POST" })
      message.success(`连通成功：${result.text || "已收到回复"}`)
      await reload()
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : "连通测试失败")
    }
  }

  return (
    <Space direction="vertical" size={16} style={{ display: "flex" }}>
      <Card title="用量">
        <Space size={32}>
          <Statistic title="输入用量" value={usage?.input_tokens ?? 0} />
          <Statistic title="输出用量" value={usage?.output_tokens ?? 0} />
          <Statistic title="合计用量" value={usage?.total_tokens ?? 0} />
        </Space>
      </Card>
      <Card
        title="模型"
        extra={
          <Button type="primary" aria-label="登记模型" onClick={openCreate}>
            登记模型
          </Button>
        }
      >
        <Table
          rowKey="id"
          dataSource={models}
          pagination={false}
          locale={{ emptyText: "还没有登记模型" }}
          columns={[
            {
              title: "名称",
              dataIndex: "model_name",
              render: (value: string) => (
                <Space size={6}>
                  <span>{value}</span>
                  {value.toLowerCase().includes("embed") ? <Tag color="purple">向量</Tag> : null}
                </Space>
              ),
            },
            { title: "类型", dataIndex: "provider", render: (value: string) => providerLabel(value) },
            { title: "服务地址", dataIndex: "base_url" },
            {
              title: "密钥",
              dataIndex: "has_api_key",
              render: (hasKey: boolean) => (hasKey ? <Tag>已保存密钥</Tag> : <Tag>无密钥</Tag>),
            },
            {
              title: "操作",
              render: (_value, model: ModelInfo) => (
                <Space size={8}>
                  <Button aria-label={`测试 ${model.model_name}`} onClick={() => void testModel(model)}>
                    测试连通
                  </Button>
                  <Button
                    aria-label={`编辑 ${model.model_name}`}
                    onClick={() => {
                      openEdit(model)
                    }}
                  >
                    编辑
                  </Button>
                  <Popconfirm
                    title="删除模型"
                    description="删除后无法恢复，确定删除该模型？"
                    okText="删除"
                    cancelText="取消"
                    onConfirm={() => void removeModel(model)}
                  >
                    <Button danger aria-label={`删除 ${model.model_name}`}>
                      删除
                    </Button>
                  </Popconfirm>
                </Space>
              ),
            },
          ]}
        />
      </Card>
      <Modal
        title={editing ? "编辑模型" : "登记模型"}
        open={open}
        onCancel={() => {
          setOpen(false)
          setEditing(null)
        }}
        onOk={() => form.submit()}
        okText="保存"
        cancelText="取消"
      >
        <Form form={form} layout="vertical" onFinish={(values) => void save(values)}>
          <Form.Item label="类型" name="provider" rules={[{ required: true, message: "请选择模型类型" }]}>
            <Select
              aria-label="模型类型"
              options={[
                { value: "openai_compatible", label: "OpenAI 兼容" },
                { value: "ollama", label: "Ollama" },
              ]}
            />
          </Form.Item>
          <Form.Item
            label="服务地址"
            name="base_url"
            rules={provider === "ollama" ? [] : [{ required: true, whitespace: true, message: "请填写服务地址" }]}
          >
            <Input aria-label="服务地址" placeholder="例如 http://127.0.0.1:11434" />
          </Form.Item>
          <Form.Item
            label={editing && editing.has_api_key ? "密钥（留空保持不变）" : "密钥"}
            name="api_key"
            rules={provider === "ollama" ? [] : editing?.has_api_key ? [] : [{ required: true, whitespace: true, message: "请填写密钥" }]}
          >
            <Input.Password aria-label="模型密钥" placeholder="请输入密钥，保存后不再显示" autoComplete="new-password" />
          </Form.Item>
          <Form.Item label="模型名称" name="model_name" rules={[{ required: true, whitespace: true, message: "请填写模型名称" }]}>
            <Input aria-label="模型名称" placeholder="请输入模型名称；知识库向量化请用含 embed 的嵌入模型" />
          </Form.Item>
        </Form>
      </Modal>
    </Space>
  )
}
