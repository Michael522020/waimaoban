/** 管理员维护用户。普通用户会看到接口返回的权限提示。 */

import { Alert, App, Button, Card, Form, Input, Modal, Select, Space, Table } from "antd"
import { useEffect, useState } from "react"

import { ApiError, api } from "../api"
import { formatTime, passwordProblem, roleLabel } from "../labels"
import type { Account } from "../types"

interface CreateValues {
  username: string
  password: string
  role: "admin" | "user"
}

interface PasswordValues {
  password: string
}

export function UsersPage() {
  const { message, modal } = App.useApp()
  const [users, setUsers] = useState<Account[]>([])
  const [error, setError] = useState("")
  const [open, setOpen] = useState(false)
  const [resetting, setResetting] = useState<Account | null>(null)
  const [form] = Form.useForm<CreateValues>()
  const [passwordForm] = Form.useForm<PasswordValues>()

  async function reload(): Promise<void> {
    const body = await api<{ users: Account[] }>("/api/users")
    setUsers(body.users)
    setError("")
  }

  useEffect(() => {
    void reload().catch((caught: unknown) => {
      setError(caught instanceof ApiError ? caught.message : "用户加载失败")
    })
  }, [])

  async function create(values: CreateValues): Promise<void> {
    try {
      await api("/api/users", { method: "POST", body: JSON.stringify(values) })
      message.success("用户已创建")
      setOpen(false)
      form.resetFields()
      await reload()
    } catch (caught) {
      message.error(caught instanceof ApiError ? caught.message : "创建失败")
    }
  }

  async function changeRole(user: Account, role: "admin" | "user"): Promise<void> {
    try {
      await api(`/api/users/${user.id}`, { method: "PATCH", body: JSON.stringify({ role }) })
      message.success("角色已更新")
      await reload()
    } catch (caught) {
      message.error(caught instanceof ApiError ? caught.message : "更新失败")
    }
  }

  async function resetPassword(values: PasswordValues): Promise<void> {
    if (!resetting) {
      return
    }
    try {
      await api(`/api/users/${resetting.id}`, {
        method: "PATCH",
        body: JSON.stringify({ password: values.password }),
      })
      message.success("密码已重置")
      setResetting(null)
      passwordForm.resetFields()
    } catch (caught) {
      message.error(caught instanceof ApiError ? caught.message : "重置失败")
    }
  }

  function remove(user: Account): void {
    modal.confirm({
      title: `确定删除用户「${user.username}」吗？`,
      content: "将同时删除该用户的专家、会话和记忆。",
      okText: "删除",
      cancelText: "取消",
      okButtonProps: { danger: true },
      onOk: async () => {
        await api(`/api/users/${user.id}?confirm=true`, { method: "DELETE" })
        message.success("用户已删除")
        await reload()
      },
    })
  }

  return (
    <Card
      title="用户"
      extra={
        <Button type="primary" aria-label="新建用户" disabled={Boolean(error)} onClick={() => setOpen(true)}>
          新建用户
        </Button>
      }
    >
      {error ? <Alert type="error" showIcon message={error} /> : null}
      <Table
        rowKey="id"
        dataSource={users}
        pagination={false}
        locale={{ emptyText: "还没有用户" }}
        columns={[
          { title: "用户名", dataIndex: "username" },
          { title: "角色", dataIndex: "role", render: (role: string) => roleLabel(role) },
          { title: "创建时间", dataIndex: "created_at", render: (value: string) => formatTime(value) },
          {
            title: "操作",
            render: (_value, user: Account) => (
              <Space>
                <Select
                  aria-label={`${user.username}的角色`}
                  value={user.role}
                  style={{ width: 120 }}
                  options={[
                    { value: "admin", label: "管理员" },
                    { value: "user", label: "普通用户" },
                  ]}
                  onChange={(role: "admin" | "user") => void changeRole(user, role)}
                />
                <Button
                  onClick={() => {
                    setResetting(user)
                    passwordForm.resetFields()
                  }}
                >
                  重置密码
                </Button>
                <Button danger onClick={() => remove(user)}>
                  删除
                </Button>
              </Space>
            ),
          },
        ]}
      />
      <Modal title="新建用户" open={open} onCancel={() => setOpen(false)} onOk={() => form.submit()} okText="创建" cancelText="取消">
        <Form form={form} layout="vertical" initialValues={{ role: "user" }} onFinish={(values) => void create(values)}>
          <Form.Item label="用户名" name="username" rules={[{ required: true, whitespace: true, message: "请输入用户名" }]}>
            <Input aria-label="新用户名" placeholder="请输入用户名" />
          </Form.Item>
          <Form.Item
            label="密码"
            name="password"
            rules={[
              { required: true, message: "请输入密码" },
              {
                validator: async (_rule, value: string | undefined) => {
                  if (!value) {
                    return
                  }
                  const problem = passwordProblem(value)
                  if (problem) {
                    throw new Error(problem)
                  }
                },
              },
            ]}
          >
            <Input.Password aria-label="新用户密码" placeholder="请输入密码" />
          </Form.Item>
          <Form.Item label="角色" name="role">
            <Select
              aria-label="新用户角色"
              options={[
                { value: "user", label: "普通用户" },
                { value: "admin", label: "管理员" },
              ]}
            />
          </Form.Item>
        </Form>
      </Modal>
      <Modal
        title={resetting ? `重置「${resetting.username}」的密码` : "重置密码"}
        open={resetting !== null}
        onCancel={() => setResetting(null)}
        onOk={() => passwordForm.submit()}
        okText="保存"
        cancelText="取消"
      >
        <Form form={passwordForm} layout="vertical" onFinish={(values) => void resetPassword(values)}>
          <Form.Item
            label="新密码"
            name="password"
            rules={[
              { required: true, message: "请输入密码" },
              {
                validator: async (_rule, value: string | undefined) => {
                  if (!value) {
                    return
                  }
                  const problem = passwordProblem(value)
                  if (problem) {
                    throw new Error(problem)
                  }
                },
              },
            ]}
          >
            <Input.Password aria-label="新密码" placeholder="请输入新密码" />
          </Form.Item>
        </Form>
      </Modal>
    </Card>
  )
}
