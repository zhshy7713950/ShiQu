import SwiftUI

struct ServiceStatus: Decodable {
  let last_success: Int?
  let total: Int
  let enabled: Int
  let failing: Int
}

struct ContentBlock: Codable {
  let type: String
  let text: String?
  let level: Int?
  let url: String?
  let alt: String?
}

struct Discussion: Codable {
  let source: String
  let url: String
  let kind: String
  let reply_count: Int?
}

struct Post: Codable, Identifiable {
  let id: Int
  let title, body, author, source, topic: String
  let published: Int?
  let collected: Int?
  let image, link: String?
  let excerpt: String?
  let content_kind: String?
  let content_note: String?
  let blocks: [ContentBlock]?
  let discussions: [Discussion]?
  let read_at: Int?
  let liked: Bool?
  let saved: Bool?
  let saved_at: Int?
  let folder_id: Int?
  let post_kind: String?
  let discussion_url: String?
  let reply_count: Int?
  let score: Int?
  var date: Date { Date(timeIntervalSince1970: Double(published ?? collected ?? 0)) }
}

struct Page: Decodable {
  let items: [Post]
  let snapshot: Int
  let next: String?
  let mode: String?
  let all_hidden: Bool?
}

@main
struct ShiquApp: App {
  @StateObject private var session = Session()
  var body: some Scene {
    WindowGroup {
      if let reader = session.reader {
        AuthenticatedRoot(session: session, reader: reader)
      } else {
        Login(session: session)
      }
    }
  }
}

private struct AuthenticatedRoot: View {
  @ObservedObject var session: Session
  let reader: Reader
  @StateObject private var store: LibraryStore
  @State private var selectedTab = 0

  init(session: Session, reader: Reader) {
    self.session = session
    self.reader = reader
    _store = StateObject(wrappedValue: LibraryStore(reader: reader))
  }

  var body: some View {
    TabView(selection: $selectedTab) {
      NavigationStack {
        Home(reader: reader, store: store)
      }
      .tag(0)
      .tabItem { Label("首页", systemImage: "house.fill") }

      NavigationStack {
        DiscoverView(reader: reader, store: store, selectedTab: $selectedTab)
      }
      .tag(1)
      .tabItem { Label("发现", systemImage: "safari") }

      NavigationStack {
        SavesView(reader: reader, store: store)
      }
      .tag(2)
      .tabItem { Label("收藏", systemImage: "bookmark") }

      NavigationStack {
        Account(session: session, reader: reader, store: store, selectedTab: $selectedTab)
      }
      .tag(3)
      .tabItem { Label("我的", systemImage: "person") }
    }
    .tint(.primary)
    .task { await store.refreshOverview() }
  }
}

struct Home: View {
  let reader: Reader
  @ObservedObject var store: LibraryStore
  @State private var posts: [Post] = []
  @State private var cursor: String?
  @State private var snapshot: Int?
  @State private var pending = 0
  @State private var loading = false
  @State private var failed = false
  @State private var updateError = false
  @State private var mode = "latest"
  @State private var allHidden = false
  @State private var generation = 0

  @State private var status = ""
  @State private var importing = false
  @State private var lastSuccess: Int?
  @State private var lastSyncedAt: Int?
  @State private var offlineReason: String?
  @State private var showingCache = false
  @Environment(\.dynamicTypeSize) private var dynamicTypeSize

  private let modes = [
    ("recommend", "推荐"),
    ("latest", "最新"),
    ("hot", "热议"),
  ]

  func loadStatus() async {
    if let s: ServiceStatus = try? await reader.load("/v1/status") {
      lastSuccess = s.last_success
    }
  }

  func importFeed() async {
    importing = true
    defer { importing = false }
    status = "正在更新…"
    do {
      let added: Int = try await reader.load("/v1/refresh", method: "POST")
      status = added == 0 ? "没有新增" : "新增 \(added) 条"
      await loadStatus()
      await store.loadChannels()
      await fetch()
    } catch let error as ServiceFailure {
      status = error.detail
    } catch { status = "订阅更新失败" }
  }

