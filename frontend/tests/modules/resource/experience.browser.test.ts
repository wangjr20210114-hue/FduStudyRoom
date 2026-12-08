import { beforeAll, afterAll, expect, it } from 'vitest'
import { Fixture, open, userPermissions } from './fixture'

const f = new Fixture()
beforeAll(() => f.start(), 30000)
afterAll(() => f.stop(), 20000)

it('普通用户从体验设置初始化座位后可以进入选座、预约记录和报修', async () => {
  f.permissions = [...userPermissions]
  const page = await open(f, '/rooms')
  try {
    const entry = 'a[href="/settings/experience"]'
    expect(await page.evaluate(`!!document.querySelector('${entry}')`)).toBe(true)
    await page.click(entry)
    await page.waitFor("!!document.querySelector('#initialize-experience')")
    await page.click('#initialize-experience')
    await page.waitFor("!!document.querySelector('#experience-book')")
    expect(await page.text('#experience-summary')).toContain('8')
    expect(await page.evaluate("document.querySelector('#experience-repair').getAttribute('href')")).toContain('/repairs')
    expect(await page.evaluate("document.querySelector('#experience-history').getAttribute('href')")).toBe('/reservations')
    await page.click('#experience-book')
    await page.waitFor("document.querySelector('#resource-room-select')?.value === '11111111-1111-4111-8111-111111111102'")
  } finally {
    await page.close()
  }
}, 30000)
