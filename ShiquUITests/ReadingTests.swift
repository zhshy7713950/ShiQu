import XCTest

final class ReadingTests: XCTestCase {
  let app = XCUIApplication()

  override func setUp() {
    continueAfterFailure = false
    app.launchEnvironment["SHIQU_UI"] = "1"
    app.launchEnvironment["SHIQU_CLEAR_CACHE"] = "1"
    fixture("reset")
  }

  func fixture(_ action: String) {
    var request = URLRequest(url: URL(string: "http://127.0.0.1:8766/fixture/\(action)")!)
    request.httpMethod = "POST"
    let done = expectation(description: action)
    URLSession.shared.dataTask(with: request) { _, response, _ in
      XCTAssertEqual((response as? HTTPURLResponse)?.statusCode, 200)
      done.fulfill()
    }.resume()
    wait(for: [done], timeout: 6)
  }

  func capture(_ name: String) {
    let shot = XCTAttachment(screenshot: app.screenshot())
    shot.name = name
    shot.lifetime = .keepAlways
    add(shot)
  }

  func signIn(_ password: String = "Disposable-123") {
    let name = app.textFields["账号"]
    XCTAssertTrue(name.waitForExistence(timeout: 6))
    if (name.value as? String) != "tester" {
      name.tap()
      name.typeText("tester")
    }
    let field = app.secureTextFields["密码"]
    field.tap()
    field.typeText(password)
    app.buttons["登录"].tap()
  }

  func selectLatestTab() {
    let latest = app.buttons["tab-latest"]
    if latest.waitForExistence(timeout: 6) && !latest.isSelected {
      latest.tap()
    }
  }

  func openReader(selectLatest: Bool = true) {
    app.launch()
    if app.textFields["账号"].waitForExistence(timeout: 2) { signIn() }
    XCTAssertTrue(app.buttons["首页"].waitForExistence(timeout: 8))
    if selectLatest {
      selectLatestTab()
    }
  }

  func addWatch() {
    openReader()
    app.tabBars.buttons["发现"].tap()
    app.buttons["watch-list"].tap()
    app.buttons["添加追踪"].tap()
    app.buttons["类型"].tap()
    app.buttons["产品"].tap()
    let name = app.textFields["追踪词"]
    name.tap()
    name.typeText("Scheduled")
    let aliases = app.textFields["别名"]
    aliases.tap()
    aliases.typeText("Plan,Agenda")
    app.buttons["保存追踪"].tap()
    XCTAssertTrue(app.buttons["watch-Scheduled"].waitForExistence(timeout: 5))
  }

  func testV83() {
    fixture("m10-seed")
    fixture("m17")
    app.launchArguments += ["-shiqu.start", "edition", "-brief.default", "daily"]
    openReader(selectLatest: false)
    XCTAssertTrue(app.staticTexts["edition-ribbon-01"].waitForExistence(timeout: 8))
    capture("V83-A")
    app.buttons["我的简报"].tap()
    XCTAssertTrue(app.staticTexts["brief-intro"].waitForExistence(timeout: 5))
    capture("V83-B")
    app.buttons["栏目设置"].tap()
    app.switches["社区热议"].tap()
    app.buttons["完成"].tap()
    XCTAssertTrue(app.staticTexts["brief-intro"].waitForExistence(timeout: 5))
    app.terminate()
    app.launchArguments = ["-shiqu.start", "edition", "-brief.default", "last"]
    openReader(selectLatest: false)
    XCTAssertTrue(app.staticTexts["brief-intro"].waitForExistence(timeout: 6))
    app.buttons["每日精选"].tap()
    XCTAssertTrue(app.staticTexts["edition-ribbon-01"].waitForExistence(timeout: 5))
  }

  func testV84() {
    fixture("m17")
    app.launchArguments += ["-shiqu.start", "edition", "-brief.default", "brief"]
    openReader(selectLatest: false)
    let item = app.buttons["edition-item-1"]
    XCTAssertTrue(item.waitForExistence(timeout: 6))
    item.tap()
    XCTAssertTrue(app.staticTexts["body"].waitForExistence(timeout: 6))
    app.buttons["返回"].tap()
    let progress = app.staticTexts["edition-progress"]
    XCTAssertTrue(progress.waitForExistence(timeout: 6))
    XCTAssertTrue(progress.label.contains("已读 1/"))
    let save = app.buttons["brief-save"]
    for _ in 0..<4 where !save.isHittable { app.swipeUp() }
    save.tap()
    save.tap()
    XCTAssertTrue(save.label.contains("已收藏"))
    capture("V84-save")
    app.swipeDown()
    app.swipeDown()
    app.buttons["edition-archive-button"].tap()
    XCTAssertTrue(app.navigationBars["往期简报"].waitForExistence(timeout: 5))
    let yesterday = app.buttons["edition-archive-row-\(beijingDateKey(offsetDays: -1))"]
    XCTAssertTrue(yesterday.waitForExistence(timeout: 6))
    capture("V84-archive")
    yesterday.tap()
    XCTAssertTrue(app.buttons["edition-back-today"].waitForExistence(timeout: 6))
    XCTAssertTrue(app.staticTexts["edition-progress"].label.contains("已读 0/1"))
    app.buttons["edition-back-today"].tap()
    XCTAssertTrue(app.staticTexts["brief-intro"].waitForExistence(timeout: 6))
    XCTAssertTrue(app.staticTexts["edition-progress"].label.contains("已读 1/"))
  }

  func testV76() {
    addWatch()
    app.navigationBars.buttons.firstMatch.tap()
    app.tabBars.buttons["我的"].tap()
    let link = app.buttons["watch-list"]
    if !link.isHittable { app.swipeUp() }
    link.tap()
    app.buttons["watch-Scheduled"].tap()
    app.buttons["编辑追踪"].tap()
    let aliases = app.textFields["别名"]
    XCTAssertEqual(aliases.value as? String, "Plan,Agenda")
    aliases.tap()
    aliases.typeText(",plan")
    app.buttons["保存追踪"].tap()
    XCTAssertTrue(app.staticTexts["追踪词和别名不能重复（忽略大小写）"].waitForExistence(timeout: 4))
    capture("V76")
  }

  func testV77() {
    fixture("watch-push")
    addWatch()
    app.navigationBars.buttons.firstMatch.tap()
    let quick = app.buttons["quick-Scheduled"]
    XCTAssertTrue(quick.waitForExistence(timeout: 5))
    capture("V77-discover")
    quick.tap()
    let result = app.buttons.matching(NSPredicate(format: "label CONTAINS %@", "Scheduled Base")).firstMatch
    XCTAssertTrue(result.waitForExistence(timeout: 5))
    XCTAssertTrue(result.label.contains("标题 · Scheduled"))
    capture("V77-match")
    result.tap()
    app.buttons["返回"].tap()
    XCTAssertTrue(result.waitForExistence(timeout: 5))
  }

  func testV78() {
    addWatch()
    let row = app.buttons["watch-Scheduled"]
    row.tap()
    XCTAssertTrue(app.staticTexts["暂无匹配"].waitForExistence(timeout: 4))
    capture("V78-empty")
    app.buttons["暂停追踪"].tap()
    XCTAssertTrue(app.buttons["恢复追踪"].waitForExistence(timeout: 4))
    fixture("watch-push")
    app.navigationBars.buttons.firstMatch.tap()
    row.tap()
    XCTAssertTrue(app.staticTexts["暂无匹配"].waitForExistence(timeout: 4))
    app.buttons["恢复追踪"].tap()
    XCTAssertTrue(app.buttons["暂停追踪"].waitForExistence(timeout: 4))
    XCTAssertTrue(app.staticTexts["暂无匹配"].exists)
    capture("V78-resumed")
    app.buttons["删除追踪"].tap()
    app.buttons["确认删除"].tap()
    XCTAssertTrue(app.staticTexts["还没有追踪"].waitForExistence(timeout: 4))
  }

  func testV72() {
    openReader()
    app.tabBars.buttons["发现"].tap()
    let entry = app.buttons["source-square"]
    XCTAssertTrue(entry.waitForExistence(timeout: 5))
    if !entry.isHittable { app.swipeUp() }
    entry.tap()
    app.buttons["语言"].tap()
    app.buttons["英文"].tap()
    app.buttons["分类"].tap()
    app.buttons["海外社区"].tap()
    let search = app.textFields["搜索来源名称"]
    search.tap()
    search.typeText("Home")
    app.buttons["preview-Home Assistant"].tap()
    XCTAssertTrue(app.staticTexts["暂无采集记录"].waitForExistence(timeout: 6))
    XCTAssertTrue(app.descendants(matching: .any)["Open source"].waitForExistence(timeout: 6))
    capture("V72")
    app.navigationBars.buttons.firstMatch.tap()
    XCTAssertTrue(app.buttons["preview-Home Assistant"].label.contains("未订阅"))
  }

  func testV73() {
    openReader()
    app.tabBars.buttons["发现"].tap()
    let entry = app.buttons["source-square"]
    XCTAssertTrue(entry.waitForExistence(timeout: 5))
    if !entry.isHittable { app.swipeUp() }
    entry.tap()
    let search = app.textFields["搜索来源名称"]
    search.tap()
    search.typeText("Home")
    app.buttons["preview-Home Assistant"].tap()
    let add = app.buttons["订阅此来源"]
    add.tap()
    XCTAssertTrue(app.staticTexts["Home Assistant · 新增成功"].waitForExistence(timeout: 6))
    capture("V73")
    app.navigationBars.buttons.firstMatch.tap()
    let subscribed = app.buttons["preview-Home Assistant"]
    let updated = NSPredicate(format: "label CONTAINS %@", "已订阅")
    expectation(for: updated, evaluatedWith: subscribed)
    waitForExpectations(timeout: 6)
  }

  func testV66() {
    fixture("m14")
    openReader()
    app.tabBars.buttons["发现"].tap()
    for (name, icon) in [("技术", "代码"), ("科技", "芯片")] {
      let link = app.buttons["channel-\(name)"]
      XCTAssertTrue(link.waitForExistence(timeout: 6))
      XCTAssertEqual(link.value as? String, icon)
      capture("V66-\(name)")
      link.tap()
      XCTAssertTrue(app.navigationBars[name].waitForExistence(timeout: 5))
      app.navigationBars.buttons.firstMatch.tap()
    }
    let next = app.buttons["discover-next-batch"]
    scrollTo(next)
    capture("V66-hot")
    fixture("offline")
    next.tap()
    XCTAssertTrue(app.staticTexts["热议加载失败"].waitForExistence(timeout: 6))
    fixture("online")
    app.buttons["重试"].firstMatch.tap()
    let reset = app.buttons["discover-reset-batch"]
    XCTAssertTrue(reset.waitForExistence(timeout: 6))
    reset.tap()
    XCTAssertTrue(next.waitForExistence(timeout: 6))
  }

  func testV68() {
    fixture("m14")
    openReader()
    app.tabBars.buttons["发现"].tap()
    let banner = app.buttons["discover-banner"]
    XCTAssertTrue(banner.waitForExistence(timeout: 6))
    let initialY = banner.frame.minY
    banner.tap()
    let next = app.buttons["再来一篇"]
    XCTAssertTrue(next.waitForExistence(timeout: 6))
    XCTAssertTrue(app.buttons["detail-save"].waitForExistence(timeout: 6))
    let title = app.staticTexts["detail-original-title"]
    let first = title.label
    XCTAssertFalse(first.isEmpty)
    capture("V68-roam")
    next.tap()
    XCTAssertTrue(app.buttons["detail-save"].waitForExistence(timeout: 6))
    let changed = NSPredicate(format: "exists == true AND label != %@ AND label != ''", first)
    wait(for: [expectation(for: changed, evaluatedWith: title)], timeout: 6)
    app.buttons["探索频道"].tap()
    XCTAssertTrue(app.buttons["换个频道"].waitForExistence(timeout: 6))
    let station = app.buttons["station"].firstMatch
    XCTAssertTrue(station.waitForExistence(timeout: 5))
    capture("V68-channel")
    let target = station.label
    station.tap()
    let item = app.buttons["explore-item"].firstMatch
    wait(for: [expectation(for: NSPredicate(format: "value == %@", target), evaluatedWith: item)], timeout: 6)
    app.buttons["explore-item"].firstMatch.tap()
    XCTAssertTrue(app.buttons["detail-save"].waitForExistence(timeout: 6))
    app.buttons["返回"].tap()
    app.buttons["返回发现"].tap()
    XCTAssertTrue(banner.waitForExistence(timeout: 6))
    XCTAssertEqual(banner.frame.minY, initialY, accuracy: 2)
    fixture("offline")
    banner.tap()
    XCTAssertTrue(app.staticTexts["暂时无法探索"].waitForExistence(timeout: 6))
    app.buttons["返回发现"].tap()
    XCTAssertTrue(banner.waitForExistence(timeout: 6))
    fixture("online")
  }

  func testV69() {
    fixture("m14")
    openReader()
    app.tabBars.buttons["发现"].tap()
    app.buttons["今日盲盒"].tap()
    XCTAssertTrue(app.buttons["查看盲盒全部文章"].waitForExistence(timeout: 6))
    capture("V69-card")
    app.buttons["查看盲盒全部文章"].tap()
    let cards = app.buttons.matching(identifier: "explore-item")
    XCTAssertEqual(cards.count, 5)
    XCTAssertEqual(Set(cards.allElementsBoundByIndex.map { $0.value as? String }).count, 5)
    capture("V69-five")
    var titles: Set<String> = []
    for i in 0..<5 {
      cards.element(boundBy: i).tap()
      XCTAssertTrue(app.buttons["detail-save"].waitForExistence(timeout: 6))
      XCTAssertTrue(titles.insert(app.staticTexts["detail-original-title"].label).inserted)
      app.buttons["返回"].tap()
      XCTAssertTrue(app.staticTexts["已读 \(i + 1) / 5"].waitForExistence(timeout: 6))
    }
  }

