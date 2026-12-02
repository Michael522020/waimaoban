/** 定时任务：自然语言确认后入库，结果在本页通知里查看。 */

import { useEffect, useState } from "react"
import {
  App,
  Button,
  Card,
  Empty,
  Form,
  Input,
  List,
  Modal,
  Select,
  Space,
  Switch,
  Table,
  Typography,
} from "antd"

import { ApiError, api } from "../api"
import { formatTime } from "../labels"
import type { AppNotification, CronJob, CronPreview, Expert } from "../types"

interface Draft {
  expert_id: string
  natural: string
}

export function CronPage() {
  const { message } = App.useApp()
  const [jobs, setJobs] = useState<CronJob[]>([])
  const [notes, setNotes] = useState<AppNotification[]>([])
  const [experts, setExperts] = useState<Expert[]>([])
  const [open, setOpen] = useState(false)
  const [preview, setPreview] = useState<CronPreview | null>(null)
  const [draft, setDraft] = useState<Draft | null>(null)
  const [error, setError] = useState("")
  const [form] = Form.useForm<Draft>()

  async function loadJobs(): Promise<void> {
    const body = await api<{ jobs: CronJob[] }>("/api/cron")
    setJobs(body.jobs)
  }

  async function loadNotes(): Promise<void> {
    const body = await api<{ notifications: AppNotification[] }>("/api/notifications")
    setNotes(body.notifications)
  }

  useEffect(() => {
    void loadJobs().catch((caught: unknown) => {
      setError(caught instanceof ApiError ? caught.message : "定时任务加载失败")
    })
    void api<{ experts: Expert[] }>("/api/experts")
      .then((body) => setExperts(body.experts))
      .catch((caught: unknown) => {
        setError(caught instanceof ApiError ? caught.message : "专家列表加载失败")
      })
    const timer = window.setInterval(() => {
      void loadNotes().catch(() => undefined)
      void loadJobs().catch(() => undefined)
    }, 5000)
    void loadNotes().catch(() => undefined)
    return () => window.clearInterval(timer)
  }, [])

  async function parseDraft(values: Draft): Promise<void> {
    try {
      const body = await api<CronPreview>("/api/cron", {
        method: "POST",
        body: JSON.stringify({ natural: values.natural, expert_id: values.expert_id }),
      })
      setDraft(values)
      setPreview(body)
    } catch (caught) {
      message.error(caught instanceof ApiError ? caught.message : "没能理解这个时间")
    }
  }

  async function confirmDraft(): Promise<void> {
    if (preview === null || draft === null) {
      return
    }
    try {
      await api("/api/cron", {
        method: "POST",
        body: JSON.stringify({
          expert_id: draft.expert_id,
          expr: preview.expr,
          prompt: preview.prompt,
          name: preview.name,
        }),
      })
      message.success("定时任务已创建")
      setOpen(false)
      setPreview(null)
      setDraft(null)
      form.resetFields()
      await loadJobs()
    } catch (caught) {
      message.error(caught instanceof ApiError ? caught.message : "创建失败")
    }
  }

  async function toggle(job: CronJob, enabled: boolean): Promise<void> {
    try {
      await api(`/api/cron/${job.id}`, {
        method: "PATCH",
        body: JSON.stringify({ enabled }),
      })
      message.success(enabled ? "定时任务已启用" : "定时任务已停用")
      await loadJobs()
    } catch (caught) {
      message.error(caught instanceof ApiError ? caught.message : "更新失败")
    }
  }

  function remove(job: CronJob): void {
    Modal.confirm({
      title: "删除定时任务",
      content: `删除「${job.name}」后不再执行。`,
      okText: "删除",
      cancelText: "取消",
      okButtonProps: { danger: true },
      onOk: async () => {
        await api(`/api/cron/${job.id}`, { method: "DELETE" })
        message.success("定时任务已删除")
        await loadJobs()
      },
    })
  }

  async function runNow(job: CronJob): Promise<void> {
    try {
      await api(`/api/cron/${job.id}/run_now`, { method: "POST" })
      message.success("已开始执行，结果会出现在下方通知")
      await loadNotes()
    } catch (caught) {
      message.error(caught instanceof ApiError ? caught.message : "执行失败")
    }
  }

  const expertName = new Map(experts.map((item) => [item.id, item.name]))

  return (
    <Space direction="vertical" size={16} style={{ display: "flex" }}>
      <Card
        title="定时任务"
        extra={
          <Button type="primary" aria-label="新建定时任务" onClick={() => setOpen(true)}>
            新建任务
          </Button>
        }
      >
        {error ? <Typography.Paragraph type="danger">{error}</Typography.Paragraph> : null}
        {jobs.length === 0 && !error ? <Empty description="还没有定时任务" /> : null}
        {jobs.length > 0 ? (
          <Table
            rowKey="id"
            dataSource={jobs}
            pagination={false}
            columns={[
              { title: "名称", dataIndex: "name" },
              {
                title: "专家",
                dataIndex: "expert_id",
                render: (value: string) => expertName.get(value) ?? "—",
              },
              { title: "时间", dataIndex: "expr" },
              {
                title: "下次执行",
                dataIndex: "next_run",
                render: (value: string) => (value ? formatTime(value) : "—"),
              },
              {
                title: "启用",
                dataIndex: "enabled",
                render: (_value: boolean, job: CronJob) => (
                  <Switch
                    aria-label={`${job.name}启用开关`}
                    checked={job.enabled}
                    onChange={(checked) => void toggle(job, checked)}
                  />
                ),
              },
              {
                title: "操作",
                render: (_value: unknown, job: CronJob) => (
                  <Space>
                    <Button aria-label={`立即执行${job.name}`} onClick={() => void runNow(job)}>
                      立即执行
                    </Button>
                    <Button danger aria-label={`删除${job.name}`} onClick={() => remove(job)}>
                      删除
                    </Button>
                  </Space>
                ),
              },
            ]}
          />
        ) : null}
        {jobs.some((job) => job.last_error) ? (
          <Typography.Paragraph type="danger" style={{ marginTop: 12 }}>
            {jobs
              .filter((job) => job.last_error)
              .map((job) => `${job.name}：${job.last_error}`)
              .join("；")}
          </Typography.Paragraph>
        ) : null}
      </Card>
      <Card title="任务通知">
        {notes.length === 0 ? <Empty description="还没有任务通知" /> : null}
        {notes.length > 0 ? (
          <List
            dataSource={notes}
            renderItem={(item) => (
              <List.Item>
                <List.Item.Meta
                  title={`${item.title} · ${formatTime(item.created_at)}`}
                  description={item.body}
                />
              </List.Item>
            )}
          />
        ) : null}
      </Card>
      <Modal
        title={preview ? "确认定时任务" : "新建定时任务"}
        open={open}
        onCancel={() => {
          setOpen(false)
          setPreview(null)
        }}
        onOk={() => (preview ? void confirmDraft() : form.submit())}
        okText={preview ? "确认创建" : "解析"}
        cancelText="取消"
        destroyOnClose
      >
        {preview ? (
          <Space direction="vertical">
            <Typography.Text>{preview.explanation}</Typography.Text>
            <Typography.Text type="secondary">表达式：{preview.expr}</Typography.Text>
            <Typography.Text>到点后：{preview.prompt}</Typography.Text>
          </Space>
        ) : (
          <Form form={form} layout="vertical" onFinish={(values) => void parseDraft(values)}>
            <Form.Item label="专家" name="expert_id" rules={[{ required: true, message: "请选择专家" }]}>
              <Select
                aria-label="定时任务专家"
                options={experts.map((item) => ({ value: item.id, label: item.name }))}
                placeholder="选择执行任务的专家"
              />
            </Form.Item>
            <Form.Item
              label="什么时候做什么"
              name="natural"
              rules={[{ required: true, message: "请用大白话描述任务" }]}
            >
              <Input.TextArea
                aria-label="任务描述"
                rows={3}
                placeholder="例如：每天早上 8 点发今日待办"
              />
            </Form.Item>
          </Form>
        )}
      </Modal>
    </Space>
  )
}