  enum Load {
    case refresh, accept
    case next(String)
  }

  func switchMode(_ nextMode: String) async {
    guard nextMode != mode else { return }
    mode = nextMode
    generation += 1
    posts = []
    cursor = nil
    snapshot = nil
    pending = 0
    failed = false
    allHidden = false
    offlineReason = nil
    showingCache = false
    restoreCachedMode(nextMode)
    await fetch(snapshot == nil ? .accept : .refresh)
  }

  func checkUpdates(_ current: Int, for targetMode: String, gen: Int) async throws {
    let count: Int = try await reader.load("/v1/updates?after=\(current)&mode=\(targetMode)")
    if snapshot == current && generation == gen {
      pending = count
      updateError = false
      offlineReason = nil
      showingCache = false
      store.clearError()
    }
  }

  private func persistCache(_ activeMode: String) {
    guard let snap = snapshot else { return }
    let nowTS = Int(Date().timeIntervalSince1970)
    lastSyncedAt = nowTS
    FeedCache.save(
      items: posts,
      snapshot: snap,
      next: cursor,
      allHidden: allHidden,
      mode: activeMode,
      server: reader.base.absoluteString,
      token: reader.token,
      syncedAt: nowTS
    )
  }

  private func restoreCachedMode(_ targetMode: String) {
    if let cached = FeedCache.load(
      mode: targetMode, server: reader.base.absoluteString, token: reader.token)
    {
      posts = cached.items
      snapshot = cached.snapshot
      cursor = cached.next
      allHidden = cached.allHidden
      lastSyncedAt = cached.syncedAt
      showingCache = true
      store.ingest(cached.items)
    }
  }

  func fetch(_ action: Load = .refresh) async {
    let activeGen = generation
    let activeMode = mode
    while loading && activeGen == generation {
      do { try await Task.sleep(for: .milliseconds(80)) } catch { return }
    }
    guard !Task.isCancelled, activeGen == generation else { return }
    loading = true
    defer { loading = false }
    do {
      switch action {
      case .next(let position):
        guard cursor == position else { return }
        let page: Page = try await reader.load("/v1/posts?mode=\(activeMode)&cursor=\(position)")
        guard activeGen == generation else { return }
        posts += page.items
        cursor = page.next
        allHidden = page.all_hidden ?? false
        offlineReason = nil
        showingCache = false
        store.ingest(page.items)
      case .refresh where snapshot != nil:
        guard let current = snapshot else { return }
        try await checkUpdates(current, for: activeMode, gen: activeGen)
        var refreshed: [Post] = []
        var position: String? = "\(activeMode).\(current).0"
        while refreshed.count < posts.count, let next = position {
          let page: Page = try await reader.load("/v1/posts?mode=\(activeMode)&cursor=\(next)")
          guard activeGen == generation else { return }
          refreshed += page.items
          position = page.next
          allHidden = page.all_hidden ?? false
        }
        guard activeGen == generation else { return }
        posts = refreshed
        offlineReason = nil
        showingCache = false
        store.ingest(refreshed)
        persistCache(activeMode)
        await loadStatus()
        return
      default:
        let page: Page = try await reader.load("/v1/posts?mode=\(activeMode)")
        guard activeGen == generation else { return }
        posts = page.items
        snapshot = page.snapshot
        pending = 0
        cursor = page.next
        allHidden = page.all_hidden ?? false
        offlineReason = nil
        showingCache = false
        store.ingest(page.items)
        persistCache(activeMode)
        await loadStatus()
      }
      failed = false
      updateError = false
    } catch {
      if Task.isCancelled || activeGen != generation { return }
      let reason = Session.describeNetworkError(error)
      if case .next = action {
        failed = true
      } else if snapshot == nil {
        failed = true
        offlineReason = reason
      } else {
        updateError = true
        offlineReason = reason
      }
    }
  }