  func testV69ShortBox() {
    fixture("m14?count=2")
    openReader()
    app.tabBars.buttons["发现"].tap()
    app.buttons["今日盲盒"].tap()
    XCTAssertTrue(app.staticTexts["已读 0 / 2"].waitForExistence(timeout: 6))
    app.buttons["查看盲盒全部文章"].tap()
    XCTAssertEqual(app.buttons.matching(identifier: "explore-item").count, 2)
    capture("V69-two")
    app.buttons["随机漫游"].tap()
    XCTAssertTrue(app.staticTexts["暂时没有更多陌生内容"].waitForExistence(timeout: 6))
    capture("V68-empty")
    let edge = app.coordinate(withNormalizedOffset: CGVector(dx: 0.02, dy: 0.5))
    edge.press(forDuration: 0.05, thenDragTo: app.coordinate(withNormalizedOffset: CGVector(dx: 0.7, dy: 0.5)))
    XCTAssertTrue(app.tabBars.buttons["发现"].waitForExistence(timeout: 3))
    fixture("reset")
    app.buttons["今日盲盒"].tap()
    XCTAssertTrue(app.staticTexts["暂时没有更多陌生内容"].waitForExistence(timeout: 6))
    capture("V69-empty")
  }

  func testAccount() {
    app.launch()
    if !app.textFields["账号"].waitForExistence(timeout: 3) && app.buttons["我的"].exists {
      app.buttons["我的"].tap()
      app.buttons["退出登录"].tap()
    }
    signIn("incorrect")
    XCTAssertTrue(app.staticTexts["账号或密码错误"].waitForExistence(timeout: 5))
    signIn()
    selectLatestTab()
    XCTAssertTrue(app.buttons["post-25"].waitForExistence(timeout: 6))
    app.terminate()
    app.launch()
    selectLatestTab()
    XCTAssertTrue(app.buttons["post-25"].waitForExistence(timeout: 6))
    app.buttons["我的"].tap()
    let logout = app.buttons["logout-button"]
    scrollTo(logout)
    logout.tap()
    XCTAssertTrue(app.textFields["账号"].waitForExistence(timeout: 6))
    app.terminate()
    app.launch()
    XCTAssertFalse(app.buttons["首页"].exists)
    signIn()
    selectLatestTab()
    XCTAssertTrue(app.buttons["post-25"].waitForExistence(timeout: 6))
    app.buttons["我的"].tap()
    scrollTo(app.buttons["刷新设备"])
    capture("Device")
    fixture("revoke")
    app.buttons["刷新设备"].tap()
    XCTAssertTrue(app.textFields["账号"].waitForExistence(timeout: 6))
    XCTAssertFalse(app.buttons["首页"].exists)
    capture("Invalidated")
  }

  func tapTab(_ title: String) {
    let tab = app.tabBars.buttons[title]
    if tab.waitForExistence(timeout: 3) {
      tab.tap()
      return
    }
    let fallback = app.buttons[title]
    XCTAssertTrue(fallback.waitForExistence(timeout: 3))
    fallback.tap()
  }

  func scrollTo(_ element: XCUIElement) {
    for _ in 0..<24 {
      if element.exists && element.isHittable {
        if element.frame.minY < 750 && element.frame.maxY > 150 { return }
        if element.frame.maxY <= 150 {
          app.swipeDown(velocity: 350)
        } else {
          app.swipeUp(velocity: 450)
        }
        continue
      }
      if element.exists && element.frame.minY < 150 {
        app.swipeDown(velocity: 400)
      } else {
        app.swipeUp(velocity: 650)
      }
    }
    XCTFail("未能滚动至目标")
  }

  func testSource() {
    fixture("library")
    openReader()
    XCTAssertTrue(app.staticTexts["暂无文章"].waitForExistence(timeout: 5))
    app.buttons["立即更新"].tap()
    let notice = app.buttons.matching(NSPredicate(format: "label CONTAINS %@", "条新帖")).firstMatch
    XCTAssertTrue(notice.waitForExistence(timeout: 22))
    notice.tap()
    let first = app.buttons.matching(NSPredicate(format: "label CONTAINS %@", "NASA")).matching(
      NSPredicate(format: "identifier BEGINSWITH %@", "post-")
    ).firstMatch
    XCTAssertTrue(first.waitForExistence(timeout: 6))
    capture("NASA")
    app.buttons["立即更新"].tap()
    XCTAssertTrue(app.staticTexts["没有新增"].waitForExistence(timeout: 22))
    fixture("broken")
    app.buttons["立即更新"].tap()
    XCTAssertTrue(app.staticTexts["NASA 订阅内容无效"].waitForExistence(timeout: 6))
    capture("Retained")
    first.tap()
    XCTAssertTrue(app.staticTexts["body"].waitForExistence(timeout: 5))
    capture("Article")
    app.buttons["返回"].tap()
    app.buttons["我的"].tap()
    let logout = app.buttons["logout-button"]
    scrollTo(logout)
    logout.tap()
    signIn()
    selectLatestTab()
    XCTAssertTrue(first.waitForExistence(timeout: 6))
    let yBefore = first.frame.minY
    first.tap()
    let openBtn = app.buttons["open-original"]
    XCTAssertTrue(openBtn.waitForExistence(timeout: 6))
    scrollTo(openBtn)
    openBtn.tap()
    // Verify in-app SFSafariViewController stays inside Shiqu and can return cleanly
    let closeSafari = app.buttons.matching(NSPredicate(format: "label IN {'Done','完成','Close','关闭'}")).firstMatch
    XCTAssertTrue(closeSafari.waitForExistence(timeout: 10))
    XCTAssertEqual(app.state, .runningForeground)
    capture("InAppSafari")
    closeSafari.tap()
    XCTAssertTrue(app.staticTexts["body"].waitForExistence(timeout: 5))
    app.buttons["返回"].tap()
    XCTAssertTrue(first.waitForExistence(timeout: 5))
    XCTAssertEqual(first.frame.minY, yBefore, accuracy: 2)
  }

  func testScheduleWhileAppClosed() {
    openReader()
    XCTAssertTrue(app.buttons["post-25"].waitForExistence(timeout: 6))
    app.terminate()
    fixture("schedule-push")
    sleep(3)
    app.launch()
    XCTAssertTrue(app.buttons["首页"].waitForExistence(timeout: 8))
    selectLatestTab()
    let prompt = app.buttons.matching(NSPredicate(format: "label CONTAINS %@", "条新帖")).firstMatch
    if prompt.waitForExistence(timeout: 2) { prompt.tap() }
    XCTAssertTrue(
      app.buttons.matching(NSPredicate(format: "label CONTAINS %@", "Scheduled Arrived")).firstMatch
        .waitForExistence(timeout: 8))
    XCTAssertTrue(app.staticTexts["sync-status"].waitForExistence(timeout: 5))
    capture("M2-ScheduledArrived")
  }

