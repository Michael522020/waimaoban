/** 安装、启停和查看技能。列表只显示接口返回的数据。 */

import { App, Button, Card, Empty, Form, Input, Modal, Select, Space, Switch, Table, Tag, Typography, Upload } from "antd"
import type { UploadFile } from "antd/es/upload/interface"
import { useEffect, useState } from "react"

import { ApiError, api, apiText } from "../api"
import { formatTime } from "../labels"
import { productLabel, readProduct, skillMatchesProduct } from "../product"
import type { Expert, SkillInfo } from "../types"

interface InstallValues {
  source_dir?: string
  expert_id?: string
}

export function SkillsPage() {
  const { message, modal } = App.useApp()
  const [skills, setSkills] = useState<SkillInfo[]>([])
  const [experts, setExperts] = useState<Expert[]>([])
  const [error, setError] = useState("")
  const [open, setOpen] = useState(false)
  const [preview, setPreview] = useState("")
  const [fileList, setFileList] = useState<UploadFile[]>([])
  const [form] = Form.useForm<InstallValues>()

  async function reload(): Promise<void> {
    const [skillBody, expertBody] = await Promise.all([
      api<{ skills: SkillInfo[] }>("/api/skills"),
      api<{ experts: Expert[] }>("/api/experts"),
    ])
    setSkills(skillBody.skills)
    setExperts(expertBody.experts)
    setError("")
  }

  useEffect(() => {
    void reload().catch((caught: unknown) => {
      setError(caught instanceof ApiError ? caught.message : "技能加载失败")
    })
  }, [])

  async function install(values: InstallValues): Promise<void> {
    const source = values.source_dir?.trim() ?? ""
    const file = fileList[0]?.originFileObj
    if (source && file) {
      message.error("请只填写目录或只上传压缩包")
      return
    }
    if (!source && !file) {
      message.error("请填写技能目录或上传压缩包")
      return
    }
    try {
      const created = file
        ? await api<SkillInfo>("/api/skills", { method: "POST", body: zipBody(file, values.expert_id) })
        : await api<SkillInfo>("/api/skills", {
            method: "POST",
            body: JSON.stringify({
              source_dir: source,
              expert_id: values.expert_id || null,
            }),
          })
      if (created.warnings && created.warnings.length > 0) {
        message.warning(created.warnings.join("；"))
      }
      const current = readProduct()
      if (created.line && current && created.line !== current) {
        message.success(`技能已安装，请到${created.line === "trade" ? "外贸工作台" : "跨境电商工作台"}查看`)
      } else {
        message.success("技能已安装")
      }
      setOpen(false)
      form.resetFields()
      setFileList([])
      await reload()
    } catch (caught) {
      message.error(caught instanceof ApiError ? caught.message : "安装失败")
    }
  }

  async function toggle(skill: SkillInfo, enabled: boolean): Promise<void> {
    try {
      await api(`/api/skills/${skill.id}`, { method: "PATCH", body: JSON.stringify({ enabled }) })
      message.success(enabled ? "技能已启用" : "技能已停用")
      await reload()
    } catch (caught) {
      message.error(caught instanceof ApiError ? caught.message : "更新失败")
    }
  }

  function remove(skill: SkillInfo): void {
    modal.confirm({
      title: "卸载技能",
      content: `将删除「${skill.name}」及其声明的工具，已复制的技能文件也会移除。`,
      okText: "卸载",
      cancelText: "取消",
      okButtonProps: { danger: true },
      onOk: async () => {
        await api(`/api/skills/${skill.id}`, { method: "DELETE" })
        message.success("技能已卸载")
        await reload()
      },
    })
  }

  async function showMarkdown(skill: SkillInfo): Promise<void> {
    try {
      setPreview(await apiText(`/api/skills/${skill.id}/skill.md`))
    } catch (caught) {
      message.error(caught instanceof ApiError ? caught.message : "技能原文加载失败")
    }
  }

  const product = readProduct()
  const visible = skills.filter((item) => skillMatchesProduct(item.line, product))

  return (
    <Card
      title="技能"
      extra={
        <Button type="primary" aria-label="安装技能" onClick={() => setOpen(true)}>
          安装技能
        </Button>
      }
    >
      {product ? (
        <Typography.Paragraph type="secondary">
          当前显示{productLabel(product)}技能，通用技能也会列在这里。
        </Typography.Paragraph>
      ) : null}
      {error ? <Typography.Paragraph type="danger">{error}</Typography.Paragraph> : null}
      {visible.length === 0 && !error ? <Empty description="这一侧还没有技能" /> : null}
      {visible.length > 0 ? (
        <Table
          rowKey="id"
          dataSource={visible}
          pagination={false}
          columns={[
            { title: "名称", dataIndex: "name" },
            { title: "说明", dataIndex: "description" },
            {
              title: "工作台",
              dataIndex: "line",
              render: (value: string | undefined) => <Tag>{lineText(value)}</Tag>,
            },
            {
              title: "适用范围",
              dataIndex: "expert_scope",
              render: (scope: string | null) => scopeLabel(scope, experts),
            },
            { title: "安装时间", dataIndex: "created_at", render: (value: string) => formatTime(value) },
            {
              title: "启用",
              dataIndex: "enabled",
              render: (_value: boolean, skill: SkillInfo) => (
                <Switch
                  aria-label={`${skill.name}启用开关`}
                  checked={skill.enabled}
                  onChange={(checked) => void toggle(skill, checked)}
                />
              ),
            },
            {
              title: "操作",
              render: (_value: unknown, skill: SkillInfo) => (
                <Space>
                  <Button aria-label={`查看${skill.name}`} onClick={() => void showMarkdown(skill)}>
                    查看原文
                  </Button>
                  <Button danger aria-label={`卸载${skill.name}`} onClick={() => remove(skill)}>
                    卸载
                  </Button>
                </Space>
              ),
            },
          ]}
        />
      ) : null}
      <Modal
        title="安装技能"
        open={open}
        onCancel={() => setOpen(false)}
        onOk={() => form.submit()}
        okText="安装"
        cancelText="取消"
        destroyOnClose
      >
        <Form form={form} layout="vertical" onFinish={(values) => void install(values)}>
          <Form.Item label="技能目录" name="source_dir">
            <Input aria-label="技能目录" placeholder="本机技能目录的完整路径" />
          </Form.Item>
          <Form.Item label="或上传压缩包">
            <Upload
              accept=".zip,application/zip"
              maxCount={1}
              fileList={fileList}
              beforeUpload={() => false}
              onChange={(info) => setFileList(info.fileList.slice(-1))}
            >
              <Button aria-label="选择技能压缩包">选择压缩包</Button>
            </Upload>
          </Form.Item>
          <Form.Item label="限定专家" name="expert_id">
            <Select
              aria-label="限定专家"
              allowClear
              placeholder="不选则对你的全部专家可用"
              options={experts.map((item) => ({ value: item.id, label: item.name }))}
            />
          </Form.Item>
        </Form>
      </Modal>
      <Modal title="技能原文" open={preview.length > 0} footer={null} onCancel={() => setPreview("")}>
        <pre>{preview}</pre>
      </Modal>
    </Card>
  )
}

function zipBody(file: File, expertId: string | undefined): FormData {
  const body = new FormData()
  body.append("file", file)
  if (expertId) {
    body.append("expert_id", expertId)
  }
  return body
}

function lineText(line: string | undefined): string {
  if (line === "trade") {
    return "外贸"
  }
  if (line === "kuajing") {
    return "跨境"
  }
  return "通用"
}

function scopeLabel(scope: string | null, experts: Expert[]): string {
  if (!scope) {
    return "全部专家"
  }
  return experts.find((item) => item.id === scope)?.name ?? "指定专家"
}