  func watch() async {
    if snapshot == nil {
      restoreCachedMode(mode)
      await fetch()
    }
    while !Task.isCancelled {
      do { try await Task.sleep(for: .seconds(5)) } catch { return }
      guard let current = snapshot, !loading else { continue }
      let activeGen = generation
      let activeMode = mode
      do {
        try await checkUpdates(current, for: activeMode, gen: activeGen)
        await loadStatus()
      } catch {
        if !Task.isCancelled && snapshot == current && activeGen == generation {
          updateError = true
          offlineReason = Session.describeNetworkError(error)
        }
      }
    }
  }

  private var syncTimeText: String {
    guard let ts = lastSyncedAt ?? lastSuccess else { return "" }
    return Date(timeIntervalSince1970: Double(ts)).formatted(.dateTime.hour().minute())
  }

  private var statusLine: String {
    if !status.isEmpty { return status }
    if let lastSuccess {
      let time = Date(timeIntervalSince1970: Double(lastSuccess)).formatted(.dateTime.hour().minute())
      return "上次更新 \(time)"
    }
    return ""
  }

  var body: some View {
    VStack(alignment: .leading, spacing: 0) {
      HStack {
        Image(systemName: "sparkle").foregroundStyle(.black).padding(6)
          .background(Theme.brandYellow, in: RoundedRectangle(cornerRadius: 11))
        Text("拾趣").font(.title.bold())
        Spacer()
        if pending > 0 {
          Button("有 \(pending) 条新帖") { Task { await fetch(.accept) } }
            .font(.subheadline.bold()).padding(.horizontal, 12).frame(minHeight: 44)
            .foregroundStyle(.black).background(Theme.brandYellow, in: Capsule())
        }
        if updateError && offlineReason == nil {
          Text("刷新失败").font(.caption).foregroundStyle(.red)
        }
        NavigationLink {
          SearchView(reader: reader, store: store, scope: .all)
        } label: {
          Image(systemName: "magnifyingglass").frame(width: 44, height: 44)
        }
        .accessibilityLabel("搜索")
        .accessibilityIdentifier("home-search")
        Button {
          Task { await fetch() }
        } label: {
          Image(systemName: "arrow.clockwise").frame(width: 44, height: 44)
        }.accessibilityLabel("刷新")
      }.padding(.horizontal, 20).padding(.vertical, 8)
      if dynamicTypeSize.isAccessibilitySize {
        VStack(alignment: .leading, spacing: 4) {
          modeTabsRow
          HStack {
            if !statusLine.isEmpty {
              Text(statusLine).font(.caption).foregroundStyle(.secondary)
                .accessibilityIdentifier("sync-status")
            }
            Spacer()
            updateNowButton
          }
        }
        .padding(.horizontal, 20)
      } else {
        HStack(spacing: 16) {
          modeTabsRow
          Spacer()
          if !statusLine.isEmpty {
            Text(statusLine).font(.caption).foregroundStyle(.secondary)
              .lineLimit(1)
              .accessibilityIdentifier("sync-status")
          }
          updateNowButton
        }.padding(.horizontal, 20).frame(minHeight: 44)
      }
      ScrollView {
        LazyVStack(spacing: 10) {
          ForEach(posts) { post in
            Card(reader: reader, store: store, post: post)
          }
          if failed {
            VStack(spacing: 8) {
              if let reason = offlineReason, cursor == nil {
                Text(reason).font(.footnote).foregroundStyle(.secondary)
              }
              Button(cursor == nil ? "加载失败，点此重试" : "重试下一页") {
                Task { await fetch(cursor.map(Load.next) ?? .refresh) }
              }
            }.padding()
          } else if let cursor {
            ProgressView().padding().task(id: "\(mode)-\(cursor)") { await fetch(.next(cursor)) }
          } else if snapshot != nil {
            emptyOrEndView
          } else {
            ProgressView().padding()
          }
        }.padding(10)
      }
      .id("\(mode)-\(snapshot ?? -1)").background(Color(uiColor: .systemGroupedBackground))
        .refreshable { await fetch() }
      StateErrorBar(store: store)
      if let reason = offlineReason, !posts.isEmpty {
        offlineBanner(reason: reason)
      }
    }
    .toolbar(.hidden, for: .navigationBar)
    .task { await watch() }
    .onChange(of: store.preferencesSyncedVersion) { _, _ in
      generation += 1
      snapshot = nil
      posts = []
      cursor = nil
      Task { await fetch(.accept) }
    }
  }

