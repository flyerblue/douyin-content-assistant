import { expect, test } from '@playwright/test'

// 冒烟：加载 → 搜索 → 详情 → 改状态 → 任务 → 触发 → 设置。服务由 backend/scripts/e2e_server.py 提供（假 CLI + 夹具）。
test.describe('抖音内容助手', () => {
  test('资产库与核心流程', async ({ page }) => {
    await page.goto('/')
    await expect(page.getByRole('heading', { name: '资产库' })).toBeVisible()
    // 预置 3 条资产，其中 1 条内容视频、2 条纯画面；Worker 在后台补齐转写
    await expect(page.getByText('不买房结不了婚——我该怎么办？')).toBeVisible({ timeout: 30_000 })
    await expect(page.getByText('共 3 条')).toBeVisible()
    await page.screenshot({ path: 'test-results/01-assets.png', fullPage: true })

    // 搜索：转写正文里的词能命中，且只剩内容视频
    await page.getByLabel('搜索').fill('权力')
    await expect(page.getByText('共 1 条')).toBeVisible()
    await expect(page).toHaveURL(/q=/)

    // 打开详情：转写可见
    await page.getByRole('button', { name: /不买房结不了婚/ }).click()
    const detail = page.locator('.detail')
    await expect(detail.getByText(/而是对权力与技术关系的追问/)).toBeVisible()
    await page.screenshot({ path: 'test-results/02-detail.png', fullPage: true })

    // 改状态为已读：详情与列表徽章同步
    await detail.getByLabel('状态').selectOption('read')
    await expect(detail.locator('.detail__badges').getByText('已读')).toBeVisible()
    await expect(page.locator('.asset-item').filter({ hasText: '不买房' }).getByText('已读', { exact: true })).toBeVisible()

    // 清空筛选后进任务页：能看到已完成的管线任务
    await page.getByLabel('搜索').fill('')
    await page.getByRole('link', { name: /任务/ }).click()
    await expect(page.getByRole('heading', { name: '任务', exact: true })).toBeVisible()
    await expect(page.getByText('完成').first()).toBeVisible({ timeout: 30_000 })

    // 触发页：立即检查应幂等（0 新增）
    await page.getByRole('link', { name: '触发' }).click()
    await expect(page.getByRole('heading', { name: '触发', exact: true })).toBeVisible()
    await page.getByRole('button', { name: '立即检查' }).click()
    await expect(page.getByRole('status')).toContainText('检查完成', { timeout: 30_000 })
    await expect(page.getByRole('cell', { name: '候选 3 条，新增 0 条' }).first()).toBeVisible()

    // 设置页：保存按钮在未修改时禁用
    await page.getByRole('link', { name: '设置' }).click()
    await expect(page.getByRole('heading', { name: '设置', exact: true })).toBeVisible()
    await expect(page.getByRole('button', { name: '保存设置' })).toBeDisabled()
    await page.screenshot({ path: 'test-results/03-settings.png', fullPage: true })
  })

  test('键盘可达：Tab 到导航并切换页面', async ({ page }) => {
    await page.goto('/')
    const jobsLink = page.getByRole('link', { name: /任务/ })
    for (let i = 0; i < 6 && !(await jobsLink.evaluate((el) => el === document.activeElement)); i++) {
      await page.keyboard.press('Tab')
    }
    await expect(jobsLink).toBeFocused()
    await page.keyboard.press('Enter')
    await expect(page.getByRole('heading', { name: '任务', exact: true })).toBeVisible()
  })
})
