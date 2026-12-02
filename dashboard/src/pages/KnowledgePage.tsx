/** 知识库：创建、上传、等待摄取、检索。列表只显示接口返回的数据。 */

import { App, Button, Card, Empty, Form, Input, Modal, Select, Space, Switch, Table, Typography, Upload } from "antd"
import type { UploadFile } from "antd/es/upload/interface"
import { useEffect, useState } from "react"

import { ApiError, api } from "../api"
import { useAuth } from "../auth"
import { formatTime, ingestStatus } from "../labels"
import type { KbDoc, KbHit, KnowledgeBase, ModelInfo } from "../types"

interface CreateValues {
  name?: string
  embedding_model_id?: string
  shared?: boolean
}

export function KnowledgePage() {
  const { message, modal } = App.useApp()
  const { account } = useAuth()
  const [bases, setBases] = useState<KnowledgeBase[]>([])
  const [models, setModels] = useState<ModelInfo[]>([])
  // 向量模型：名称含 embed 的记录；聊天模型不能做文档向量化。
  const embedModels = models.filter((item) => item.model_name.toLowerCase().includes("embed"))
  const [docs, setDocs] = useState<KbDoc[]>([])
  const [hits, setHits] = useState<KbHit[]>([])
  const [searchText, setSearchText] = useState("")
  const [searchNote, setSearchNote] = useState("")
  const [selected, setSelected] = useState("")
  const [error, setError] = useState("")
  const [open, setOpen] = useState(false)
  const [fileList, setFileList] = useState<UploadFile[]>([])
  const [docEpoch, setDocEpoch] = useState(0)
  const [form] = Form.useForm<CreateValues>()
  const admin = account?.role === "admin"
  const current = bases.find((item) => item.id === selected) ?? null

  async function reloadBases(): Promise<KnowledgeBase[]> {
    const [baseBody, modelBody] = await Promise.all([
      api<{ knowledge_bases: KnowledgeBase[] }>("/api/kb"),
      api<{ models: ModelInfo[] }>("/api/models"),
    ])
    setBases(baseBody.knowledge_bases)
    setModels(modelBody.models)
    setError("")
    return baseBody.knowledge_bases
  }

  useEffect(() => {
    void reloadBases()
      .then((items) => {
        setSelected((currentId) => currentId || items[0]?.id || "")
      })
      .catch((caught: unknown) => {
        setError(caught instanceof ApiError ? caught.message : "知识库加载失败")
      })
  }, [])

  useEffect(() => {
    if (!selected) {
      setDocs([])
      return
    }
    let stopped = false
    let timer = 0

    async function load(): Promise<void> {
      try {
        const body = await api<{ docs: KbDoc[] }>(`/api/kb/${selected}/docs`)
        if (stopped) {
          return
        }
        setDocs(body.docs)
        const busy = body.docs.some((item) => item.status === "pending" || item.status === "running")
        if (busy) {
          timer = window.setTimeout(() => {
            void load()
          }, 1000)
        }
      } catch (caught) {
        if (!stopped) {
          setError(caught instanceof ApiError ? caught.message : "文档列表加载失败")
        }
      }
    }

    void load()
    return () => {
      stopped = true
      window.clearTimeout(timer)
    }
  }, [selected, docEpoch])

  async function createBase(values: CreateValues): Promise<void> {
    const name = values.name?.trim() ?? ""
    if (!name) {
      message.error("请填写知识库名称")
      return
    }
    try {
      const created = await api<KnowledgeBase>("/api/kb", {
        method: "POST",
        body: JSON.stringify({
          name,
          shared: admin ? Boolean(values.shared) : false,
          embedding_model_id: values.embedding_model_id ?? "",
        }),
      })
      message.success("知识库已创建")
      setOpen(false)
      form.resetFields()
      await reloadBases()
      setSelected(created.id)
    } catch (caught) {
      message.error(caught instanceof ApiError ? caught.message : "创建失败")
    }
  }

  async function changeShared(shared: boolean): Promise<void> {
    if (!current) {
      return
    }
    try {
      await api(`/api/kb/${current.id}`, { method: "PATCH", body: JSON.stringify({ shared }) })
      message.success(shared ? "已共享给其他用户" : "已取消共享")
      await reloadBases()
    } catch (caught) {
      message.error(caught instanceof ApiError ? caught.message : "更新失败")
    }
  }

  async function upload(): Promise<void> {
    const file = fileList[0]?.originFileObj
    if (!current || !file) {
      message.error("请选择要上传的文档")
      return
    }
    const body = new FormData()
    body.append("file", file)
    try {
      const created = await api<KbDoc>(`/api/kb/${current.id}/docs`, { method: "POST", body })
      message.success(created.message || "已开始摄取")
      setFileList([])
      setDocEpoch((value) => value + 1)
    } catch (caught) {
      message.error(caught instanceof ApiError ? caught.message : "上传失败")
    }
  }

  function remove(doc: KbDoc): void {
    if (!current) {
      return
    }
    modal.confirm({
      title: "删除文档",
      content: `将从知识库中删除「${doc.filename}」，已摄取的片段也会移除。`,
      okText: "删除",
      cancelText: "取消",
      okButtonProps: { danger: true },
      onOk: async () => {
        await api(`/api/kb/${current.id}/docs/${doc.id}`, { method: "DELETE" })
        message.success("文档已删除")
        setDocEpoch((value) => value + 1)
      },
    })
  }

  async function search(): Promise<void> {
    const query = searchText.trim()
    if (!query) {
      message.error("请输入检索内容")
      return
    }
    try {
      const body = await api<{ hits: KbHit[]; message: string }>("/api/kb/search", {
        method: "POST",
        body: JSON.stringify({
          query,
          kb_ids: current ? [current.id] : [],
          top_k: 5,
        }),
      })
      setHits(body.hits)
      setSearchNote(body.message)
    } catch (caught) {
      message.error(caught instanceof ApiError ? caught.message : "检索失败")
    }
  }

  return (
    <Card
      title="知识库"
      extra={
        <Button type="primary" aria-label="新建知识库" onClick={() => setOpen(true)}>
          新建知识库
        </Button>
      }
    >
      {error ? <Typography.Paragraph type="danger">{error}</Typography.Paragraph> : null}
      {bases.length === 0 && !error ? <Empty description="还没有知识库" /> : null}
      {bases.length > 0 ? (
        <Space direction="vertical" style={{ width: "100%" }} size="middle">
          <Select
            aria-label="选择知识库"
            value={selected || undefined}
            style={{ minWidth: 280 }}
            options={bases.map((item) => ({
              value: item.id,
              label: item.shared ? `${item.name}（已共享）` : item.name,
            }))}
            onChange={(value) => setSelected(value)}
          />
          {current ? (
            <Typography.Text type="secondary">
              {current.owned_by_me ? "我的知识库" : "别人共享的知识库"}
              {current.embed_dim > 0 ? ` · 向量维度 ${current.embed_dim}` : " · 还没有完成摄取"}
            </Typography.Text>
          ) : null}
          {admin && current ? (
            <Space>
              <Typography.Text>共享给其他用户</Typography.Text>
              <Switch
                aria-label="共享知识库"
                checked={current.shared}
                onChange={(checked) => void changeShared(checked)}
              />
            </Space>
          ) : null}
          {current?.owned_by_me ? (
            <Space>
              <Upload
                accept=".pdf,.docx,.md,.markdown,.txt"
                maxCount={1}
                fileList={fileList}
                beforeUpload={() => false}
                onChange={(info) => setFileList(info.fileList.slice(-1))}
              >
                <Button aria-label="选择文档">选择文档</Button>
              </Upload>
              <Button type="primary" aria-label="上传文档" onClick={() => void upload()}>
                上传文档
              </Button>
            </Space>
          ) : null}
          {docs.length === 0 ? <Empty description="还没有文档" /> : null}
          {docs.length > 0 ? (
            <Table
              rowKey="id"
              dataSource={docs}
              pagination={false}
              columns={[
                { title: "文件", dataIndex: "filename" },
                {
                  title: "摄取状态",
                  dataIndex: "status",
                  render: (status: string) => ingestStatus(status),
                },
                { title: "说明", dataIndex: "error", render: (value: string) => value || "—" },
                { title: "上传时间", dataIndex: "created_at", render: (value: string) => formatTime(value) },
                {
                  title: "操作",
                  render: (_value: unknown, doc: KbDoc) =>
                    current?.owned_by_me ? (
                      <Button danger aria-label={`删除${doc.filename}`} onClick={() => remove(doc)}>
                        删除
                      </Button>
                    ) : null,
                },
              ]}
            />
          ) : null}
          <Space.Compact style={{ width: "100%" }}>
            <Input
              aria-label="检索内容"
              placeholder="在当前知识库里检索"
              value={searchText}
              onChange={(event) => setSearchText(event.target.value)}
              onPressEnter={() => void search()}
            />
            <Button aria-label="检索" onClick={() => void search()}>
              检索
            </Button>
          </Space.Compact>
          {searchNote ? <Typography.Text type="secondary">{searchNote}</Typography.Text> : null}
          {hits.map((hit) => (
            <Typography.Paragraph key={`${hit.doc}-${hit.chunk}`}>
              {`${hit.doc} 第${hit.chunk}段（${hit.score}）`}
              <br />
              {hit.quote}
            </Typography.Paragraph>
          ))}
        </Space>
      ) : null}
      <Modal
        title="新建知识库"
        open={open}
        onCancel={() => setOpen(false)}
        onOk={() => form.submit()}
        okText="创建"
        cancelText="取消"
        destroyOnClose
      >
        <Form form={form} layout="vertical" onFinish={(values) => void createBase(values)}>
          <Form.Item label="名称" name="name" rules={[{ required: true, message: "请填写知识库名称" }]}>
            <Input aria-label="知识库名称" maxLength={40} placeholder="例如：海运报价" />
          </Form.Item>
          <Form.Item
            label="向量模型"
            name="embedding_model_id"
            extra="知识库向量化需要嵌入模型（名称含 embed，如 Ollama 的 nomic-embed-text）；聊天模型不能用于向量化。不选则自动使用已登记的嵌入模型。"
          >
            <Select
              aria-label="向量模型"
              allowClear
              placeholder={
                embedModels.length === 0 ? "还没有登记嵌入模型，可在模型页登记（如 nomic-embed-text）" : "自动选择已登记的嵌入模型"
              }
              options={embedModels.map((item) => ({ value: item.id, label: item.model_name }))}
            />
          </Form.Item>
          {admin ? (
            <Form.Item label="共享给其他用户" name="shared" valuePropName="checked">
              <Switch aria-label="创建时共享" />
            </Form.Item>
          ) : null}
        </Form>
      </Modal>
    </Card>
  )
}
