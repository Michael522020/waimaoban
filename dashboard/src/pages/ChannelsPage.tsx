/** 通道登记。Telegram 和微信只保留接口，不发起连接。 */

import { App, Alert, Button, Card, Form, Input, Select, Space, Table, Tag } from "antd"
import { useEffect, useState } from "react"

import { ApiError, api } from "../api"
import type { ChannelInfo, Expert } from "../types"

export function ChannelsPage() {
  const { message } = App.useApp()
  const [channels, setChannels] = useState<ChannelInfo[]>([])
  const [experts, setExperts] = useState<Expert[]>([])
  const [notice, setNotice] = useState("Telegram 与微信驱动尚未接入，接口已预留")
  const [form] = Form.useForm<{ type: string; expert_id: string; credential?: string }>()

  async function reload(): Promise<void> {
    const [channelBody, expertBody] = await Promise.all([
      api<{ channels: ChannelInfo[]; notice: string }>("/api/channels"),
      api<{ experts: Expert[] }>("/api/experts"),
    ])
    setChannels(channelBody.channels)
    setNotice(channelBody.notice)
    setExperts(expertBody.experts)
  }

  useEffect(() => {
    void reload().catch((error: unknown) => {
      message.error(error instanceof ApiError ? error.message : "通道加载失败")
    })
  }, [])

  async function create(values: { type: string; expert_id: string; credential?: string }): Promise<void> {
    try {
      await api("/api/channels", { method: "POST", body: JSON.stringify(values) })
      message.success("通道已登记")
      form.resetFields()
      await reload()
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : "登记失败")
    }
  }

  async function test(channel: ChannelInfo): Promise<void> {
    try {
      const result = await api<{ delivered: boolean; message: string }>(`/api/channels/${channel.id}/test`, {
        method: "POST",
        body: JSON.stringify({ text: "测试消息" }),
      })
      message.info(result.message)
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : "测试失败")
    }
  }

  return (
    <Card title="通道">
      <Alert type="info" showIcon message={notice} style={{ marginBottom: 16 }} />
      <Form form={form} layout="inline" onFinish={(values) => void create(values)} style={{ marginBottom: 16 }}>
        <Form.Item name="type" rules={[{ required: true, message: "请选择类型" }]}>
          <Select
            aria-label="通道类型"
            placeholder="通道类型"
            style={{ width: 140 }}
            options={[
              { value: "telegram", label: "Telegram" },
              { value: "wechat", label: "微信" },
            ]}
          />
        </Form.Item>
        <Form.Item name="expert_id" rules={[{ required: true, message: "请选择专家" }]}>
          <Select
            aria-label="绑定专家"
            placeholder="绑定专家"
            style={{ width: 180 }}
            options={experts.map((item) => ({ value: item.id, label: item.name }))}
          />
        </Form.Item>
        <Form.Item name="credential">
          <Input.Password aria-label="通道凭据" placeholder="凭据只保存，不回显" />
        </Form.Item>
        <Button type="primary" htmlType="submit">
          登记
        </Button>
      </Form>
      <Table
        rowKey="id"
        dataSource={channels}
        pagination={false}
        locale={{ emptyText: "还没有通道" }}
        columns={[
          { title: "类型", dataIndex: "type" },
          {
            title: "状态",
            dataIndex: "status",
            render: (status: string) => <Tag>{status === "disabled" ? "已停用" : "接口已预留"}</Tag>,
          },
          { title: "说明", dataIndex: "last_error" },
          {
            title: "操作",
            render: (_value, channel: ChannelInfo) => (
              <Space>
                <Button aria-label={`测试${channel.type}`} onClick={() => void test(channel)}>
                  测试
                </Button>
                <Button
                  danger
                  aria-label={`删除${channel.type}`}
                  onClick={() =>
                    void api(`/api/channels/${channel.id}`, { method: "DELETE" }).then(() => reload())
                  }
                >
                  删除
                </Button>
              </Space>
            ),
          },
        ]}
      />
    </Card>
  )
}