  func testBodyDedupAndSources() {
    fixture("m2")
    openReader()
    // 07 + 08: Full block article with two deduplicated discussions & broken inline image
    let fullCard = app.buttons["post-30"]
    XCTAssertTrue(fullCard.waitForExistence(timeout: 6))
    fullCard.tap()
    XCTAssertTrue(app.staticTexts["章节一"].waitForExistence(timeout: 5))
    XCTAssertTrue(app.staticTexts["保留列表顺序"].exists)
    XCTAssertTrue(app.staticTexts["坏图会自动收起，不影响下方文字阅读。"].exists)
    XCTAssertTrue(app.buttons["discussion-SourceA"].exists)
    XCTAssertTrue(app.buttons["discussion-SourceB"].exists)
    capture("M2-FullAndDedup")
    app.buttons["返回"].tap()

    // 07: Summary-only notice visible
    let summaryCard = app.buttons["post-29"]
    scrollTo(summaryCard)
    summaryCard.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.5)).tap()
    XCTAssertTrue(app.staticTexts["content-status"].waitForExistence(timeout: 6))
    XCTAssertEqual(app.staticTexts["content-status"].label, "未获正文提取授权，仅展示摘录")
    capture("M2-SummaryNotice")
    app.buttons["返回"].tap()

    // 09: Source management in "我的 -> 信息源"
    app.buttons["我的"].tap()
    app.buttons["manage-sources"].tap()
    XCTAssertTrue(app.navigationBars["信息源"].waitForExistence(timeout: 5))
    app.buttons["add-source"].tap()
    let nameField = app.textFields["名称"]
    XCTAssertTrue(nameField.waitForExistence(timeout: 5))
    nameField.tap()
    nameField.typeText("MockFeed")
    let urlField = app.textFields["订阅地址 (RSS/Atom)"]
    urlField.tap()
    urlField.typeText("https://mock-feed.example/rss")
    app.buttons["保存"].tap()
    XCTAssertTrue(app.staticTexts["MockFeed"].waitForExistence(timeout: 6))
    capture("M2-Sources")
    // Refresh newly added source, pause, resume, reject private URL, then confirm delete
    let mockRow = app.descendants(matching: .any).matching(NSPredicate(format: "label CONTAINS %@", "MockFeed")).firstMatch
    XCTAssertTrue(mockRow.waitForExistence(timeout: 5))
    app.buttons.matching(identifier: "刷新").allElementsBoundByIndex.last?.tap()
    let refreshMsg = app.staticTexts["source-message"]
    XCTAssertTrue(refreshMsg.waitForExistence(timeout: 12))
    XCTAssertTrue(
      refreshMsg.label.contains("MockFeed：新增 1 条") || refreshMsg.label.contains("MockFeed：没有新增"),
      "Unexpected refresh message: \(refreshMsg.label)")
    app.buttons.matching(identifier: "暂停").allElementsBoundByIndex.last?.tap()
    XCTAssertTrue(app.staticTexts["已暂停"].waitForExistence(timeout: 6))
    app.buttons.matching(identifier: "恢复").allElementsBoundByIndex.last?.tap()
    XCTAssertTrue(app.staticTexts["已恢复 MockFeed"].waitForExistence(timeout: 6))
    // Non-public address rejected in editor
    app.buttons["add-source"].tap()
    let badName = app.textFields["名称"]
    XCTAssertTrue(badName.waitForExistence(timeout: 5))
    badName.tap()
    badName.typeText("LocalBad")
    let badURL = app.textFields["订阅地址 (RSS/Atom)"]
    badURL.tap()
    badURL.typeText("http://127.0.0.1/rss")
    app.buttons["保存"].tap()
    XCTAssertTrue(app.staticTexts["地址没有指向公网"].waitForExistence(timeout: 5))
    app.buttons["取消"].tap()
    // Remove MockFeed with confirmation dialog; existing post must remain
    app.buttons.matching(identifier: "移除").allElementsBoundByIndex.last?.tap()
    let confirmBtn = app.buttons["移除 MockFeed"]
    XCTAssertTrue(confirmBtn.waitForExistence(timeout: 5))
    confirmBtn.tap()
    XCTAssertTrue(app.staticTexts["已移除 MockFeed，既有文章已保留"].waitForExistence(timeout: 6))
    // Switch back to home and confirm new article arrived and survived source removal
    app.navigationBars.buttons.element(boundBy: 0).tap()
    app.buttons["首页"].tap()
    let prompt = app.buttons.matching(NSPredicate(format: "label CONTAINS %@", "条新帖")).firstMatch
    if prompt.waitForExistence(timeout: 8) { prompt.tap() }
    XCTAssertTrue(
      app.buttons.matching(NSPredicate(format: "label CONTAINS %@", "Fixture Managed Story")).firstMatch
        .waitForExistence(timeout: 6))
    capture("M2-ManagedHome")
  }

  func testScroll() {
    fixture("fail")
    openReader()
    XCTAssertTrue(app.buttons["post-25"].waitForExistence(timeout: 6))
    scrollTo(app.buttons["重试下一页"])
    capture("Retry")
    app.buttons["重试下一页"].tap()
    let anchor = app.buttons["post-12"]
    scrollTo(anchor)
    fixture("edit")
    app.buttons["刷新"].tap()
    let updated = app.buttons.matching(NSPredicate(format: "label CONTAINS %@", "更新后的工具箱"))
    XCTAssertTrue(updated.firstMatch.waitForExistence(timeout: 5))
    let y = anchor.frame.minY
    fixture("add")
    let prompt = app.buttons["有 2 条新帖"]
    XCTAssertTrue(prompt.waitForExistence(timeout: 12))
    XCTAssertEqual(y, anchor.frame.minY, accuracy: 2)
    capture("Pending")
    scrollTo(app.staticTexts["已经到底了"])
    XCTAssertTrue(app.buttons["post-1"].isHittable)
    prompt.tap()
    XCTAssertTrue(app.buttons["post-27"].waitForExistence(timeout: 5))
    XCTAssertTrue(app.buttons["post-26"].isHittable)
    capture("Inserted")
  }

  func testPullToRefreshAcceptsNewPosts() {
    openReader()
    XCTAssertTrue(app.buttons["post-25"].waitForExistence(timeout: 6))
    fixture("add")
    let prompt = app.buttons["有 2 条新帖"]
    XCTAssertTrue(prompt.waitForExistence(timeout: 12))
    let first = app.buttons["post-25"]
    let start = first.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.2))
    let end = first.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 2.8))
    start.press(forDuration: 0.05, thenDragTo: end)
    XCTAssertTrue(app.buttons["post-27"].waitForExistence(timeout: 8))
    XCTAssertFalse(prompt.exists)
  }

  func testRead() {
    openReader()
    for tab in ["首页", "发现", "收藏", "我的"] {
      XCTAssertTrue(app.buttons[tab].exists || app.buttons[tab].waitForExistence(timeout: 8))
    }
    for id in [25, 24] {
      let card = app.buttons["post-\(id)"]
      scrollTo(card)
      if id == 25 { capture("Home") }
      let y = card.frame.minY
      card.tap()
      XCTAssertTrue(app.staticTexts["body"].waitForExistence(timeout: 5))
      XCTAssertEqual(
        app.descendants(matching: .any)["cover"].waitForExistence(timeout: id == 25 ? 4 : 0.5),
        id == 25)
      capture(id == 25 ? "Travel" : "Discussion")
      app.buttons["返回"].firstMatch.tap()
      XCTAssertTrue(card.waitForExistence(timeout: 5))
      XCTAssertEqual(card.frame.minY, y, accuracy: 2)
    }

    let broken = app.buttons["post-23"]
    scrollTo(broken)
    broken.tap()
    XCTAssertTrue(app.staticTexts["body"].waitForExistence(timeout: 5))
    XCTAssertTrue(app.staticTexts["修复一张坏掉的封面图"].exists || app.staticTexts["23 · 修复一张坏掉的封面图"].exists)
    app.buttons["返回"].tap()
    app.swipeDown()
    fixture("edit")
    app.buttons["刷新"].tap()
    let updated = app.buttons.matching(NSPredicate(format: "label CONTAINS %@", "更新后的家庭面板"))
    XCTAssertTrue(updated.firstMatch.waitForExistence(timeout: 5))
  }

  func testM3HistoryLikesAndSaves() {
    fixture("m3")
    openReader()
    XCTAssertTrue(app.buttons["post-31"].waitForExistence(timeout: 6))

    // Swiping without opening does not create read history
    app.swipeUp()
    app.swipeDown()
    app.buttons["我的"].tap()
    XCTAssertTrue(app.buttons["stat-read"].waitForExistence(timeout: 5))
    XCTAssertTrue(app.buttons["stat-read"].label.contains("0"))
    XCTAssertTrue(app.buttons["stat-saved"].label.contains("0"))
    XCTAssertTrue(app.buttons["stat-liked"].label.contains("0"))

    // Like & save post-31 from home, with one injected write failure + retry
    app.buttons["首页"].tap()
    XCTAssertTrue(app.buttons["like-31"].waitForExistence(timeout: 5))
    app.buttons["like-31"].tap()
    XCTAssertTrue(app.buttons["save-31"].waitForExistence(timeout: 5))
    fixture("fail-state")
    app.buttons["save-31"].tap()
    XCTAssertTrue(app.descendants(matching: .any)["state-error-banner"].waitForExistence(timeout: 5))
    app.buttons["重试"].firstMatch.tap()
    XCTAssertTrue(app.buttons["save-31"].waitForExistence(timeout: 5))

    // Open detail to produce read history
    app.buttons["post-31"].tap()
    XCTAssertTrue(app.staticTexts["正文独有词：磁悬浮笔记"].waitForExistence(timeout: 5))
    XCTAssertTrue(app.buttons["detail-like"].label.contains("已喜欢"))
    XCTAssertTrue(app.buttons["detail-save"].label.contains("已收藏"))
    app.buttons["返回"].tap()

    // Check Account stats reflect 1 read, 1 saved, 1 liked
    app.tabBars.buttons["我的"].tap()
    XCTAssertTrue(app.buttons["stat-read"].label.contains("1"))
    XCTAssertTrue(app.buttons["stat-saved"].label.contains("1"))
    XCTAssertTrue(app.buttons["stat-liked"].label.contains("1"))
    capture("M3-AccountStats")

    // Verify stat-read opens ONLY 阅读历史 (not 我的喜欢) and back returns directly to 我的
    app.buttons["stat-read"].tap()
    XCTAssertTrue(app.navigationBars["阅读历史"].waitForExistence(timeout: 5))
    XCTAssertTrue(app.buttons["collection-post-31"].waitForExistence(timeout: 5))
    app.navigationBars["阅读历史"].buttons.element(boundBy: 0).tap()
    XCTAssertTrue(app.buttons["stat-liked"].waitForExistence(timeout: 5))
    app.buttons["stat-liked"].tap()
    XCTAssertTrue(app.navigationBars["我的喜欢"].waitForExistence(timeout: 5))
    XCTAssertTrue(app.buttons["collection-post-31"].waitForExistence(timeout: 5))
    app.navigationBars["我的喜欢"].buttons.element(boundBy: 0).tap()
    XCTAssertTrue(app.buttons["stat-read"].waitForExistence(timeout: 5))

    // Reopen app: save & like & read persist
    app.terminate()
    openReader()
    app.tabBars.buttons["收藏"].tap()
    XCTAssertTrue(app.buttons["saved-post-31"].waitForExistence(timeout: 6))
    capture("M3-Saves")
    // Unsave from detail syncs back
    app.buttons["saved-post-31"].tap()
    XCTAssertTrue(app.buttons["detail-save"].waitForExistence(timeout: 5))
    app.buttons["detail-save"].tap()
    app.buttons["返回"].tap()
    XCTAssertTrue(app.staticTexts["还没有收藏"].waitForExistence(timeout: 6))
    app.tabBars.buttons["我的"].tap()
    XCTAssertTrue(app.buttons["stat-saved"].label.contains("0"))
  }

  func testM19Export() {
    fixture("m3")
    fixture("m18")
    openReader(selectLatest: false)
    tapTab("收藏")
    let menu = app.buttons["导出全部"]
    XCTAssertTrue(menu.waitForExistence(timeout: 6))
    menu.tap()
    capture("M19-Formats")
    app.buttons["完整 ZIP"].tap()
    let receiver = app.descendants(matching: .any)["本机测试接收"].firstMatch
    XCTAssertTrue(receiver.waitForExistence(timeout: 8))
    receiver.tap()
  }

  func testM19Backup() {
    fixture("m3")
    openReader(selectLatest: false)
    tapTab("我的")
    let entry = app.buttons["manage-backups"]
    if !entry.isHittable { app.swipeUp() }
    XCTAssertTrue(entry.waitForExistence(timeout: 5))
    entry.tap()
    app.buttons["立即备份"].tap()
    XCTAssertTrue(app.buttons["验证"].firstMatch.waitForExistence(timeout: 10))
    app.buttons["验证"].firstMatch.tap()
    XCTAssertTrue(app.staticTexts["验证通过"].waitForExistence(timeout: 10))
    app.buttons["恢复到新目录"].firstMatch.tap()
    app.buttons["确认恢复"].tap()
    XCTAssertTrue(app.staticTexts.containing(NSPredicate(format: "label BEGINSWITH '已恢复到'")).firstMatch.waitForExistence(timeout: 10))
    capture("M19-Backup")
    tapTab("收藏")
    XCTAssertTrue(app.buttons["管理"].waitForExistence(timeout: 5))
  }

  func testM18Batch() {
    fixture("m3")
    fixture("m18")
    openReader(selectLatest: false)
    tapTab("收藏")
    XCTAssertTrue(app.buttons["管理"].waitForExistence(timeout: 6))
    app.buttons["管理"].tap()
    app.buttons["select-31"].tap()
    app.buttons["select-25"].tap()
    let tags = app.textFields["批量标签，用逗号分隔"]
    tags.tap()
    tags.typeText("sample")
    app.buttons["追加标签"].tap()
    XCTAssertTrue(app.staticTexts["sample"].firstMatch.waitForExistence(timeout: 6))
    XCTAssertEqual(app.staticTexts.matching(identifier: "sample").count, 2)
    capture("M18-Batch")
  }

  func testM18Trash() {
    fixture("m3")
    fixture("m18")
    openReader(selectLatest: false)
    tapTab("收藏")
    let remove = app.buttons["unsave-post-31"]
    XCTAssertTrue(remove.waitForExistence(timeout: 8))
    remove.tap()
    sleep(1)
    app.buttons["筛选收藏"].tap()
    app.buttons["回收站"].tap()
    XCTAssertTrue(app.buttons["长期保留"].waitForExistence(timeout: 6))
    app.buttons["长期保留"].tap()
    XCTAssertTrue(app.buttons["取消长期保留"].waitForExistence(timeout: 6))
    capture("M18-Trash")
    app.buttons["恢复收藏"].tap()
    XCTAssertTrue(app.staticTexts["回收站为空"].waitForExistence(timeout: 6))
  }

  func testM18Archive() {
    fixture("m3")
    fixture("m18")
    openReader(selectLatest: false)
    tapTab("收藏")
    let partial = app.buttons["部分归档"]
    XCTAssertTrue(partial.waitForExistence(timeout: 8))
    capture("M18-States")
    partial.tap()
    XCTAssertTrue(app.staticTexts["图片获取失败"].waitForExistence(timeout: 5))
    fixture("m18-online")
    app.buttons["重试归档"].tap()
    XCTAssertTrue(app.buttons["检查更新"].waitForExistence(timeout: 8))
    capture("M18-Retry")
    app.buttons["archive-current"].tap()
    XCTAssertTrue(app.staticTexts["snapshot-title"].waitForExistence(timeout: 6))
    sleep(1)
    capture("M18-Snapshot")

  }

  func testM18Organize() {
    fixture("m3")
    openReader()
    XCTAssertTrue(app.buttons["save-31"].waitForExistence(timeout: 6))
    app.buttons["save-31"].tap()
    sleep(1)
    tapTab("收藏")
    let edit = app.buttons["organize-31"]
    XCTAssertTrue(edit.waitForExistence(timeout: 6))
    edit.tap()
    let tags = app.textFields["tags"]
    tags.tap()
    tags.typeText("space, tech")
    let note = app.textFields["note"]
    note.tap()
    note.typeText("read again")
    app.buttons["save-note"].tap()
    XCTAssertTrue(app.staticTexts["read again"].waitForExistence(timeout: 6))
    capture("M18-Organize")
  }

  func testM3FoldersAndSearch() {
    fixture("m3")
    openReader()
    // Save two posts (31 no-image, 25 has-image)
    let save31 = app.buttons["save-31"]
    XCTAssertTrue(save31.waitForExistence(timeout: 6))
    save31.tap()
    let save25 = app.buttons["save-25"]
    scrollTo(save25)
    save25.tap()
    if app.buttons["返回"].exists {
      app.buttons["返回"].tap()
    }
    sleep(1)

    // Go to Saves tab and create two folders
    tapTab("收藏")
    XCTAssertTrue(app.buttons["saved-post-31"].waitForExistence(timeout: 6))
    app.buttons["add-folder"].tap()
    let field = app.alerts.textFields.firstMatch
    XCTAssertTrue(field.waitForExistence(timeout: 5))
    field.typeText("工具")
    app.alerts.buttons["创建"].tap()
    XCTAssertTrue(app.buttons["folder-工具"].waitForExistence(timeout: 5))

    app.buttons["add-folder"].tap()
    let field2 = app.alerts.textFields.firstMatch
    XCTAssertTrue(field2.waitForExistence(timeout: 5))
    field2.typeText("待读")
    app.alerts.buttons["创建"].tap()
    XCTAssertTrue(app.buttons["folder-待读"].waitForExistence(timeout: 5))

    // Rename folder 待读 -> 稍后读
    app.buttons["folder-menu-待读"].tap()
    app.buttons["重命名"].tap()
    let renameField = app.alerts.textFields.firstMatch
    XCTAssertTrue(renameField.waitForExistence(timeout: 5))
    renameField.coordinate(withNormalizedOffset: CGVector(dx: 0.9, dy: 0.5)).tap()
    if let existing = renameField.value as? String, !existing.isEmpty {
      let deletes = String(repeating: XCUIKeyboardKey.delete.rawValue, count: existing.count)
      renameField.typeText(deletes)
    }
    renameField.typeText("稍后读")
    app.alerts.buttons["保存"].tap()
    XCTAssertTrue(app.buttons["folder-稍后读"].waitForExistence(timeout: 5))

    // Move post-31 into 工具 and filter
    app.buttons["move-post-31"].tap()
    app.buttons["工具"].firstMatch.tap()
    app.buttons["folder-工具"].tap()
    XCTAssertTrue(app.buttons["saved-post-31"].waitForExistence(timeout: 5))
    capture("M3-Folders")

    // Toggle sort order & empty folder
    app.buttons["folder-all"].tap()
    app.buttons["saves-sort"].tap()
    XCTAssertTrue(app.buttons["saves-sort"].label.contains("最早收藏"))
    app.buttons["folder-稍后读"].tap()
    XCTAssertTrue(app.staticTexts["这个文件夹还是空的"].waitForExistence(timeout: 5))
    capture("M3-EmptyFolder")

    // Delete folder keeps article in all saves
    app.buttons["folder-menu-工具"].tap()
    app.buttons["移除文件夹"].tap()
    app.buttons["移除「工具」"].tap()
    app.buttons["folder-all"].tap()
    XCTAssertTrue(app.buttons["saved-post-31"].waitForExistence(timeout: 5))

    // Saved search: hit saved kindle, miss un-saved 32
    app.buttons["saves-search"].tap()
    let input = app.textFields["search-input"]
    XCTAssertTrue(input.waitForExistence(timeout: 5))
    input.tap()
    input.typeText("kindle")
    app.buttons["search-submit"].tap()
    XCTAssertTrue(app.buttons["search-result-31"].waitForExistence(timeout: 5))
    capture("M3-SearchSaved")
    app.buttons["search-result-31"].tap()
    XCTAssertTrue(app.staticTexts["正文独有词：磁悬浮笔记"].waitForExistence(timeout: 5))
    app.buttons["返回"].tap()
    // Keyword retained on back
    XCTAssertEqual(input.value as? String, "kindle")

    // Empty result -> clear search
    input.tap()
    app.buttons["清空"].tap()
    input.typeText("不存在的关键词XYZ")
    app.buttons["search-submit"].tap()
    XCTAssertTrue(app.buttons["clear-search"].waitForExistence(timeout: 5))
    app.buttons["clear-search"].tap()
    XCTAssertTrue(app.staticTexts["输入关键词搜索你的收藏"].waitForExistence(timeout: 5))
    app.navigationBars.buttons.element(boundBy: 0).tap()

    // Global search finds body-only keyword
    app.tabBars.buttons["首页"].tap()
    app.buttons["home-search"].tap()
    let homeInput = app.textFields["search-input"]
    XCTAssertTrue(homeInput.waitForExistence(timeout: 5))
    homeInput.tap()
    homeInput.typeText("磁悬浮笔记")
    app.buttons["search-submit"].tap()
    XCTAssertTrue(app.buttons["search-result-31"].waitForExistence(timeout: 5))
    capture("M3-SearchAll")
  }

  func testM3ChannelsForumAndRanking() {
    fixture("m3")
    openReader()
    XCTAssertTrue(app.buttons["tab-recommend"].waitForExistence(timeout: 6))

    // Switch Home tabs: latest -> recommend -> hot
    app.buttons["tab-recommend"].tap()
    XCTAssertTrue(app.buttons["post-31"].waitForExistence(timeout: 5))
    capture("M3-RankRecommend")
    app.buttons["tab-hot"].tap()
    XCTAssertTrue(app.buttons["post-35"].waitForExistence(timeout: 6))
    XCTAssertFalse(app.buttons["post-34"].exists)
    capture("M3-RankHot")

    // Forum external link post & pure-text discussion
    app.buttons["tab-latest"].tap()
    XCTAssertTrue(app.buttons["post-32"].waitForExistence(timeout: 5))
    app.buttons["post-32"].tap()
    XCTAssertTrue(app.buttons["open-original"].waitForExistence(timeout: 5))
    XCTAssertTrue(app.buttons["open-discussion"].exists)
    XCTAssertTrue(app.buttons["discussion-Lobsters"].exists)
    capture("M3-ForumLink")
    app.buttons["返回"].tap()

    XCTAssertTrue(app.buttons["post-33"].waitForExistence(timeout: 5))
    app.buttons["post-33"].tap()
    XCTAssertTrue(app.buttons["open-discussion"].waitForExistence(timeout: 5))
    XCTAssertFalse(app.buttons["open-original"].exists)
    capture("M3-ForumText")
    app.buttons["返回"].tap()

    // Discover: banner, channels, and "大家在聊"
    app.tabBars.buttons["发现"].tap()
    XCTAssertTrue(app.buttons["discover-banner"].waitForExistence(timeout: 6))
    capture("M3-Discover")
    if app.buttons["discover-next-batch"].exists {
      app.buttons["discover-next-batch"].tap()
    }
    app.buttons["channel-技术"].tap()
    let chPost = app.buttons["post-32"]
    XCTAssertTrue(chPost.waitForExistence(timeout: 5))
    capture("M3-Channel")
    chPost.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.5)).tap()
    XCTAssertTrue(app.buttons["open-original"].waitForExistence(timeout: 6))
    app.buttons["返回"].tap()
    XCTAssertTrue(app.navigationBars["技术"].waitForExistence(timeout: 5))

    // Hide channel persists across relaunch
    app.tabBars.buttons["我的"].tap()
    app.buttons["manage-hidden-topics"].tap()
    let techSwitch = app.switches["hide-topic-技术"]
    XCTAssertTrue(techSwitch.waitForExistence(timeout: 5))
    // On iOS 17+/27 SwiftUI List Toggle, tapping the right-side switch track reliably flips the value
    techSwitch.coordinate(withNormalizedOffset: CGVector(dx: 0.9, dy: 0.5)).tap()
    let flipped = NSPredicate(format: "value == '1'")
    expectation(for: flipped, evaluatedWith: techSwitch)
    waitForExpectations(timeout: 5)
    sleep(1)
    capture("M3-HiddenTopics")
    app.terminate()
    openReader()
    XCTAssertTrue(app.buttons["post-31"].waitForExistence(timeout: 6))
    XCTAssertFalse(app.buttons["post-32"].exists)
    app.tabBars.buttons["我的"].tap()
    app.buttons["manage-hidden-topics"].tap()
    app.buttons["restore-all-topics"].tap()

    // Empty hot state shows switch button back to latest
    fixture("clear-hot")
    app.navigationBars.buttons.element(boundBy: 0).tap()
    app.tabBars.buttons["首页"].tap()
    app.buttons["tab-hot"].tap()
    XCTAssertTrue(app.buttons["hot-empty-latest"].waitForExistence(timeout: 6))
    app.buttons["hot-empty-latest"].tap()
    XCTAssertTrue(app.buttons["post-31"].waitForExistence(timeout: 6))
  }

  func testM4DarkModeAndDynamicType() {
    fixture("m3")
    app.launchArguments += [
      "-UIPreferredContentSizeCategoryName",
      "UICTContentSizeCategoryAccessibilityLarge",
    ]
    openReader()
    XCTAssertTrue(app.buttons["post-31"].waitForExistence(timeout: 6))
    capture("M4-LargeType-Home")

    // Open text discussion detail and scroll to end so footer never covers last line
    app.buttons["post-31"].tap()
    XCTAssertTrue(app.staticTexts["正文独有词：磁悬浮笔记"].waitForExistence(timeout: 5))
    app.swipeUp()
    XCTAssertTrue(app.buttons["detail-save"].isHittable)
    capture("M4-LargeType-Detail")
    app.buttons["返回"].tap()

    // Discover & Search empty state
    tapTab("发现")
    XCTAssertTrue(app.buttons["discover-banner"].waitForExistence(timeout: 6))
    capture("M4-LargeType-Discover")
    app.buttons["discover-search"].tap()
    let sInput = app.textFields["search-input"]
    XCTAssertTrue(sInput.waitForExistence(timeout: 5))
    sInput.tap()
    sInput.typeText("不存在的XYZ")
    app.buttons["search-submit"].tap()
    XCTAssertTrue(app.buttons["clear-search"].waitForExistence(timeout: 5))
    capture("M4-LargeType-SearchEmpty")
    app.navigationBars.buttons.element(boundBy: 0).tap()

    // Empty saves & Account + Sources management
    tapTab("收藏")
    XCTAssertTrue(app.staticTexts["还没有收藏"].waitForExistence(timeout: 5))
    capture("M4-LargeType-SavesEmpty")

    tapTab("我的")
    let manage = app.buttons["manage-sources"]
    scrollTo(manage)
    manage.tap()
    XCTAssertTrue(app.navigationBars["信息源"].waitForExistence(timeout: 5))
    capture("M4-LargeType-Sources")
    app.navigationBars.buttons.element(boundBy: 0).tap()
    let version = app.staticTexts["app-version"]
    for _ in 0..<8 {
      if version.exists { break }
      app.swipeUp(velocity: 650)
    }
    XCTAssertTrue(version.waitForExistence(timeout: 5))
    XCTAssertTrue(version.label.contains("1.0.1"))
  }

  func testM4OfflineCacheAndRecovery() {
    // 1. First launch offline with no cache -> shows retryable failure
    fixture("offline")
    app.launch()
    if app.textFields["账号"].waitForExistence(timeout: 2) {
      fixture("online")
      signIn()
      selectLatestTab()
      XCTAssertTrue(app.buttons["post-25"].waitForExistence(timeout: 6))
      app.terminate()
      fixture("offline")
      app.launchEnvironment["SHIQU_CLEAR_CACHE"] = "1"
      app.launch()
    }
    selectLatestTab()
    XCTAssertTrue(app.buttons["加载失败，点此重试"].waitForExistence(timeout: 8))
    capture("M4-Offline-First")
    fixture("online")
    app.buttons["加载失败，点此重试"].tap()
    XCTAssertTrue(app.buttons["post-25"].waitForExistence(timeout: 6))
    sleep(1)

    // 2. Relaunch offline with cache retained -> shows cached feed + offline banner + last sync
    app.terminate()
    fixture("offline")
    app.launchEnvironment.removeValue(forKey: "SHIQU_CLEAR_CACHE")
    app.launch()
    selectLatestTab()
    XCTAssertTrue(app.buttons["post-25"].waitForExistence(timeout: 6))
    XCTAssertTrue(app.descendants(matching: .any)["offline-banner"].waitForExistence(timeout: 8))
    // Cover image is persisted in local Caches disk cache and loads while offline
    XCTAssertTrue(app.descendants(matching: .any)["cover"].waitForExistence(timeout: 5))
    capture("M4-Offline-Cached")
    let yBefore = app.buttons["post-25"].frame.minY

    // Uncached detail shows clear failure + retry
    app.buttons["post-25"].tap()
    XCTAssertTrue(app.buttons["detail-retry"].waitForExistence(timeout: 6))
    XCTAssertTrue(app.staticTexts["暂无法加载正文"].exists)
    capture("M4-Offline-Detail")
    app.buttons["返回"].tap()
    XCTAssertTrue(app.buttons["post-25"].waitForExistence(timeout: 5))

    // Offline write MUST NOT appear as synced
    app.buttons["save-25"].tap()
    XCTAssertTrue(app.descendants(matching: .any)["state-error-banner"].waitForExistence(timeout: 6))
    capture("M4-Offline-WriteFailed")

    // 3. Recovery merges new posts only after user taps prompt, without jumping position
    fixture("add")
    fixture("online")
    app.buttons["offline-retry"].tap()
    let prompt = app.buttons["有 2 条新帖"]
    XCTAssertTrue(prompt.waitForExistence(timeout: 8))
    XCTAssertEqual(app.buttons["post-25"].frame.minY, yBefore, accuracy: 2)
    prompt.tap()
    XCTAssertTrue(app.buttons["post-27"].waitForExistence(timeout: 6))
    capture("M4-Recovered")

    // 4. Session revoked clears cache so offline relaunch shows login, never stale feed
    fixture("revoke")
    app.buttons["刷新"].tap()
    XCTAssertTrue(app.textFields["账号"].waitForExistence(timeout: 6))
    app.terminate()
    fixture("offline")
    app.launchEnvironment.removeValue(forKey: "SHIQU_CLEAR_CACHE")
    app.launch()
    XCTAssertTrue(app.textFields["账号"].waitForExistence(timeout: 6))
    XCTAssertFalse(app.buttons["post-25"].exists)
    fixture("online")
  }

  private func waitUntilHittable(_ element: XCUIElement, timeout: TimeInterval = 3) -> Bool {
    let deadline = Date().addingTimeInterval(timeout)
    while Date() < deadline {
      if element.exists && element.isHittable { return true }
      RunLoop.current.run(until: Date().addingTimeInterval(0.1))
    }
    return element.exists && element.isHittable
  }

  func testTabReselectScrollsToTop() {
    fixture("m3")
    fixture("topics")
    fixture("save-many")
    fixture("devices")
    openReader()

    // 首页：滚动后再次点击已选中的首页 tab 回到顶部
    let homeTop = app.buttons["post-31"]
    XCTAssertTrue(homeTop.waitForExistence(timeout: 6))
    scrollTo(app.buttons["post-12"])
    XCTAssertFalse(homeTop.isHittable)
    app.tabBars.buttons["首页"].tap()
    XCTAssertTrue(waitUntilHittable(homeTop))

    // 发现：滚动后再次点击已选中的发现 tab 回到顶部
    app.tabBars.buttons["发现"].tap()
    let banner = app.buttons["discover-banner"]
    XCTAssertTrue(banner.waitForExistence(timeout: 6))
    app.swipeUp()
    app.swipeUp()
    XCTAssertLessThan(banner.frame.minY, 0)
    app.tabBars.buttons["发现"].tap()
    XCTAssertTrue(waitUntilHittable(banner))

    // 收藏：滚动后再次点击已选中的收藏 tab 回到顶部
    app.tabBars.buttons["收藏"].tap()
    let savesTop = app.buttons["saved-post-24"]
    XCTAssertTrue(savesTop.waitForExistence(timeout: 6))
    scrollTo(app.buttons["saved-post-1"])
    XCTAssertFalse(savesTop.isHittable)
    app.tabBars.buttons["收藏"].tap()
    XCTAssertTrue(waitUntilHittable(savesTop))

    // 我的：滚动后再次点击已选中的我的 tab 回到顶部
    app.tabBars.buttons["我的"].tap()
    let accountTop = app.buttons["stat-read"]
    XCTAssertTrue(accountTop.waitForExistence(timeout: 6))
    scrollTo(app.buttons["logout-button"])
    XCTAssertFalse(accountTop.isHittable)
    app.tabBars.buttons["我的"].tap()
    XCTAssertTrue(waitUntilHittable(accountTop))
  }

  func testDetailCoverLayoutAndSwipeBack() {
    fixture("wide-cover")
    openReader()
    let card = app.buttons["post-25"]
    XCTAssertTrue(card.waitForExistence(timeout: 6))
    card.tap()

    let cover = app.descendants(matching: .any)["cover"]
    XCTAssertTrue(cover.waitForExistence(timeout: 6))
    XCTAssertTrue(app.staticTexts["body"].waitForExistence(timeout: 5))
    capture("Detail-WideCover")

    let win = app.frame
    XCTAssertLessThanOrEqual(cover.frame.width, win.width + 1)
    XCTAssertEqual(cover.frame.width, win.width, accuracy: 2)
    XCTAssertEqual(cover.frame.height, cover.frame.width / 3, accuracy: 2)
    XCTAssertGreaterThanOrEqual(cover.frame.minX, -1)
    XCTAssertLessThanOrEqual(cover.frame.minY, 1)

    let back = app.buttons["返回"]
    XCTAssertTrue(back.waitForExistence(timeout: 5))
    XCTAssertGreaterThanOrEqual(back.frame.minX, 0)
    XCTAssertGreaterThan(back.frame.minY, 30)

    let like = app.buttons["detail-like"]
    let save = app.buttons["detail-save"]
    XCTAssertTrue(like.isHittable)
    XCTAssertTrue(save.isHittable)
    XCTAssertGreaterThanOrEqual(like.frame.minX, -1)
    XCTAssertLessThanOrEqual(save.frame.maxX, win.maxX + 1)

    // Vertical scroll must not dismiss Detail
    app.swipeUp()
    app.swipeDown()
    XCTAssertTrue(save.exists)

    // Horizontal swipe right from middle dismisses Detail
    app.swipeRight()
    XCTAssertTrue(card.waitForExistence(timeout: 5))
    XCTAssertFalse(save.exists)

    // Left-edge swipe right also dismisses Detail
    card.tap()
    XCTAssertTrue(app.staticTexts["body"].waitForExistence(timeout: 5))
    let start = app.coordinate(withNormalizedOffset: CGVector(dx: 0.03, dy: 0.5))
    let end = app.coordinate(withNormalizedOffset: CGVector(dx: 0.70, dy: 0.5))
    start.press(forDuration: 0.02, thenDragTo: end)
    XCTAssertTrue(card.waitForExistence(timeout: 5))
    XCTAssertFalse(save.exists)
  }

  func testRetryAndSourceIconResilience() {
    fixture("icon-demo")
    openReader()
    XCTAssertTrue(app.buttons["post-25"].waitForExistence(timeout: 6))

    // 1. Official source logo renders via /v1/sources/{id}/icon
    XCTAssertTrue(app.descendants(matching: .any)["source-logo-25"].waitForExistence(timeout: 6))

    // 2. Transient 2 state write failures auto-retry silently without error banner
    let like25 = app.buttons["like-25"]
    XCTAssertTrue(like25.waitForExistence(timeout: 5))
    fixture("fail-state/2")
    like25.tap()
    sleep(2)
    XCTAssertFalse(app.descendants(matching: .any)["state-error-banner"].exists)
    XCTAssertTrue(like25.label.contains("取消喜欢") || like25.label.contains("已喜欢"))

    // 3. Rapid toggle during retries persists FINAL state (OFF, not ON)
    fixture("fail-state/2")
    like25.tap()  // OFF
    like25.tap()  // ON
    like25.tap()  // OFF (final intent)
    sleep(2)
    XCTAssertFalse(app.descendants(matching: .any)["state-error-banner"].exists)
    app.buttons["post-25"].tap()
    let detailLike = app.buttons["detail-like"]
    XCTAssertTrue(detailLike.waitForExistence(timeout: 6))
    XCTAssertFalse(detailLike.label.contains("已喜欢"))
    app.buttons["返回"].tap()
    XCTAssertTrue(app.buttons["post-25"].waitForExistence(timeout: 5))

    // 4. Persistent 4 write failures show error banner after 3 retries exhaust, and manual retry succeeds
    fixture("fail-state/4")
    app.buttons["save-25"].tap()
    XCTAssertTrue(app.descendants(matching: .any)["state-error-banner"].waitForExistence(timeout: 6))
    app.buttons["重试"].firstMatch.tap()
    sleep(1)
    XCTAssertFalse(app.descendants(matching: .any)["state-error-banner"].exists)

    // 5. Transient 2 offline failures on refresh recover silently without offline-banner
    fixture("offline/2")
    app.buttons["刷新"].tap()
    sleep(2)
    XCTAssertFalse(app.descendants(matching: .any)["offline-banner"].exists)

    // 6. Transient 2 markRead failures auto-retry silently without error banner
    fixture("fail-state/2")
    app.buttons["post-25"].tap()
    XCTAssertTrue(app.staticTexts["body"].waitForExistence(timeout: 6))
    sleep(2)
    XCTAssertFalse(app.descendants(matching: .any)["state-error-banner"].exists)
    app.buttons["返回"].tap()
  }

  func testM5PartialOutage() {
    openReader()
    fixture("posts-down")
    app.buttons["刷新"].tap()
    let retry = app.buttons["offline-retry"]
    XCTAssertTrue(retry.waitForExistence(timeout: 6))
    XCTAssertTrue(app.buttons["post-25"].exists)
    fixture("online")
    retry.tap()
    XCTAssertTrue(retry.waitForNonExistence(timeout: 6))
  }

  func testM5ReadingShortcuts() {
    openReader()
    let first = app.buttons["post-25"]
    XCTAssertTrue(first.waitForExistence(timeout: 8))
    capture("M5-Home")
    first.press(forDuration: 1)
    let copy = app.buttons["复制标题"].firstMatch
    XCTAssertTrue(copy.waitForExistence(timeout: 5))
    capture("M5-Shortcuts")
    copy.tap()
    app.buttons["home-search"].tap()
    XCTAssertTrue(app.textFields["search-input"].waitForExistence(timeout: 5))
    XCTAssertTrue(app.keyboards.firstMatch.waitForExistence(timeout: 5))
    capture("M5-Search")
  }

  private func waitForSelected(_ element: XCUIElement, timeout: TimeInterval = 5) -> Bool {
    let deadline = Date().addingTimeInterval(timeout)
    while Date() < deadline {
      if element.exists && element.isSelected { return true }
      usleep(100_000)
    }
    return element.exists && element.isSelected
  }

  func testHomeSwipeSwitchesTabs() {
    app.launchArguments += ["-shiqu.start", "edition"]
    fixture("m3")
    openReader(selectLatest: false)
    let edition = app.buttons["tab-edition"]
    let recommend = app.buttons["tab-recommend"]
    let latest = app.buttons["tab-latest"]
    let hot = app.buttons["tab-hot"]
    XCTAssertTrue(edition.waitForExistence(timeout: 6))
    XCTAssertTrue(recommend.exists)
    XCTAssertTrue(latest.exists)
    XCTAssertTrue(hot.exists)

    // Verify 4-tab horizontal order: 精选 < 推荐 < 最新 < 热议
    XCTAssertLessThan(edition.frame.minX, recommend.frame.minX)
    XCTAssertLessThan(recommend.frame.minX, latest.frame.minX)
    XCTAssertLessThan(latest.frame.minX, hot.frame.minX)

    // Default tab is 精选
    XCTAssertTrue(waitForSelected(edition))

    // Left boundary: stay on edition
    app.swipeRight()
    XCTAssertTrue(waitForSelected(edition))

    // Swipe left: edition -> recommend -> latest -> hot
    app.swipeLeft()
    XCTAssertTrue(waitForSelected(recommend))
    XCTAssertTrue(app.buttons["post-31"].waitForExistence(timeout: 5))

    app.swipeLeft()
    XCTAssertTrue(waitForSelected(latest))
    XCTAssertTrue(app.buttons["post-32"].waitForExistence(timeout: 6))

    // Vertical scroll must not switch tabs
    app.swipeUp()
    app.swipeDown()
    XCTAssertTrue(waitForSelected(latest))

    app.swipeLeft()
    XCTAssertTrue(waitForSelected(hot))
    XCTAssertTrue(app.buttons["post-35"].waitForExistence(timeout: 6))

    // Right boundary: stay on hot
    app.swipeLeft()
    XCTAssertTrue(waitForSelected(hot))

    // Swipe right back to edition: hot -> latest -> recommend -> edition
    app.swipeRight()
    XCTAssertTrue(waitForSelected(latest))
    app.swipeRight()
    XCTAssertTrue(waitForSelected(recommend))
    app.swipeRight()
    XCTAssertTrue(waitForSelected(edition))
  }

  func testM6AIManagementAndControlledTranslation() {
    openReader()
    // 1. Default AI OFF -> opening article shows original title & tapping translate fails cleanly
    app.buttons["post-25"].tap()
    let transBtn = app.buttons["translate-title-button"]
    XCTAssertTrue(transBtn.waitForExistence(timeout: 6))
    transBtn.tap()
    XCTAssertTrue(app.staticTexts["translate-title-error"].waitForExistence(timeout: 5))
    app.buttons["返回"].tap()

    // 2. Configure provider, mock key, Model ID, endpoint, binding, and enable AI in 我的 -> AI 管理
    app.buttons["我的"].tap()
    let aiMenu = app.buttons["manage-ai"]
    XCTAssertTrue(aiMenu.waitForExistence(timeout: 6))
    aiMenu.tap()
    XCTAssertTrue(app.navigationBars["AI 管理"].waitForExistence(timeout: 6))

    app.buttons["ai-add-provider"].tap()
    let pName = app.textFields["ai-provider-name-field"]
    XCTAssertTrue(pName.waitForExistence(timeout: 5))
    pName.tap()
    pName.typeText("火山模拟")
    app.buttons["ai-provider-save"].tap()

    let provRow = app.buttons["ai-provider-火山模拟"]
    XCTAssertTrue(provRow.waitForExistence(timeout: 6))
    provRow.tap()

    // Add mock key
    app.buttons["ai-add-key"].tap()
    let kName = app.textFields["ai-key-name-field"]
    XCTAssertTrue(kName.waitForExistence(timeout: 5))
    kName.tap()
    kName.typeText("Key1")
    let kSecret = app.secureTextFields["ai-key-secret-field"]
    kSecret.tap()
    kSecret.typeText("SYNTH-UI-DEMO-KEY")
    app.buttons["ai-key-save"].tap()

    // Add model ID #1
    app.buttons["ai-add-model"].tap()
    let mField = app.textFields["ai-model-id-field"]
    XCTAssertTrue(mField.waitForExistence(timeout: 5))
    mField.tap()
    mField.typeText("doubao-lite")
    app.buttons["ai-model-save"].tap()

    // Add model ID #2 (ep endpoint)
    let addModel2 = app.buttons["ai-add-model"]
    XCTAssertTrue(addModel2.waitForExistence(timeout: 5))
    addModel2.tap()
    XCTAssertTrue(mField.waitForExistence(timeout: 5))
    mField.tap()
    mField.typeText("ep-demo-01")
    app.buttons["ai-model-save"].tap()

    // Bind Key1 -> BOTH models in one multi-select save
    let bindBtn = app.buttons["ai-add-binding"]
    scrollTo(bindBtn)
    XCTAssertTrue(bindBtn.waitForExistence(timeout: 6))
    bindBtn.tap()
    let secondModel = app.buttons["ai-bind-model-ep-demo-01"]
    XCTAssertTrue(secondModel.waitForExistence(timeout: 5))
    secondModel.tap()
    app.buttons["ai-binding-save"].tap()

    // Verify tapping "停用" on ep-demo-01 does NOT remove it and flips to "启用"
    let toggleEP = app.buttons["ai-binding-toggle-ep-demo-01"]
    scrollTo(toggleEP)
    XCTAssertTrue(toggleEP.waitForExistence(timeout: 6))
    toggleEP.tap()
    let deadline = Date().addingTimeInterval(5)
    while Date() < deadline {
      if toggleEP.label == "启用" { break }
      usleep(100_000)
    }
    XCTAssertEqual(toggleEP.label, "启用")
    XCTAssertTrue(app.buttons["ai-binding-remove-ep-demo-01"].exists)

    // Verify tapping "改优先级" opens PriorityEditSheet cleanly without crashing
    let priorityBtn = app.buttons["ai-binding-priority-ep-demo-01"]
    XCTAssertTrue(priorityBtn.waitForExistence(timeout: 5))
    priorityBtn.tap()
    XCTAssertTrue(app.navigationBars["修改优先级"].waitForExistence(timeout: 5))
    let pField = app.textFields["ai-priority-field"]
    XCTAssertTrue(pField.waitForExistence(timeout: 5))
    app.buttons["ai-priority-save"].tap()
    XCTAssertTrue(app.buttons["ai-binding-priority-ep-demo-01"].waitForExistence(timeout: 5))

    // Verify tapping "替换密钥" opens sheet and does NOT delete Key1
    let replaceKey = app.buttons["ai-key-replace-Key1"]
    app.swipeDown()
    XCTAssertTrue(replaceKey.waitForExistence(timeout: 5))
    replaceKey.tap()
    XCTAssertTrue(app.navigationBars["替换密钥"].waitForExistence(timeout: 5))
    app.buttons["取消"].tap()
    XCTAssertTrue(app.buttons["ai-key-replace-Key1"].waitForExistence(timeout: 5))

    // Return to AI 管理 and enable AI
    app.navigationBars.buttons.element(boundBy: 0).tap()
    let masterToggle = app.switches["ai-master-toggle"]
    XCTAssertTrue(masterToggle.waitForExistence(timeout: 6))
    let switchControl = masterToggle.switches.firstMatch
    if switchControl.exists {
      switchControl.tap()
    } else {
      masterToggle.coordinate(withNormalizedOffset: CGVector(dx: 0.9, dy: 0.5)).tap()
    }
    XCTAssertTrue(app.staticTexts["AI 功能"].waitForExistence(timeout: 3))
    let enabledDeadline = Date().addingTimeInterval(5)
    while Date() < enabledDeadline {
      if (masterToggle.value as? String) == "1" { break }
      usleep(100_000)
    }
    XCTAssertEqual(masterToggle.value as? String, "1")
    capture("M6-AI-Overview")

    // Re-enter provider detail and verify inline probe result appears directly below 免费探测
    provRow.tap()
    let probeBtn = app.buttons["ai-binding-probe-doubao-lite"]
    scrollTo(probeBtn)
    XCTAssertTrue(probeBtn.waitForExistence(timeout: 6))
    probeBtn.tap()
    XCTAssertTrue(app.descendants(matching: .any)["ai-binding-probe-result-doubao-lite"].waitForExistence(timeout: 6))

    // Regression: delete a model (cascading its binding) then immediately open "添加模型" without crashing
    let delModelBtn = app.buttons["ai-model-delete-ep-demo-01"]
    app.swipeDown()
    XCTAssertTrue(delModelBtn.waitForExistence(timeout: 6))
    delModelBtn.tap()
    XCTAssertTrue(delModelBtn.waitForNonExistence(timeout: 6))
    let addModelAfterDelete = app.buttons["ai-add-model"]
    XCTAssertTrue(addModelAfterDelete.waitForExistence(timeout: 5))
    addModelAfterDelete.tap()
    XCTAssertTrue(app.navigationBars["添加模型"].waitForExistence(timeout: 5))
    app.buttons["取消"].tap()
    app.navigationBars.buttons.element(boundBy: 0).tap()

    // 3. Return to article and perform controlled title translation
    app.buttons["首页"].tap()
    app.buttons["post-25"].tap()
    XCTAssertTrue(app.buttons["translate-title-button"].waitForExistence(timeout: 6))
    app.buttons["translate-title-button"].tap()
    XCTAssertTrue(app.staticTexts["ai-translated-title"].waitForExistence(timeout: 6))
    XCTAssertTrue(app.staticTexts["ai-title-meta"].waitForExistence(timeout: 5))
    capture("M6-Title-Translated")
  }

  func testV63Large() {
    // Run on the dedicated large-type simulator (simctl ui ... content_size accessibility-large).
    openReader()
    app.buttons["tab-recommend"].tap()
    XCTAssertTrue(app.buttons["more-25"].waitForExistence(timeout: 6))
    capture("V63-Large")
  }

  func testV64() {
    openReader()
    app.buttons["tab-recommend"].tap()
    let post = app.buttons["post-25"]
    XCTAssertTrue(post.waitForExistence(timeout: 6))
    for action in ["更多此类", "减少此类", "反馈质量"] {
      app.buttons["more-25"].tap()
      app.buttons[action].tap()
      XCTAssertTrue(app.buttons["more-25"].waitForExistence(timeout: 6))
    }
    post.press(forDuration: 1)
    app.buttons["屏蔽来源"].tap()
    XCTAssertTrue(post.waitForNonExistence(timeout: 6))
    capture("V64-Blocked")
    app.buttons["tab-latest"].tap()
    XCTAssertTrue(post.waitForExistence(timeout: 6))
    app.buttons["tab-recommend"].tap()
    app.buttons["recommend-style"].tap()
    app.buttons["管理推荐反馈"].tap()
    capture("V64-Manage")
    app.buttons["撤销"].firstMatch.tap()
    app.buttons["完成"].tap()
    XCTAssertTrue(post.waitForExistence(timeout: 6))
    app.buttons["more-25"].tap()
    app.buttons["屏蔽主题"].tap()
    XCTAssertTrue(post.waitForNonExistence(timeout: 6))
  }

  func testV63() {
    openReader()
    app.buttons["tab-recommend"].tap()
    let style = app.buttons["recommend-style"]
    XCTAssertTrue(style.waitForExistence(timeout: 5))
    XCTAssertTrue(style.label.contains("均衡"))
    capture("V63-Home")
    style.tap()
    app.buttons["专注"].tap()
    XCTAssertTrue(app.buttons["recommend-style"].label.contains("专注"))
    app.buttons["tab-latest"].tap()
    XCTAssertFalse(style.exists)
    app.buttons["tab-recommend"].tap()
    XCTAssertTrue(style.waitForExistence(timeout: 5))
    XCTAssertTrue(style.label.contains("专注"))
    let reason = app.buttons.matching(NSPredicate(format: "identifier BEGINSWITH 'card-recommend-reason-'")).firstMatch
    XCTAssertTrue(reason.waitForExistence(timeout: 5))
    reason.tap()
    XCTAssertTrue(app.navigationBars["推荐依据"].waitForExistence(timeout: 4))
    capture("V63-Reason")
    XCTAssertTrue(app.buttons["调整推荐"].exists)
    app.buttons["完成"].tap()
    app.buttons["post-25"].tap()
    XCTAssertTrue(app.buttons["detail-reason"].waitForExistence(timeout: 6))
    app.buttons["返回"].tap()
    XCTAssertTrue(app.buttons["post-25"].waitForExistence(timeout: 5))
  }

  func testM13LocalScore() {
    fixture("m13-local")
    openReader()
    let article = app.buttons["post-24"]
    XCTAssertTrue(article.waitForExistence(timeout: 6))
    article.tap()
    let generate = app.buttons["generate-score-button"]
    scrollTo(generate)
    generate.tap()
    let score = app.buttons["detail-score-toggle"]
    XCTAssertTrue(score.waitForExistence(timeout: 6))
    XCTAssertTrue(score.label.contains("本地"))
    let relation = app.staticTexts["SQLite · 数据库"]
    XCTAssertTrue(relation.waitForExistence(timeout: 4))
    scrollTo(relation)
    capture("M13-Local")
  }

  func testM12Fresh() {
    fixture("save-many")
    openReader()
    app.buttons["我的"].tap()
    app.buttons["interest-profile"].tap()
    let fresh = app.buttons["learn-fresh"]
    XCTAssertTrue(fresh.waitForExistence(timeout: 5))
    fresh.tap()
    app.buttons["confirm-learning"].tap()
    XCTAssertTrue(app.staticTexts["已从零开始，未导入旧记录"].waitForExistence(timeout: 5))
    capture("M12-Fresh")
  }

  func testM12Import() {
    fixture("save-many")
    openReader()
    app.buttons["我的"].tap()
    let entry = app.buttons["interest-profile"]
    XCTAssertTrue(entry.waitForExistence(timeout: 5))
    entry.tap()
    let confirm = app.buttons["confirm-learning"]
    XCTAssertTrue(confirm.waitForExistence(timeout: 5))
    XCTAssertFalse(confirm.isEnabled)
    capture("M12-Choice")
    app.buttons["learn-import"].tap()
    confirm.tap()
    let result = app.staticTexts["已导入收藏 24 篇"]
    XCTAssertTrue(result.waitForExistence(timeout: 5))
    capture("M12-Imported")
    app.terminate()
    openReader()
    app.buttons["我的"].tap()
    entry.tap()
    XCTAssertTrue(result.waitForExistence(timeout: 5))
    XCTAssertFalse(confirm.exists)
  }

  func testM11Storage() {
    fixture("m7-seed")
    openReader()
    app.buttons["我的"].tap()
    let entry = app.buttons["manage-storage"]
    scrollTo(entry)
    entry.tap()
    let clear = app.buttons["清理 AI 缓存"]
    XCTAssertTrue(clear.waitForExistence(timeout: 6))
    scrollTo(clear)
    capture("M11-Storage")
    clear.tap()
    app.buttons["确认清理"].tap()
    XCTAssertTrue(app.staticTexts["清理完成"].waitForExistence(timeout: 6))
  }

  func testM7RoutingControlsAndTaskCenter() {
    fixture("m7-seed")
    openReader()

    app.buttons["我的"].tap()
    let aiEntry = app.buttons["manage-ai"]
    scrollTo(aiEntry)
    XCTAssertTrue(aiEntry.waitForExistence(timeout: 6))
    aiEntry.tap()
    XCTAssertTrue(app.navigationBars["AI 管理"].waitForExistence(timeout: 6))

    // 1. Policies (功能与调度): verify 6 features exist and update translate policy mode
    let policiesEntry = app.buttons["ai-open-policies"]
    scrollTo(policiesEntry)
    XCTAssertTrue(policiesEntry.waitForExistence(timeout: 6))
    policiesEntry.tap()
    XCTAssertTrue(app.navigationBars["功能与调度"].waitForExistence(timeout: 6))
    for feat in ["translate", "summary", "score", "comments", "events", "edition"] {
      let row = app.buttons["ai-policy-\(feat)"]
      scrollTo(row)
      XCTAssertTrue(row.waitForExistence(timeout: 5), "Missing policy row for \(feat)")
    }
    let translateRow = app.buttons["ai-policy-translate"]
    app.swipeDown()
    XCTAssertTrue(translateRow.waitForExistence(timeout: 5))
    translateRow.tap()
    XCTAssertTrue(app.buttons["ai-policy-save"].waitForExistence(timeout: 5))
    app.buttons["ai-policy-save"].tap()
    XCTAssertTrue(app.navigationBars["功能与调度"].waitForExistence(timeout: 5))
    capture("M7-Policies")
    app.navigationBars.buttons.element(boundBy: 0).tap()

    // 2. Routing & Health events (切换与健康记录)
    let switchesEntry = app.buttons["ai-open-switches"]
    scrollTo(switchesEntry)
    XCTAssertTrue(switchesEntry.waitForExistence(timeout: 6))
    switchesEntry.tap()
    XCTAssertTrue(app.navigationBars["切换与健康记录"].waitForExistence(timeout: 6))
    XCTAssertTrue(app.buttons["ai-health-reset-all"].waitForExistence(timeout: 5))
    capture("M7-Health-Switches")
    app.navigationBars.buttons.element(boundBy: 0).tap()

    // 3. Task Center (任务中心): 6 statuses, pause bg, cancel queued, retry-safe, pending blocked
    let tasksEntry = app.buttons["ai-open-tasks"]
    scrollTo(tasksEntry)
    XCTAssertTrue(tasksEntry.waitForExistence(timeout: 6))
    tasksEntry.tap()
    XCTAssertTrue(app.navigationBars["任务中心"].waitForExistence(timeout: 6))
    for st in ["queued", "running", "succeeded", "failed", "cancelled", "pending_reconcile"] {
      XCTAssertTrue(app.buttons["ai-task-stat-\(st)"].waitForExistence(timeout: 5), "Missing stat tile \(st)")
    }

    // Pause background
    let pauseBtn = app.buttons["ai-tasks-pause-toggle"]
    XCTAssertTrue(pauseBtn.waitForExistence(timeout: 5))
    pauseBtn.tap()
    XCTAssertTrue(app.descendants(matching: .any)["ai-tasks-notice"].waitForExistence(timeout: 5))

    // Cancel queued job #901
    let cancelBtn = app.buttons["ai-job-cancel-901"]
    scrollTo(cancelBtn)
    XCTAssertTrue(cancelBtn.waitForExistence(timeout: 6))
    cancelBtn.tap()
    XCTAssertTrue(cancelBtn.waitForNonExistence(timeout: 6))

    // Pending reconcile warning exists
    let pendingLabel = app.staticTexts["ai-job-pending-907"]
    scrollTo(pendingLabel)
    XCTAssertTrue(pendingLabel.waitForExistence(timeout: 5))

    // Batch retry-safe
    app.swipeDown()
    let retrySafeBtn = app.buttons["ai-tasks-retry-safe"]
    scrollTo(retrySafeBtn)
    XCTAssertTrue(retrySafeBtn.waitForExistence(timeout: 5))
    retrySafeBtn.tap()
    XCTAssertTrue(app.descendants(matching: .any)["ai-tasks-notice"].waitForExistence(timeout: 5))
    capture("M7-Task-Center")
  }

  func testM8ChineseReadingAndSummary() {
    fixture("m8-seed")
    openReader()

    // 1. Card shows translated badge & original toggle
    let cardBadge = app.staticTexts["card-translated-badge-40"]
    XCTAssertTrue(cardBadge.waitForExistence(timeout: 6))
    let origToggle = app.buttons["card-original-toggle-40"]
    XCTAssertTrue(origToggle.waitForExistence(timeout: 5))
    origToggle.tap()
    XCTAssertEqual(origToggle.label, "看译文")
    origToggle.tap()
    XCTAssertEqual(origToggle.label, "看原文")
    capture("M8-Mixed-Card")

    // 2. Open long article with link, image, and code; verify viewport bounds, generate AI summary & collapsible check
    app.buttons["post-40"].tap()
    XCTAssertTrue(app.staticTexts["ai-translated-title"].waitForExistence(timeout: 6))
    let win = app.frame
    let back = app.buttons["返回"]
    XCTAssertTrue(back.waitForExistence(timeout: 5))
    XCTAssertGreaterThanOrEqual(back.frame.minX, 0)
    XCTAssertLessThanOrEqual(app.buttons["reading-mode-bilingual"].frame.maxX, win.maxX + 1)
    XCTAssertGreaterThanOrEqual(app.buttons["reading-mode-chinese"].frame.minX, -1)
    XCTAssertGreaterThanOrEqual(app.buttons["detail-like"].frame.minX, -1)
    XCTAssertLessThanOrEqual(app.buttons["detail-save"].frame.maxX, win.maxX + 1)
    let genSumBtn = app.buttons["generate-summary-button"]
    XCTAssertTrue(genSumBtn.waitForExistence(timeout: 6))
    genSumBtn.tap()
    XCTAssertTrue(app.staticTexts["ai-summary-short"].waitForExistence(timeout: 8))
    XCTAssertTrue(app.staticTexts["ai-summary-meta"].exists)
    let sumToggle = app.buttons["ai-summary-toggle"]
    sumToggle.tap()
    XCTAssertTrue(app.staticTexts["ai-summary-short"].waitForNonExistence(timeout: 3))
    sumToggle.tap()
    XCTAssertTrue(app.staticTexts["ai-summary-short"].waitForExistence(timeout: 3))

    // 3. Default mode is Chinese; tapping full-text translate auto-switches to Bilingual and shows segment 0 progressively
    let modeChinese = app.buttons["reading-mode-chinese"]
    let modeBilingual = app.buttons["reading-mode-bilingual"]
    XCTAssertTrue(modeChinese.isSelected)

    fixture("m8-segment-delay/900")
    fixture("m8-fail-next-segment")
    let trFullBtn = app.buttons["translate-full-button"]
    scrollTo(trFullBtn)
    trFullBtn.tap()
    XCTAssertTrue(waitForSelected(modeBilingual))

    // Segment 0 translation must appear before later segments finish
    let seg0 = app.staticTexts.matching(
      NSPredicate(format: "label CONTAINS %@", "译文：Schema Safety")
    ).firstMatch
    XCTAssertTrue(seg0.waitForExistence(timeout: 5))

    let resumeBtn = app.buttons["resume-full-translate-button"]
    XCTAssertTrue(resumeBtn.waitForExistence(timeout: 10))
    capture("M8-Partial-Resume")

    // Reset delay & simulated cooldown; switch back to Chinese first, then resume -> auto-switches to Bilingual again
    fixture("m8-segment-delay/0")
    fixture("m8-reset-health")
    modeChinese.tap()
    XCTAssertTrue(waitForSelected(modeChinese))
    resumeBtn.tap()
    XCTAssertTrue(waitForSelected(modeBilingual))
    XCTAssertTrue(app.staticTexts["full-translate-status"].waitForExistence(timeout: 8))

    // Verify code block and link remain intact
    let codeBlock = app.staticTexts.matching(
      NSPredicate(format: "label CONTAINS %@", "def migrate()")
    ).firstMatch
    scrollTo(codeBlock)
    XCTAssertTrue(codeBlock.exists)
    let linkChip = app.buttons["Official Docs"]
    scrollTo(linkChip)
    XCTAssertTrue(linkChip.exists)

    // Switch reading modes: Chinese -> Original -> Bilingual, verify persistence across app restart
    scrollTo(modeChinese)
    modeChinese.tap()
    XCTAssertTrue(waitForSelected(modeChinese))
    let modeOriginal = app.buttons["reading-mode-original"]
    modeOriginal.tap()
    modeBilingual.tap()
    XCTAssertTrue(waitForSelected(modeBilingual))
    capture("M8-Bilingual-Reader")

    // 4. Submit local feedback & verify clear
    let fbBtn = app.buttons["ai-feedback-button"]
    scrollTo(fbBtn)
    fbBtn.tap()
    let noteField = app.textFields["ai-feedback-note-field"]
    if noteField.waitForExistence(timeout: 5) {
      noteField.tap()
      noteField.typeText("测试反馈仅存本地")
    } else {
      let noteView = app.textViews["ai-feedback-note-field"]
      XCTAssertTrue(noteView.waitForExistence(timeout: 5))
      noteView.tap()
      noteView.typeText("测试反馈仅存本地")
    }
    app.buttons["ai-feedback-submit"].tap()
    XCTAssertTrue(app.staticTexts["ai-feedback-message"].waitForExistence(timeout: 6))
    capture("M8-Feedback-Sheet")
    let clearPostFb = app.buttons["ai-feedback-clear-post"]
    scrollTo(clearPostFb)
    clearPostFb.tap()
    app.buttons["关闭"].tap()

    // Verify reading mode preference persists across app relaunch
    app.terminate()
    app.launch()
    selectLatestTab()
    XCTAssertTrue(app.buttons["post-40"].waitForExistence(timeout: 8))
    app.buttons["post-40"].tap()
    let modeBilingualAfter = app.buttons["reading-mode-bilingual"]
    XCTAssertTrue(modeBilingualAfter.waitForExistence(timeout: 6))
    XCTAssertTrue(modeBilingualAfter.isSelected)
    // Reset reading mode back to default Chinese for subsequent tests
    app.buttons["reading-mode-chinese"].tap()
    app.buttons["返回"].tap()

    // 5. Excerpt-only post (post-41) summary shows explicit "基于摘录" label
    let post41 = app.buttons["post-41"]
    scrollTo(post41)
    post41.tap()
    let genSum41 = app.buttons["generate-summary-button"]
    XCTAssertTrue(genSum41.waitForExistence(timeout: 6))
    genSum41.tap()
    XCTAssertTrue(app.staticTexts["ai-summary-meta"].waitForExistence(timeout: 8))
    XCTAssertTrue(app.staticTexts["ai-summary-meta"].label.contains("基于摘录"))
    capture("M8-Excerpt-Summary")
    app.buttons["返回"].tap()

    // 6. Offline continue reading from cached detail
    fixture("offline")
    let post40Again = app.buttons["post-40"]
    if !post40Again.isHittable { app.swipeDown() }
    post40Again.tap()
    XCTAssertTrue(app.descendants(matching: .any)["detail-offline-banner"].waitForExistence(timeout: 12))
    capture("M8-Offline-Detail")
    fixture("online")
  }

  func testM9RecommendDiscussionAndEvents() {
    fixture("m9-seed")
    openReader()

    // 1. Recommend tab shows rationale, max 2 tags, low-score promo excluded, event cluster folded
    let recTab = app.buttons["tab-recommend"]
    XCTAssertTrue(recTab.waitForExistence(timeout: 6))
    recTab.tap()

    let reason = app.buttons["card-recommend-reason-61"]
    XCTAssertTrue(reason.waitForExistence(timeout: 8))
    XCTAssertTrue(app.staticTexts["card-tag-61-0"].exists)
    XCTAssertTrue(app.staticTexts["card-tag-61-1"].exists)
    XCTAssertFalse(app.staticTexts["card-tag-61-2"].exists)
    // Folded post 62 and low-score promo post 63 must not appear as top-level recommend cards
    XCTAssertFalse(app.buttons["post-62"].exists)
    XCTAssertFalse(app.buttons["post-63"].exists)
    let eventBtn = app.buttons["card-event-61"]
    XCTAssertTrue(eventBtn.waitForExistence(timeout: 6))
    capture("M9-Recommend-Card")

    // 2. Latest tab still displays low-score promo post 63 & unclustered post 62
    app.buttons["tab-latest"].tap()
    XCTAssertTrue(app.buttons["post-63"].waitForExistence(timeout: 6))
    XCTAssertTrue(app.buttons["post-62"].waitForExistence(timeout: 6))

    // 3. Open post 61 detail: verify 3-mode title control, score card, authorized comments (no likes shown), translate & dissent overview
    app.buttons["tab-recommend"].tap()
    XCTAssertTrue(app.buttons["post-61"].waitForExistence(timeout: 6))
    app.buttons["post-61"].tap()
    // Default Chinese mode: translated title shown, original title hidden
    XCTAssertTrue(app.staticTexts["ai-translated-title"].waitForExistence(timeout: 6))
    XCTAssertEqual(app.staticTexts["ai-translated-title"].label, "Radio Globe 新增城市搜索功能")
    XCTAssertFalse(app.staticTexts["ai-original-title"].exists)
    // Switch to Original mode: original title shown, translated title hidden
    app.buttons["reading-mode-original"].tap()
    XCTAssertTrue(app.staticTexts["detail-original-title"].waitForExistence(timeout: 4))
    XCTAssertFalse(app.staticTexts["ai-translated-title"].exists)
    // Switch to Bilingual mode: BOTH original and translated titles shown
    app.buttons["reading-mode-bilingual"].tap()
    XCTAssertTrue(app.staticTexts["ai-original-title"].waitForExistence(timeout: 4))
    XCTAssertTrue(app.staticTexts["ai-translated-title"].waitForExistence(timeout: 4))
    // Switch back to Chinese mode for clean state
    app.buttons["reading-mode-chinese"].tap()
    XCTAssertFalse(app.staticTexts["ai-original-title"].exists)
    // Like and Save post 61 so we can verify translated title in Likes and Saves lists
    app.buttons["detail-like"].tap()
    app.buttons["detail-save"].tap()

    let scoreToggle = app.buttons["detail-score-toggle"]
    scrollTo(scoreToggle)
    XCTAssertTrue(scoreToggle.waitForExistence(timeout: 6))
    scoreToggle.tap()
    XCTAssertTrue(app.buttons["detail-score-feedback"].waitForExistence(timeout: 4))
    capture("M9-Detail-Score")

    let commentsSection = app.descendants(matching: .any)["detail-comments-section"]
    scrollTo(commentsSection)
    XCTAssertTrue(commentsSection.waitForExistence(timeout: 6))
    XCTAssertTrue(app.staticTexts["comments-signal-badge"].exists)
    XCTAssertFalse(app.staticTexts["comment-likes-c6101"].exists)

    let trCommentsBtn = app.buttons["comments-translate-button"]
    scrollTo(trCommentsBtn)
    trCommentsBtn.tap()
    let trResult = app.staticTexts.matching(
      NSPredicate(format: "label CONTAINS %@", "中译评论：")
    ).firstMatch
    XCTAssertTrue(trResult.waitForExistence(timeout: 8))

    let ovBtn = app.buttons["comments-overview-button"]
    scrollTo(ovBtn)
    ovBtn.tap()
    XCTAssertTrue(app.descendants(matching: .any)["comments-overview-card"].waitForExistence(timeout: 8))
    capture("M9-Detail-Discussion")
    app.buttons["返回"].tap()

    // 3b. Verify translated title appears in Saves and Likes lists, and entering Detail keeps translated title
    app.buttons["收藏"].tap()
    let saved61 = app.buttons["saved-post-61"]
    XCTAssertTrue(saved61.waitForExistence(timeout: 6))
    XCTAssertTrue(saved61.label.contains("Radio Globe 新增城市搜索功能"))
    saved61.tap()
    XCTAssertTrue(app.staticTexts["ai-translated-title"].waitForExistence(timeout: 6))
    app.buttons["返回"].tap()

    app.buttons["我的"].tap()
    let likesMenu = app.buttons["menu-likes"]
    scrollTo(likesMenu)
    likesMenu.tap()
    let liked61 = app.buttons["collection-post-61"]
    XCTAssertTrue(liked61.waitForExistence(timeout: 6))
    XCTAssertTrue(liked61.label.contains("Radio Globe 新增城市搜索功能"))
    app.navigationBars.buttons.element(boundBy: 0).tap()
    app.buttons["首页"].tap()

    // 4. Open EventClusterView, verify translated member title, bookmark member 62, split cluster
    let eventLink = app.buttons["card-event-61"]
    XCTAssertTrue(eventLink.waitForExistence(timeout: 6))
    eventLink.tap()
    XCTAssertTrue(app.navigationBars["事件聚合"].waitForExistence(timeout: 6))
    XCTAssertTrue(app.staticTexts["Radio Globe 新增城市搜索功能"].waitForExistence(timeout: 5))
    let save62 = app.buttons["event-member-save-62"]
    XCTAssertTrue(save62.waitForExistence(timeout: 5))
    save62.tap()
    capture("M9-Event-Cluster")
    let splitBtn = app.buttons["event-split-button"]
    scrollTo(splitBtn)
    splitBtn.tap()
    XCTAssertTrue(app.buttons["tab-recommend"].waitForExistence(timeout: 8))
    XCTAssertTrue(app.buttons["post-62"].waitForExistence(timeout: 8))
    XCTAssertFalse(app.buttons["card-event-61"].exists)
    capture("M9-After-Split")
  }

  private func beijingDateKey(offsetDays: Int) -> String {
    let tz = TimeZone(identifier: "Asia/Shanghai")!
    var cal = Calendar(identifier: .gregorian)
    cal.timeZone = tz
    let date = cal.date(byAdding: .day, value: offsetDays, to: Date()) ?? Date()
    let fmt = DateFormatter()
    fmt.calendar = cal
    fmt.timeZone = tz
    fmt.dateFormat = "yyyy-MM-dd"
    return fmt.string(from: date)
  }

  func testM10DailyEditionAndFallback() {
    app.launchArguments += ["-shiqu.start", "edition", "-brief.default", "daily"]
    fixture("m10-seed")
    openReader(selectLatest: false)

    // 1. Default landing on 精选; no prototype switcher / duration filter / notification UI
    let editionTab = app.buttons["tab-edition"]
    XCTAssertTrue(editionTab.waitForExistence(timeout: 8))
    XCTAssertTrue(waitForSelected(editionTab))
    XCTAssertFalse(app.staticTexts["现在想读多久？"].exists)
    XCTAssertFalse(app.staticTexts["现在想读多久"].exists)
    XCTAssertFalse(app.buttons["A · 封面杂志"].exists)
    XCTAssertFalse(app.buttons["B · 速览目录"].exists)
    XCTAssertFalse(app.buttons["C · 按时间选"].exists)
    XCTAssertFalse(app.buttons["模拟切换"].exists)
    XCTAssertFalse(app.alerts.firstMatch.exists)

    // 2. Edition A Cover Magazine: yellow 01 ribbon, hero cover, 入选理由, 02+ compact numbering
    XCTAssertTrue(app.staticTexts["edition-ribbon-01"].waitForExistence(timeout: 8))
    XCTAssertTrue(app.descendants(matching: .any)["cover"].waitForExistence(timeout: 8))
    XCTAssertTrue(app.descendants(matching: .any)["edition-reason-1"].exists)
    let progress = app.staticTexts["edition-progress"]
    XCTAssertTrue(progress.waitForExistence(timeout: 6))
    XCTAssertTrue(progress.label.contains("已读 0/4"), "Unexpected progress: \(progress.label)")
    XCTAssertTrue(app.staticTexts["edition-num-02"].waitForExistence(timeout: 5))
    capture("M10-Edition-Cover")

    // Bookmark toggle on lead item
    let saveLead = app.buttons["edition-save-1"]
    XCTAssertTrue(saveLead.waitForExistence(timeout: 5))
    saveLead.tap()
    let savedPredicate = NSPredicate(format: "label == %@", "取消收藏")
    expectation(for: savedPredicate, evaluatedWith: saveLead)
    waitForExpectations(timeout: 5)

    // Event cluster expansion on compact item 02
    let eventBtn = app.buttons["edition-event-2"]
    scrollTo(eventBtn)
    XCTAssertTrue(eventBtn.waitForExistence(timeout: 6))
    eventBtn.tap()
    XCTAssertTrue(app.navigationBars["事件聚合"].waitForExistence(timeout: 6))
    app.navigationBars.buttons.element(boundBy: 0).tap()
    XCTAssertTrue(app.staticTexts["edition-progress"].waitForExistence(timeout: 6))

    // 3. Detail read progress updates 0/4 -> 1/4 immediately and persists across relaunch
    app.swipeDown()
    let leadItem = app.buttons["edition-item-1"]
    XCTAssertTrue(leadItem.waitForExistence(timeout: 6))
    leadItem.tap()
    XCTAssertTrue(app.staticTexts["body"].waitForExistence(timeout: 6))
    sleep(1)
    app.buttons["返回"].tap()
    let progressAfter = app.staticTexts["edition-progress"]
    XCTAssertTrue(progressAfter.waitForExistence(timeout: 6))
    XCTAssertTrue(progressAfter.label.contains("已读 1/4"), "Expected 1/4, got: \(progressAfter.label)")

    // Relaunch persistence (keep cache off or on — server read_history persists)
    app.terminate()
    openReader(selectLatest: false)
    let progressRelaunch = app.staticTexts["edition-progress"]
    XCTAssertTrue(progressRelaunch.waitForExistence(timeout: 8))
    XCTAssertTrue(progressRelaunch.label.contains("已读 1/4"), "Expected persisted 1/4, got: \(progressRelaunch.label)")

    // 4. 30-day archive, expired article link & weak-network archive failure guard
    let yesterdayKey = beijingDateKey(offsetDays: -1)
    let twoDaysAgoKey = beijingDateKey(offsetDays: -2)

    let archiveBtn = app.buttons["edition-archive-button"]
    XCTAssertTrue(archiveBtn.waitForExistence(timeout: 6))
    archiveBtn.tap()
    XCTAssertTrue(app.navigationBars["往期精选"].waitForExistence(timeout: 6))
    let yesterdayRow = app.buttons["edition-archive-row-\(yesterdayKey)"]
    XCTAssertTrue(yesterdayRow.waitForExistence(timeout: 6))
    yesterdayRow.tap()

    XCTAssertTrue(app.buttons["edition-back-today"].waitForExistence(timeout: 6))
    XCTAssertTrue(app.descendants(matching: .any)["edition-expired-1"].waitForExistence(timeout: 6))
    let openOrigin = app.buttons["edition-open-origin-1"]
    XCTAssertTrue(openOrigin.waitForExistence(timeout: 5))
    capture("M10-Edition-Archive")
    openOrigin.tap()
    let closeSafari = app.buttons.matching(NSPredicate(format: "label IN {'Done','完成','Close','关闭'}")).firstMatch
    XCTAssertTrue(closeSafari.waitForExistence(timeout: 10))
    closeSafari.tap()
    XCTAssertTrue(app.buttons["edition-back-today"].waitForExistence(timeout: 6))

    // Return to today, then trigger weak-network failure for uncached archive date (-2)
    app.buttons["edition-back-today"].tap()
    XCTAssertTrue(app.staticTexts["edition-ribbon-01"].waitForExistence(timeout: 6))
    fixture("m10-archive-fail")
    app.buttons["edition-archive-button"].tap()
    XCTAssertTrue(app.navigationBars["往期精选"].waitForExistence(timeout: 6))
    let twoDaysRow = app.buttons["edition-archive-row-\(twoDaysAgoKey)"]
    XCTAssertTrue(twoDaysRow.waitForExistence(timeout: 6))
    twoDaysRow.tap()
    // Weak-network guard: MUST show archive error and NEVER display today's hero cover
    XCTAssertTrue(app.descendants(matching: .any)["edition-archive-error"].waitForExistence(timeout: 8))
    XCTAssertFalse(app.descendants(matching: .any)["edition-lead-hero-card"].exists)
    XCTAssertFalse(app.staticTexts["edition-ribbon-01"].exists)

    fixture("online")
    app.buttons["edition-retry-button"].tap()
    XCTAssertTrue(app.staticTexts["edition-ribbon-01"].waitForExistence(timeout: 6))
    app.buttons["edition-back-today"].tap()
    XCTAssertTrue(app.buttons["edition-archive-button"].waitForExistence(timeout: 6))

    // 5. Bad-image (502) degrades lead gracefully without blocking reading
    fixture("m10-bad-image")
    app.buttons["刷新"].tap()
    XCTAssertTrue(app.descendants(matching: .any)["edition-lead-text-card"].waitForExistence(timeout: 8))
    XCTAssertTrue(app.staticTexts["edition-ribbon-01"].exists)
    app.buttons["edition-item-1"].tap()
    XCTAssertTrue(app.staticTexts["body"].waitForExistence(timeout: 6))
    app.buttons["返回"].tap()

    // 6. No-image text lead card
    fixture("m10-noimage")
    app.buttons["刷新"].tap()
    XCTAssertTrue(app.descendants(matching: .any)["edition-lead-text-card"].waitForExistence(timeout: 8))
    XCTAssertTrue(app.staticTexts["edition-ribbon-01"].exists)
    capture("M10-Edition-NoImage")

    // 7. Empty published edition explanation & jump actions
    fixture("m10-empty")
    app.buttons["刷新"].tap()
    XCTAssertTrue(app.descendants(matching: .any)["edition-empty-card"].waitForExistence(timeout: 8))
    XCTAssertTrue(app.staticTexts["edition-empty-reason"].exists)
    XCTAssertTrue(app.buttons["edition-jump-recommend"].exists)
    XCTAssertTrue(app.buttons["edition-jump-latest"].exists)
    capture("M10-Edition-Empty")

    // 8. AI-off fallback: local_rule badge, cached translation & original comments remain readable
    fixture("m10-fallback")
    app.buttons["刷新"].tap()
    XCTAssertTrue(app.staticTexts["edition-local-rule-badge"].waitForExistence(timeout: 8))
    capture("M10-Edition-Fallback")
    app.buttons["edition-item-1"].tap()
    XCTAssertTrue(app.staticTexts["ai-translated-title"].waitForExistence(timeout: 6))
    let commentsSec = app.descendants(matching: .any)["detail-comments-section"]
    scrollTo(commentsSec)
    XCTAssertTrue(commentsSec.waitForExistence(timeout: 6))
    app.buttons["返回"].tap()
  }
}

