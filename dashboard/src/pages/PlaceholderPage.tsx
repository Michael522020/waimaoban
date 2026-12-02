/** 尚未接入的栏目。页面上不放示例数据。 */

import { Card, Empty } from "antd"

export function PlaceholderPage({ title }: { title: string }) {
  return (
    <Card title={title}>
      <Empty description="该功能仍在建设中，当前没有可用数据。" />
    </Card>
  )
}
