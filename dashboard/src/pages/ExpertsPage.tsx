/** 专家列表、人设与 SOUL.md 编辑，以及长期记忆。 */

import { App, Button, Card, Form, Input, Modal, Select, Space, Table, Tag } from "antd"
import { useEffect, useState } from "react"

import { ApiError, api, apiText } from "../api"
import { useAuth } from "../auth"
import { expertStatus, formatTime, memoryKind } from "../labels"
import { personaCategories, readProduct } from "../product"
import type { Expert, MemoryItem, ModelInfo, Persona } from "../types"

interface ExpertForm {
  name: string
  persona: string
  model_id: string
  soul_md?: string
  mbti?: string
}

export function ExpertsPage() {
  const { message, modal } = App.useApp()
  const { account } = useAuth()
  const [experts, setExperts] = useState<Expert[]>([])
  const [personas, setPersonas] = useState<Persona[]>([])
  const [mbti, setMbti] = useState<string[]>([])
  const [models, setModels] = useState<ModelInfo[]>([])
  const [editing, setEditing] = useState<Expert | null>(null)
  const [open, setOpen] = useState(false)
  const [memoryExpert, setMemoryExpert] = useState<Expert | null>(null)
  const [memories, setMemories] = useState<MemoryItem[]>([])
  const [form] = Form.useForm<ExpertForm>()

  async function reload(): Promise<void> {
    const [expertBody, personaBody, modelBody] = await Promise.all([
      api<{ experts: Expert[] }>("/api/experts"),
      api<{ personas: Persona[]; mbti: string[] }>("/api/personas"),
      api<{ models: ModelInfo[] }>("/api/models"),
    ])
    setExperts(expertBody.experts)
    setPersonas(personaBody.personas)
    setMbti(personaBody.mbti)
    setModels(modelBody.models)
  }

  useEffect(() => {
    void reload().catch((error: unknown) => {
      message.error(error instanceof ApiError ? error.message : "专家加载失败")
    })
  }, [])

  function canEdit(expert: Expert): boolean {
    return account?.role === "admin" || expert.owned_by_me
  }

  function openCreate(): void {
    setEditing(null)
    form.resetFields()
    setOpen(true)
  }

  function openEdit(expert: Expert): void {
    setEditing(expert)
    form.setFieldsValue({
      name: expert.name,
      persona: expert.persona,
      model_id: expert.model_id ?? undefined,
      soul_md: expert.soul_md,
    })
    setOpen(true)
  }

  async function save(values: ExpertForm): Promise<void> {
    const payload: Record<string, string> = {
      name: values.name.trim(),
      persona: values.persona,
      model_id: values.model_id,
    }
    if (values.soul_md?.trim()) {
      payload.soul_md = values.soul_md
    }
    if (!editing && values.mbti) {
      payload.mbti = values.mbti
    }
    try {
      if (editing) {
        await api(`/api/experts/${editing.id}`, { method: "PATCH", body: JSON.stringify(payload) })
        message.success("专家已更新")
      } else {
        await api("/api/experts", { method: "POST", body: JSON.stringify(payload) })
        message.success("专家已创建")
      }
      setOpen(false)
      await reload()
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : "保存失败")
    }
  }

  function remove(expert: Expert): void {
    modal.confirm({
      title: `确定删除专家「${expert.name}」吗？`,
      content: "删除后不能继续对话。",
      okText: "删除",
      cancelText: "取消",
      okButtonProps: { danger: true },
      onOk: async () => {
        await api(`/api/experts/${expert.id}?confirm=true`, { method: "DELETE" })
        message.success("专家已删除")
        await reload()
      },
    })
  }

  async function toggle(expert: Expert): Promise<void> {
    const status = expert.status === "disabled" ? "active" : "disabled"
    await api(`/api/experts/${expert.id}`, {
      method: "PATCH",
      body: JSON.stringify({ status }),
    })
    await reload()
  }

  async function showMemories(expert: Expert): Promise<void> {
    setMemoryExpert(expert)
    const body = await api<{ memories: MemoryItem[] }>(`/api/experts/${expert.id}/memories?page_size=100`)
    setMemories(body.memories)
  }

  async function removeMemory(memoryId: string): Promise<void> {
    if (!memoryExpert) {
      return
    }
    await api(`/api/experts/${memoryExpert.id}/memories/${memoryId}`, { method: "DELETE" })
    message.success("记忆已删除")
    await showMemories(memoryExpert)
  }

  async function exportMemories(): Promise<void> {
    if (!memoryExpert) {
      return
    }
    const text = await apiText(`/api/experts/${memoryExpert.id}/memories/export`)
    const blob = new Blob([text], { type: "application/x-ndjson" })
    const url = URL.createObjectURL(blob)
    const link = document.createElement("a")
    link.href = url
    link.download = "memory.jsonl"
    link.click()
    URL.revokeObjectURL(url)
  }

  return (
    <Card
      title="专家"
      extra={
        <Button type="primary" aria-label="新建专家" onClick={openCreate}>
          新建专家
        </Button>
      }
    >
      <Table
        rowKey="id"
        dataSource={experts}
        locale={{ emptyText: "还没有专家" }}
        pagination={false}
        columns={[
          { title: "名称", dataIndex: "name" },
          { title: "人设", dataIndex: "persona_name" },
          {
            title: "状态",
            dataIndex: "status",
            render: (status: string) => <Tag>{expertStatus(status)}</Tag>,
          },
          {
            title: "操作",
            render: (_value, expert: Expert) => (
              <Space>
                <Button onClick={() => void showMemories(expert)}>长期记忆</Button>
                <Button disabled={!canEdit(expert)} onClick={() => openEdit(expert)}>
                  编辑
                </Button>
                <Button disabled={!canEdit(expert)} onClick={() => void toggle(expert)}>
                  {expert.status === "disabled" ? "启用" : "停用"}
                </Button>
                <Button danger disabled={!canEdit(expert)} onClick={() => remove(expert)}>
                  删除
                </Button>
              </Space>
            ),
          },
        ]}
      />
      <Modal
        title={editing ? "编辑专家" : "新建专家"}
        open={open}
        onCancel={() => setOpen(false)}
        onOk={() => form.submit()}
        okText="保存"
        cancelText="取消"
      >
        <Form form={form} layout="vertical" onFinish={(values) => void save(values)}>
          <Form.Item label="名称" name="name" rules={[{ required: true, whitespace: true, message: "请输入专家名称" }]}>
            <Input aria-label="专家名称" placeholder="请输入专家名称" />
          </Form.Item>
          <Form.Item label="人设" name="persona" rules={[{ required: true, message: "请选择人设" }]}>
            <Select
              aria-label="人设模板"
              placeholder="请选择人设"
              options={personaCategories(readProduct()).map((category) => ({
                label: category,
                options: personas
                  .filter((item) => (item.category ?? "通用") === category)
                  .map((item) => ({ value: item.id, label: `${item.name}：${item.summary}` })),
              }))}
            />
          </Form.Item>
          <Form.Item label="模型" name="model_id" rules={[{ required: true, message: "请选择模型" }]}>
            <Select
              aria-label="绑定模型"
              placeholder={models.length === 0 ? "请先到模型页登记一个模型" : "请选择模型"}
              options={models.map((item) => ({ value: item.id, label: item.model_name }))}
            />
          </Form.Item>
          {editing ? null : (
            <Form.Item label="人格倾向" name="mbti">
              <Select
                aria-label="人格倾向"
                allowClear
                placeholder="不指定人格倾向"
                options={mbti.map((item) => ({ value: item, label: item }))}
              />
            </Form.Item>
          )}
          <Form.Item label="人设正文" name="soul_md" extra="留空则使用所选人设模板。填写后以正文为准，对应工作区中的 SOUL.md。">
            <Input.TextArea aria-label="人设正文" rows={8} placeholder="留空则使用所选人设模板" />
          </Form.Item>
        </Form>
      </Modal>
      <Modal
        title={memoryExpert ? `${memoryExpert.name}的长期记忆` : "长期记忆"}
        open={memoryExpert !== null}
        onCancel={() => setMemoryExpert(null)}
        footer={[
          <Button key="export" onClick={() => void exportMemories()}>
            导出记忆
          </Button>,
          <Button key="close" type="primary" onClick={() => setMemoryExpert(null)}>
            关闭
          </Button>,
        ]}
      >
        <Table
          rowKey="id"
          dataSource={memories}
          pagination={false}
          locale={{ emptyText: "还没有记忆" }}
          columns={[
            { title: "内容", dataIndex: "content" },
            { title: "类型", dataIndex: "kind", render: (kind: string) => memoryKind(kind) },
            { title: "时间", dataIndex: "created_at", render: (value: string) => formatTime(value) },
            {
              title: "操作",
              render: (_value, item: MemoryItem) => (
                <Button
                  danger
                  disabled={memoryExpert ? !canEdit(memoryExpert) : true}
                  onClick={() =>
                    modal.confirm({
                      title: "确定删除这条记忆吗？",
                      okText: "删除",
                      cancelText: "取消",
                      okButtonProps: { danger: true },
                      onOk: () => removeMemory(item.id),
                    })
                  }
                >
                  删除
                </Button>
              ),
            },
          ]}
        />
      </Modal>
    </Card>
  )
}