extension ReadingTests {
  private func readingAPI(_ path: String, token: String? = nil, method: String = "GET",
                          body: [String: String]? = nil) async throws -> [String: Any] {
    var req = URLRequest(url: URL(string: "http://127.0.0.1:8766/v1/" + path)!)
    req.httpMethod = method
    if let token { req.setValue("Bearer " + token, forHTTPHeaderField: "Authorization") }
    if let body {
      req.setValue("application/json", forHTTPHeaderField: "Content-Type")
      req.httpBody = try JSONEncoder().encode(body)
    }
    let (data, response) = try await URLSession.shared.data(for: req)
    XCTAssertEqual((response as? HTTPURLResponse)?.statusCode, 200, path)
    return try XCTUnwrap(JSONSerialization.jsonObject(with: data) as? [String: Any])
  }

  private func enableReading() async throws -> String {
    let login = try await readingAPI("login", method: "POST", body: [
      "name": "tester", "password": "Disposable-123", "device": "ReadingObserver"
    ])
    let token = try XCTUnwrap(login["token"] as? String)
    _ = try await readingAPI("interests", token: token, method: "PUT", body: ["choice": "fresh"])
    return token
  }

  @MainActor
  func testV55Foreground() async throws {
    let token = try await enableReading()
    openReader()
    let path = "reading-sessions?post_id=25"
    let initial = try await readingAPI(path, token: token)
    XCTAssertEqual(initial["count"] as? Int, 0)
    let start = ContinuousClock.now
    app.buttons["post-25"].tap()
    XCTAssertTrue(app.staticTexts["body"].waitForExistence(timeout: 5))
    print("V55 foreground 20s")
    try await Task.sleep(until: start + .seconds(20), clock: .continuous)
    XCUIDevice.shared.press(.home)
    XCTAssertTrue(app.wait(for: .runningBackground, timeout: 5))
    print("V55 background 60s")
    try await Task.sleep(for: .seconds(60))
    let checkpoint = try await readingAPI(path, token: token)
    print("V55 background checkpoint", checkpoint)
    XCTAssertEqual(try XCTUnwrap(checkpoint["active_ms"] as? Int), 20000, accuracy: 1000)
    let resume = ContinuousClock.now
    app.activate()
    print("V55 foreground 11s")
    try await Task.sleep(until: resume + .seconds(11), clock: .continuous)
    app.buttons["返回"].firstMatch.tap()
    XCTAssertTrue(app.buttons["post-25"].waitForExistence(timeout: 5))
    let stats = try await readingAPI(path, token: token)
    print("V55 readback", stats)
    XCTAssertEqual(stats["count"] as? Int, 1)
    let ms = try XCTUnwrap(stats["active_ms"] as? Int)
    // XCUITest waits for animations and synthesizes taps on both sides of each sleep.
    XCTAssertEqual(ms, 31000, accuracy: 1000)
  }

