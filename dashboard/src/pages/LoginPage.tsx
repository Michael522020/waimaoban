/** 登录页。校验失败时直接显示中文原因。 */

import { Alert, Button, Card, Form, Input, Radio, Typography } from "antd"
import { useState } from "react"
import { Navigate, useNavigate } from "react-router-dom"

import { ApiError, login } from "../api"
import { useAuth } from "../auth"
import { passwordProblem } from "../labels"
import { homePath, readProduct, writeProduct, type ProductLine } from "../product"

interface LoginValues {
  product: ProductLine
  username: string
  password: string
}

export function LoginPage() {
  const navigate = useNavigate()
  const { account, refresh } = useAuth()
  const [error, setError] = useState("")
  const [submitting, setSubmitting] = useState(false)
  const [product, setProduct] = useState<ProductLine | null>(readProduct())

  if (account && product) {
    return <Navigate to={homePath(product)} replace />
  }

  async function submit(values: LoginValues): Promise<void> {
    setError("")
    setSubmitting(true)
    writeProduct(values.product)
    setProduct(values.product)
    if (account) {
      navigate(homePath(values.product), { replace: true })
      setSubmitting(false)
      return
    }
    try {
      await login(values.username.trim(), values.password, values.product)
      await refresh()
      navigate(homePath(values.product), { replace: true })
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : "登录失败")
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="login-screen">
      <section className="login-hero">
        <span className="nav-mark" aria-hidden>
          伴
        </span>
        <Typography.Title level={2}>外贸伴</Typography.Title>
        <Typography.Paragraph>
          本地工作台。聊天、专家和资料都留在这台电脑上，先选一侧再开始。
        </Typography.Paragraph>
      </section>
      <Card className="login-card" title="进入工作台">
        <Typography.Paragraph type="secondary">先选工作台，再登录</Typography.Paragraph>
        {error ? <Alert type="error" showIcon message={error} style={{ marginBottom: 16 }} /> : null}
        <Form<LoginValues>
          layout="vertical"
          onFinish={(values) => void submit(values)}
          onFinishFailed={(info) => {
            const text = info.errorFields.flatMap((field) => field.errors).find(Boolean)
            setError(text ?? "请检查输入")
          }}
        >
          <Form.Item label="工作台" name="product" rules={[{ required: true, message: "请选择工作台" }]}>
            <Radio.Group aria-label="工作台" className="product-choice">
              <Radio.Button value="trade" aria-label="外贸工作台">
                <span className="choice-title" aria-hidden>
                  外贸工作台
                </span>
                <span className="choice-desc" aria-hidden>
                  开发信、询盘、单证与跟单
                </span>
              </Radio.Button>
              <Radio.Button value="kuajing" aria-label="跨境电商工作台">
                <span className="choice-title" aria-hidden>
                  跨境电商工作台
                </span>
                <span className="choice-desc" aria-hidden>
                  选品、Listing、客服与库存
                </span>
              </Radio.Button>
            </Radio.Group>
          </Form.Item>
          {account ? null : (
            <>
              <Form.Item
                label="用户名"
                name="username"
                rules={[
                  { required: true, whitespace: true, message: "请输入用户名" },
                  { max: 64, message: "用户名不能超过 64 个字符" },
                ]}
              >
                <Input aria-label="用户名" placeholder="请输入用户名" autoComplete="username" />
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
                <Input.Password aria-label="密码" placeholder="请输入密码" autoComplete="current-password" />
              </Form.Item>
            </>
          )}
          <Button type="primary" htmlType="submit" block loading={submitting} aria-label={account ? "进入" : "登录"}>
            {account ? "进入" : "登录"}
          </Button>
        </Form>
      </Card>
    </div>
  )
}