  private var modeTabsRow: some View {
    HStack(spacing: 16) {
      ForEach(modes, id: \.0) { value, label in
        Button {
          Task { await switchMode(value) }
        } label: {
          Text(label)
            .font(.headline)
            .fontWeight(mode == value ? .bold : .regular)
            .foregroundStyle(mode == value ? Color.primary : Color.secondary)
            .background(alignment: .bottom) {
              if mode == value {
                Rectangle().fill(Theme.brandYellow).frame(height: 5)
              }
            }
        }
        .buttonStyle(.plain)
        .frame(minHeight: 44)
        .accessibilityIdentifier("tab-\(value)")
      }
    }
  }

  private var updateNowButton: some View {
    Button("立即更新") { Task { await importFeed() } }
      .disabled(importing)
      .opacity(importing ? 0.45 : 1.0)
      .font(.subheadline.bold())
  }

  private func offlineBanner(reason: String) -> some View {
    HStack(spacing: 10) {
      Image(systemName: "wifi.slash").foregroundStyle(.orange)
      VStack(alignment: .leading, spacing: 2) {
        Text(showingCache ? "\(reason) · 显示缓存" : "\(reason) · 暂保留当前列表")
          .font(.caption.bold())
          .foregroundStyle(.primary)
        if !syncTimeText.isEmpty {
          Text("最后同步 \(syncTimeText)")
            .font(.caption2)
            .foregroundStyle(.secondary)
        }
      }
      Spacer()
      Button("重试") {
        Task {
          await fetch()
          if let current = snapshot {
            try? await checkUpdates(current, for: mode, gen: generation)
          }
        }
      }
      .font(.caption.bold())
      .foregroundStyle(.blue)
      .frame(minWidth: 44, minHeight: 36)
      .accessibilityIdentifier("offline-retry")
    }
    .padding(.horizontal, 14)
    .padding(.vertical, 8)
    .background(Color.orange.opacity(0.14))
    .overlay(alignment: .top) { Divider() }
    .accessibilityElement(children: .contain)
    .accessibilityIdentifier("offline-banner")
  }

  @ViewBuilder
  private var emptyOrEndView: some View {
    if posts.isEmpty && allHidden {
      VStack(spacing: 12) {
        Text("频道已全部隐藏").font(.headline)
        Text("恢复频道或前往「我的 → 兴趣与屏蔽」调整。").font(.footnote).foregroundStyle(.secondary)
        HStack(spacing: 12) {
          Button("恢复全部频道") {
            store.restoreAllTopics()
          }
          .buttonStyle(.borderedProminent)
          .tint(.yellow)
          .foregroundStyle(.black)
          .accessibilityIdentifier("home-restore-all")
          NavigationLink("兴趣与屏蔽") {
            HiddenTopicsView(store: store)
          }
        }
      }
      .padding(24)
    } else if posts.isEmpty && mode == "hot" {
      VStack(spacing: 12) {
        Text("暂无可比较热度的讨论").font(.headline)
        Text("当前来源还没有提供回复数信号。").font(.footnote).foregroundStyle(.secondary)
        HStack(spacing: 12) {
          Button("切换到最新") { Task { await switchMode("latest") } }
            .buttonStyle(.borderedProminent)
            .tint(.yellow)
            .foregroundStyle(.black)
            .accessibilityIdentifier("hot-empty-latest")
          Button("切换到推荐") { Task { await switchMode("recommend") } }
        }
      }
      .padding(24)
    } else {
      Text(posts.isEmpty ? "暂无文章" : "已经到底了").foregroundStyle(.secondary).padding()
    }
  }
}