  @MainActor
  func testV55Progress() async throws {
    let token = try await enableReading()
    openReader()
    app.buttons["post-25"].tap()
    XCTAssertTrue(app.staticTexts["body"].waitForExistence(timeout: 5))
    app.swipeUp()
    try await Task.sleep(for: .seconds(3))
    app.buttons["返回"].firstMatch.tap()
    XCTAssertTrue(app.buttons["post-25"].waitForExistence(timeout: 5))
    let stats = try await readingAPI("reading-sessions?post_id=25", token: token)
    print("V55 progress", stats)
    let latest = try XCTUnwrap(stats["latest"] as? [String: Any])
    XCTAssertEqual(latest["scene"] as? String, "latest")
    XCTAssertEqual(latest["progress"] as? Int, 100)
  }

  @MainActor
  func testV55Share() async throws {
    fixture("reading-link")
    let token = try await enableReading()
    openReader()
    let first = app.buttons["post-25"]
    for action in ["cancel", "copy", "send"] {
      XCTAssertTrue(first.waitForExistence(timeout: 5))
      first.press(forDuration: 1)
      app.buttons["分享原文"].firstMatch.tap()
      switch action {
      case "cancel":
        let close = app.buttons["header.closeButton"]
        XCTAssertTrue(close.waitForExistence(timeout: 5))
        close.tap()
      case "copy":
        let copy = app.cells.matching(NSPredicate(format: "label IN {'拷贝','复制','Copy'}")).firstMatch
        XCTAssertTrue(copy.waitForExistence(timeout: 5))
        copy.tap()
      default:
        let receiver = app.descendants(matching: .any)["本机测试接收"].firstMatch
        XCTAssertTrue(receiver.waitForExistence(timeout: 5))
        receiver.tap()
      }
      try await Task.sleep(for: .seconds(1))
      let stats = try await readingAPI("reading-sessions?post_id=25", token: token)
      print("V55 share", action, stats)
      XCTAssertEqual(stats["shares"] as? Int, action == "send" ? 1 : 0)
      XCTAssertEqual(stats["count"] as? Int, 0)
    }
  }

