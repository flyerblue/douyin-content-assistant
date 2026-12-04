import { expect, test } from '@playwright/test'

// 冒烟：加载 → 搜索 → 详情 → 改状态 → 同步与任务 → 设置。服务由 backend/scripts/e2e_server.py 提供（假 CLI + 夹具）。
test.describe('抖音内容助手', () => {
  test('资产库与核心流程', async ({ page }) => {
    await page.goto('/')
    await expect(page.getByRole('heading', { name: '资产库' })).toBeVisible()
    // 预置 3 条资产（默认收件箱视图）；Worker 在后台补齐转写
    await expect(page.getByText('不买房结不了婚——我该怎么办？')).toBeVisible({ timeout: 30_000 })
    await expect(page.getByText(/^共 3 条/)).toBeVisible()
    await expect(page.getByRole('button', { name: '立即同步' })).toBeVisible()
    await page.screenshot({ path: 'test-results/01-assets.png', fullPage: true })

    // 搜索：转写正文里的词能命中，且只剩内容视频
    await page.getByLabel('搜索').fill('权力')
    await expect(page.getByText(/^共 1 条/)).toBeVisible()
    await expect(page).toHaveURL(/q=/)

    // 打开详情：转写可见，层级徽章可见
    await page.getByRole('button', { name: /不买房结不了婚/ }).click()
    const detail = page.locator('.detail')
    await expect(detail.getByText(/而是对权力与技术关系的追问/)).toBeVisible()
    await expect(detail.locator('.detail__badges').getByText('解析')).toBeVisible()
    await page.screenshot({ path: 'test-results/02-detail.png', fullPage: true })

    // 一键标为已读：收件箱视图下这条从列表消失，详情自动跳到下一条（这里没有下一条 → 回到占位）
    await detail.getByRole('button', { name: '已读', exact: true }).click()
    await expect(page.getByText('从左侧选择一条资产查看转写与笔记。')).toBeVisible()
    await expect(page.getByRole('button', { name: /不买房结不了婚/ })).toHaveCount(0)
    // 切到"全部状态"能看到它带着"已读"徽章
    await page.getByLabel('状态').selectOption('all')
    await expect(page.getByRole('button', { name: /不买房结不了婚/ }).getByText('已读', { exact: true })).toBeVisible()

    // 同步与任务页：能看到已完成的任务，立即同步幂等（0 新增）
    await page.getByRole('link', { name: '同步与任务' }).click()
    await expect(page.getByRole('heading', { name: '同步与任务', exact: true })).toBeVisible()
    await expect(page.locator('.table .badge', { hasText: '完成' }).first()).toBeVisible({ timeout: 30_000 })
    await page.getByRole('button', { name: '立即同步' }).click()
    await expect(page.getByRole('cell', { name: /新入库 0 条|扫描到 3 条/ }).first()).toBeVisible({ timeout: 30_000 })
    await expect(page.locator('.table .badge', { hasText: /^解析$/ }).first()).toBeVisible() // 触发事件带层级徽章（收藏默认解析）

    // 设置页：前缀 → 层级编辑器可见，未修改时保存禁用
    await page.getByRole('link', { name: '设置' }).click()
    await expect(page.getByRole('heading', { name: '设置', exact: true })).toBeVisible()
    await expect(page.getByLabel('第 1 个前缀')).toHaveValue('bc')
    await expect(page.getByLabel('第 2 个前缀')).toHaveValue('jx')
    await expect(page.getByLabel('第 3 个前缀')).toHaveValue('zl')
    // 未修改时没有保存栏；改动后吸底保存栏出现，放弃修改后消失
    await expect(page.getByRole('button', { name: '保存设置' })).toHaveCount(0)
    await page.getByLabel('第 1 个前缀').fill('bc2')
    await expect(page.getByRole('button', { name: '保存设置' })).toBeEnabled()
    await page.getByRole('button', { name: '放弃修改' }).click()
    await expect(page.getByLabel('第 1 个前缀')).toHaveValue('bc')
    await expect(page.getByRole('button', { name: '保存设置' })).toHaveCount(0)
    await page.screenshot({ path: 'test-results/03-settings.png', fullPage: true })
  })

  test('键盘可达：Tab 到导航并切换页面', async ({ page }) => {
    await page.goto('/')
    const syncLink = page.getByRole('link', { name: /同步与任务/ })
    for (let i = 0; i < 6 && !(await syncLink.evaluate((el) => el === document.activeElement)); i++) {
      await page.keyboard.press('Tab')
    }
    await expect(syncLink).toBeFocused()
    await page.keyboard.press('Enter')
    await expect(page.getByRole('heading', { name: '同步与任务', exact: true })).toBeVisible()
  })

  test('窄屏不横向滚动且输入框可用', async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 })
    await page.goto('/')
    await expect(page.getByRole('heading', { name: '资产库' })).toBeVisible()
    const search = page.getByLabel('搜索')
    await expect(search).toBeVisible()
    expect((await search.boundingBox())!.width).toBeGreaterThan(200)
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
    await page.getByRole('link', { name: /同步与任务/ }).click()
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
  })
})