  @MainActor
  func testV55QuickExitAndOfflineOriginal() async throws {
    fixture("reading-link")
    let token = try await enableReading()
    openReader()
    let first = app.buttons["post-25"]
    let path = "reading-sessions?post_id=25"
    XCTAssertTrue(first.waitForExistence(timeout: 5))
    first.tap()
    XCTAssertTrue(app.staticTexts["body"].waitForExistence(timeout: 5))
    app.buttons["返回"].firstMatch.tap()
    XCTAssertTrue(first.waitForExistence(timeout: 5))
    let quick = try await readingAPI(path, token: token)
    XCTAssertEqual(quick["count"] as? Int, 0)

    fixture("offline")
    first.tap()
    XCTAssertTrue(app.descendants(matching: .any)["detail-offline-banner"].waitForExistence(timeout: 5))
    try await Task.sleep(for: .seconds(4))
    let original = app.buttons["open-original"]
    scrollTo(original)
    original.tap()
    let close = app.buttons.matching(NSPredicate(format: "label IN {'Done','完成','Close','关闭'}")).firstMatch
    XCTAssertTrue(close.waitForExistence(timeout: 10))
    close.tap()
    app.buttons["返回"].firstMatch.tap()
    XCTAssertTrue(first.waitForExistence(timeout: 5))
    fixture("online")
    try await Task.sleep(for: .seconds(2))
    let after = try await readingAPI(path, token: token)
    print("V55 quick exit and offline", after)
    XCTAssertEqual(after["count"] as? Int, 0)
  }
}

extension ReadingTests {
  @MainActor
  func testV57Profile() async throws {
    fixture("m13-local")
    let token = try await enableReading()
    _ = try await readingAPI("posts/24/state", token: token, method: "PUT", body: ["liked": "true"])
    openReader(selectLatest: false)
    app.buttons["我的"].tap()
    app.buttons["interest-profile"].tap()
    let add = app.buttons["add-interest"]
    XCTAssertTrue(add.waitForExistence(timeout: 5))
    add.tap()
    let name = app.textFields["interest-name"]
    XCTAssertTrue(name.waitForExistence(timeout: 4))
    name.tap()
    name.typeText("SQLite")
    app.buttons["save-interest"].tap()
    let chip = app.buttons["topic-SQLite"]
    XCTAssertTrue(chip.waitForExistence(timeout: 5))
    chip.tap()
    XCTAssertTrue(app.buttons["increase-strength"].waitForExistence(timeout: 4))
    app.buttons["increase-strength"].tap()
    app.buttons["save-interest"].tap()
    XCTAssertTrue(app.buttons["save-interest"].waitForNonExistence(timeout: 5))
    app.terminate()
    openReader(selectLatest: false)
    app.buttons["我的"].tap()
    app.buttons["interest-profile"].tap()
    XCTAssertTrue(chip.waitForExistence(timeout: 5))
    XCTAssertTrue(chip.label.contains("85"))
    XCTAssertTrue(app.buttons["inferred-entity-SQLite"].waitForExistence(timeout: 5))
    capture("V57-Profile")
    app.buttons["inferred-entity-SQLite"].tap()
    XCTAssertTrue(app.staticTexts["喜欢 1 次"].waitForExistence(timeout: 5))
    capture("V57-Basis")
  }
}

extension ReadingTests {
  @MainActor
  func testV58Controls() async throws {
    _ = try await enableReading()
    openReader(selectLatest: false)
    app.buttons["我的"].tap()
    app.buttons["interest-profile"].tap()
    let pause = app.buttons["暂停学习"]
    XCTAssertTrue(pause.waitForExistence(timeout: 5))
    pause.tap()
    XCTAssertTrue(app.buttons["恢复学习"].waitForExistence(timeout: 5))
    capture("V58-Paused")
    app.buttons["恢复学习"].tap()
    XCTAssertTrue(pause.waitForExistence(timeout: 5))
    app.buttons["关闭个性化"].tap()
    XCTAssertTrue(app.buttons["启用个性化"].waitForExistence(timeout: 5))
    app.buttons["启用个性化"].tap()
    XCTAssertTrue(pause.waitForExistence(timeout: 5))
    let reset = app.buttons["重置画像"]
    scrollTo(reset)
    reset.tap()
    app.buttons["确认重置"].tap()
    XCTAssertTrue(app.staticTexts["已重置画像"].waitForExistence(timeout: 5))
    capture("V58-Reset")
  }
}

extension ReadingTests {
  @MainActor
  func testV59Stats() async throws {
    let token = try await enableReading()
    for post in 21...24 {
      _ = try await readingAPI("reading-sessions/" + UUID().uuidString, token: token,
        method: "PUT", body: ["post_id": String(post), "active_ms": "15000", "scene": "latest"])
    }
    _ = try await readingAPI("posts/21/state", token: token, method: "PUT", body: ["saved": "true"])
    openReader(selectLatest: false)
    app.buttons["我的"].tap()
    capture("V59-Account")
    let stats = app.buttons["reading-stats"]
    XCTAssertTrue(stats.waitForExistence(timeout: 5))
    stats.tap()
    XCTAssertTrue(app.staticTexts["25%"].waitForExistence(timeout: 5))
    XCTAssertTrue(app.staticTexts["1 分钟"].waitForExistence(timeout: 3))
    capture("V59-Week")
    app.buttons["近 30 天"].tap()
    XCTAssertTrue(app.staticTexts["25%"].waitForExistence(timeout: 5))
    XCTAssertTrue(app.staticTexts["近 30 天趋势"].waitForExistence(timeout: 3))
    capture("V59-Month")
    let calendar = app.staticTexts["年度活跃日历"]
    scrollTo(calendar)
    XCTAssertTrue(calendar.isHittable)
    capture("V59-Calendar")
  }
}

extension ReadingTests {
  @MainActor
  func testV59EmptyLarge() async throws {
    _ = try await enableReading()
    // Set the simulator content size with simctl before launch (see the V59 evidence).
    openReader(selectLatest: false)
    app.buttons["我的"].tap()
    let link = app.buttons["reading-stats"]
    scrollTo(link)
    link.tap()
    XCTAssertTrue(app.staticTexts["暂无数据"].firstMatch.waitForExistence(timeout: 5))
    capture("V59-Large")
  }
}

extension ReadingTests {
  @MainActor
  func testV59Recovery() async throws {
    _ = try await enableReading()
    openReader(selectLatest: false)
    app.buttons["我的"].tap()
    fixture("offline")
    defer { fixture("online") }
    app.buttons["reading-stats"].tap()
    let retry = app.buttons["读取失败，重新加载"]
    XCTAssertTrue(retry.waitForExistence(timeout: 8))
    capture("V59-Retry")
    fixture("online")
    retry.tap()
    XCTAssertTrue(app.staticTexts["暂无数据"].firstMatch.waitForExistence(timeout: 5))
    app.navigationBars.buttons.firstMatch.tap()
    XCTAssertTrue(app.buttons["interest-profile"].waitForExistence(timeout: 5))
    fixture("offline")
    app.buttons["interest-profile"].tap()
    let again = app.buttons["重新查看"]
    XCTAssertTrue(again.waitForExistence(timeout: 8))
    fixture("online")
    again.tap()
    XCTAssertTrue(app.buttons["add-interest"].waitForExistence(timeout: 5))
    capture("V58-Recovered")
    let export = app.buttons["导出兴趣数据"]
    scrollTo(export)
    export.tap()
    XCTAssertTrue(app.buttons["分享或保存文本"].waitForExistence(timeout: 5))
    capture("V58-Export")
  }
}

extension ReadingTests {
  func testV63RememberOrPin() {
    app.launchArguments += ["-shiqu.start", "last"]
    openReader()
    app.buttons["tab-recommend"].tap()
    XCTAssertTrue(app.buttons["post-25"].waitForExistence(timeout: 6))
    app.swipeUp()
    app.buttons["tab-recommend"].tap()
    XCTAssertTrue(waitUntilHittable(app.buttons["post-25"]))
    app.terminate()
    openReader(selectLatest: false)
    XCTAssertTrue(waitForSelected(app.buttons["tab-recommend"]))
    app.terminate()
    app.launchArguments = ["-shiqu.start", "hot"]
    openReader(selectLatest: false)
    XCTAssertTrue(waitForSelected(app.buttons["tab-hot"]))
    XCTAssertFalse(app.buttons["recommend-style"].exists)
  }
}
