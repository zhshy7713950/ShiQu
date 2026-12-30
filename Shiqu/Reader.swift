import SwiftUI
import UIKit

struct ServiceStatus: Decodable {
  let last_success: Int?
  let total: Int
  let enabled: Int
  let failing: Int
  let usable: Int?
}

struct BlockLink: Codable, Hashable {
  let text: String
  let url: String
}

struct ContentBlock: Codable {
  let type: String
  let text: String?
  let level: Int?
  let url: String?
  let alt: String?
  let language: String?
  let links: [BlockLink]?
}

struct Discussion: Codable {
  let source: String
  let url: String
  let kind: String
  let reply_count: Int?
}

struct AITitleResult: Codable {
  let id: Int?
  let original_title: String
  let translated_title: String
  let original_excerpt: String?
  let translated_excerpt: String?
  let provider_name: String
  let model_id: String
  let input_tokens: Int?
  let output_tokens: Int?
  let actual_micro_yuan: Int?
  let pricing_tier: String
  let content_hash: String?
  let is_stale: Bool?
  let cached: Bool?
  let created_at: Int
}

struct AISummaryPoint: Codable, Hashable {
  let kind: String?
  let text: String
}

struct AISummaryResult: Codable {
  let id: Int?
  let post_id: Int?
  let basis: String
  let basis_label: String
  let short_summary: String
  let key_points: [AISummaryPoint]
  let short_post_original: String?
  let preserve_original: Bool?
  let notice: String?
  let provider_name: String
  let model_id: String
  let is_stale: Bool?
  let cached: Bool?
  let created_at: Int
}

struct AIFullSegment: Codable, Hashable {
  let block_index: Int
  let segment_index: Int?
  let original: String?
  let translated: String
}

struct AIFullTranslationResult: Codable {
  let id: Int?
  let post_id: Int?
  let target_lang: String?
  let status: String
  let segments: [AIFullSegment]
  let total_segments: Int
  let completed_segments: Int
  let can_resume: Bool?
  let error_code: String?
  let error_message: String?
  let provider_name: String
  let model_id: String
  let is_stale: Bool?
  let cached: Bool?
  let created_at: Int
}

struct AIFullJobInfo: Decodable {
  let id: Int
  let status: String
  let total_segments: Int
  let completed_segments: Int
  let error_code: String?
  let error_message: String?
  let safe_to_retry: Bool?
}

struct AIFullTranslateStatusResponse: Decodable {
  let result: AIFullTranslationResult?
  let job: AIFullJobInfo?
  let deduplicated: Bool?
}

struct AIFeedbackItem: Decodable, Identifiable {
  let id: Int
  let post_id: Int
  let post_title: String?
  let result_id: Int?
  let target_type: String
  let issue_type: String
  let note: String
  let result_model_id: String?
  let result_content_hash: String?
  let result_rule_version: String?
  let created_at: Int
}

struct AIScoreDimension: Codable, Hashable {
  let key: String
  let label: String
  let score: Int?
  let weight: Int
}

struct AIScoreResult: Codable {
  struct Features: Codable {
    struct Relation: Codable {
      let entity: String
      let topic: String
    }
    let relations: [Relation]
  }

  let features: Features?
  let post_id: Int?
  let screen_status: String
  let screen_reason: String?
  let is_candidate: Bool
  let source_kind: String
  let total_score: Int?
  let tier: String
  let tier_label: String
  let dimensions: [AIScoreDimension]
  let tags: [String]
  let reason: String
  let evidence_note: String?
  let rule_version: String
  let provider_name: String?
  let model_id: String?
  let result_id: Int?
  let is_stale: Bool?
}

struct EventClusterMember: Codable, Hashable, Identifiable {
  let post_id: Int
  let title: String
  let translated_title: String?
  let source: String
  let angle: String
  let link: String?
  let discussion_url: String?
  let reply_count: Int?
  let published: Int?
  let saved: Bool?
  let read_at: Int?
  var id: Int { post_id }
}

struct EventClusterInfo: Codable, Hashable {
  let cluster_id: Int
  let title: String
  let summary: String
  let lead_post_id: Int?
  let member_count: Int
  let method: String
  let window_hours: Int?
  let provider_name: String?
  let model_id: String?
  let members: [EventClusterMember]
}

struct PostCommentItem: Codable, Identifiable {
  let id: Int
  let external_id: String
  let source_platform: String
  let source_name: String
  let author: String
  let body: String
  let translated_body: String?
  let url: String
  let published: Int?
  let likes: Int?
  let signal_kind: String
  let selection_reason: String
}

struct DiscussionViewpoint: Codable, Hashable {
  let stance: String
  let point: String
}

struct DiscussionOverviewResult: Codable {
  let result_id: Int?
  let summary: String
  let sample_count: Int
  let sufficient_sample: Bool
  let has_dissent: Bool
  let viewpoints: [DiscussionViewpoint]
  let notice: String
  let provider_name: String?
  let model_id: String?
  let rule_version: String?
  let cached: Bool?
}

struct PostCommentsResponse: Codable {
  let post_id: Int
  let status: String
  let policy: String
  let policy_note: String
  let can_ai: Bool
  let ai_enabled: Bool
  let source_platform: String
  let source_name: String
  let discussion_url: String
  let signal_mode: String
  let reliable_likes: Bool
  let total_sampled: Int
  let displayed_count: Int
  let error_message: String
  let comments: [PostCommentItem]
  let overview: DiscussionOverviewResult?
}

struct Post: Codable, Identifiable {
  var source_allows_ai: Bool? = nil
  var exploration_topic: String? = nil
  var recommendation: Recommendation? = nil
  let id: Int
  let title, body, author, source, topic: String
  let published: Int?
  let collected: Int?
  let image, link: String?
  let source_icon: String?
  let excerpt: String?
  let content_kind: String?
  let content_note: String?
  let blocks: [ContentBlock]?
  let discussions: [Discussion]?
  let read_at: Int?
  let liked: Bool?
  let saved: Bool?
  let saved_at: Int?
  var progress: Int? = nil
  var generation: Int? = nil
  var archive_status: String? = nil
  var archive_reason: String? = nil
  var tags: [String]? = nil
  var note: String? = nil
  var liked_version: Int? = nil
  var saved_version: Int? = nil
  let folder_id: Int?
  let post_kind: String?
  let discussion_url: String?
  let reply_count: Int?
  let score: Int?
  let ai_title: AITitleResult?
  let ai_summary: AISummaryResult?
  let ai_full_translation: AIFullTranslationResult?
  let ai_score: AIScoreResult?
  let event_cluster: EventClusterInfo?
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
  @Environment(\.scenePhase) private var scenePhase
  @StateObject private var session = Session()
  var body: some Scene {
    WindowGroup {
      if let reader = session.reader {
        AuthenticatedRoot(session: session, reader: reader)
      } else {
        Login(session: session)
      }
    }
    .onChange(of: scenePhase) { _, phase in
      if phase == .active { AppIconSelection.shared.refresh() }
    }
  }
}

private struct AuthenticatedRoot: View {
  @ObservedObject var session: Session
  let reader: Reader
  @StateObject private var store: LibraryStore
  @State private var selectedTab = 0
  @State private var homeTopToken = 0
  @State private var discoverTopToken = 0
  @State private var savesTopToken = 0
  @State private var accountTopToken = 0

  init(session: Session, reader: Reader) {
    self.session = session
    self.reader = reader
    _store = StateObject(wrappedValue: LibraryStore(reader: reader))
  }

  private func scrollSelectedTabToTop(_ index: Int) {
    switch index {
    case 0: homeTopToken += 1
    case 1: discoverTopToken += 1
    case 2: savesTopToken += 1
    case 3: accountTopToken += 1
    default: break
    }
  }

  var body: some View {
    TabView(selection: $selectedTab) {
      NavigationStack {
        Home(reader: reader, store: store, scrollToTopToken: homeTopToken)
      }
      .background(TabBarReselectObserver(selectedIndex: selectedTab, onReselect: scrollSelectedTabToTop))
      .tag(0)
      .tabItem { Label("首页", systemImage: "house.fill") }

      NavigationStack {
        DiscoverView(
          reader: reader, store: store, selectedTab: $selectedTab,
          scrollToTopToken: discoverTopToken)
      }
      .background(TabBarReselectObserver(selectedIndex: selectedTab, onReselect: scrollSelectedTabToTop))
      .tag(1)
      .tabItem { Label("发现", systemImage: "safari") }

      NavigationStack {
        SavesView(reader: reader, store: store, scrollToTopToken: savesTopToken)
      }
      .background(TabBarReselectObserver(selectedIndex: selectedTab, onReselect: scrollSelectedTabToTop))
      .tag(2)
      .tabItem { Label("收藏", systemImage: "bookmark") }

      NavigationStack {
        Account(
          session: session, reader: reader, store: store, selectedTab: $selectedTab,
          scrollToTopToken: accountTopToken)
      }
      .background(TabBarReselectObserver(selectedIndex: selectedTab, onReselect: scrollSelectedTabToTop))
      .tag(3)
      .tabItem { Label("我的", systemImage: "person") }
    }
    .tint(.primary)
    .task { await store.refreshOverview() }
    .task { await ReleaseCheck.run(reader) }
  }
}

private final class ReselectTapRecognizer: UITapGestureRecognizer {
  var onTouchesBegan: ((CGPoint) -> Void)?

  override func touchesBegan(_ touches: Set<UITouch>, with event: UIEvent) {
    if let touch = touches.first, let view {
      onTouchesBegan?(touch.location(in: view))
    }
    super.touchesBegan(touches, with: event)
  }
}

private struct TabBarReselectObserver: UIViewControllerRepresentable {
  let selectedIndex: Int
  let onReselect: (Int) -> Void

  func makeCoordinator() -> Coordinator {
    Coordinator(selectedIndex: selectedIndex, onReselect: onReselect)
  }

  func makeUIViewController(context: Context) -> ObserverViewController {
    let controller = ObserverViewController()
    controller.coordinator = context.coordinator
    return controller
  }

  func updateUIViewController(_ controller: ObserverViewController, context: Context) {
    controller.coordinator?.selectedIndex = selectedIndex
    controller.coordinator?.onReselect = onReselect
    controller.coordinator?.attachIfNeeded(from: controller)
  }

  static func dismantleUIViewController(_ controller: ObserverViewController, coordinator: Coordinator) {
    coordinator.detach()
  }

  final class ObserverViewController: UIViewController {
    weak var coordinator: Coordinator?

    override func viewDidAppear(_ animated: Bool) {
      super.viewDidAppear(animated)
      coordinator?.attachIfNeeded(from: self)
    }

    override func didMove(toParent parent: UIViewController?) {
      super.didMove(toParent: parent)
      coordinator?.attachIfNeeded(from: self)
    }
  }

  final class Coordinator: NSObject, UIGestureRecognizerDelegate {
    static let recognizerName = "shiqu.tab-reselect"
    var selectedIndex: Int
    var onReselect: (Int) -> Void
    private weak var tabBar: UITabBar?
    private var recognizer: ReselectTapRecognizer?
    private var touchDownIndex: Int?
    private var touchDownSelectedIndex: Int?

    init(selectedIndex: Int, onReselect: @escaping (Int) -> Void) {
      self.selectedIndex = selectedIndex
      self.onReselect = onReselect
    }

    deinit {
      if let recognizer, let tabBar {
        tabBar.removeGestureRecognizer(recognizer)
      }
    }

    func attachIfNeeded(from controller: UIViewController) {
      guard let target = Self.findTabBarController(from: controller) else { return }
      if tabBar === target.tabBar, recognizer != nil { return }
      detach()
      let bar = target.tabBar
      tabBar = bar
      for existing in bar.gestureRecognizers ?? [] where existing.name == Self.recognizerName {
        bar.removeGestureRecognizer(existing)
      }
      let tap = ReselectTapRecognizer(target: self, action: #selector(handleTap(_:)))
      tap.name = Self.recognizerName
      tap.cancelsTouchesInView = false
      tap.delaysTouchesBegan = false
      tap.delaysTouchesEnded = false
      tap.delegate = self
      tap.onTouchesBegan = { [weak self, weak bar] point in
        guard let self, let bar else { return }
        self.touchDownSelectedIndex = self.selectedIndex
        self.touchDownIndex = self.itemIndex(at: point, in: bar)
      }
      bar.addGestureRecognizer(tap)
      recognizer = tap
    }

    func detach() {
      if let recognizer, let tabBar {
        tabBar.removeGestureRecognizer(recognizer)
      }
      recognizer = nil
      touchDownIndex = nil
      touchDownSelectedIndex = nil
    }

    @objc private func handleTap(_ gesture: UITapGestureRecognizer) {
      guard gesture.state == .ended, let tabBar else { return }
      let tapped = touchDownIndex ?? itemIndex(at: gesture.location(in: tabBar), in: tabBar)
      let selected = touchDownSelectedIndex ?? selectedIndex
      touchDownIndex = nil
      touchDownSelectedIndex = nil
      guard let tapped, tapped == selected else { return }
      onReselect(tapped)
    }

    func gestureRecognizer(
      _ gestureRecognizer: UIGestureRecognizer,
      shouldRecognizeSimultaneouslyWith otherGestureRecognizer: UIGestureRecognizer
    ) -> Bool {
      true
    }

    private func itemIndex(at point: CGPoint, in tabBar: UITabBar) -> Int? {
      guard let items = tabBar.items, !items.isEmpty else { return nil }
      var view = tabBar.hitTest(point, with: nil)
      while let current = view, current !== tabBar {
        if let index = matchItem(in: current, items: items) { return index }
        if let label = current.accessibilityLabel,
          let index = items.firstIndex(where: { $0.title == label })
        {
          return index
        }
        view = current.superview
      }
      let fraction = max(0, min(0.9999, point.x / max(tabBar.bounds.width, 1)))
      return min(items.count - 1, Int(fraction * CGFloat(items.count)))
    }

    private func matchItem(in view: UIView, items: [UITabBarItem]) -> Int? {
      if let label = view.accessibilityLabel,
        let index = items.firstIndex(where: { $0.title == label })
      {
        return index
      }
      if let label = (view as? UILabel)?.text,
        let index = items.firstIndex(where: { $0.title == label })
      {
        return index
      }
      for subview in view.subviews {
        if let index = matchItem(in: subview, items: items) { return index }
      }
      return nil
    }

    private static func findTabBarController(from controller: UIViewController) -> UITabBarController? {
      if let direct = controller.tabBarController, direct.tabBar.items?.count == 4 {
        return direct
      }
      var roots: [UIViewController] = []
      if let root = controller.view.window?.rootViewController { roots.append(root) }
      for scene in UIApplication.shared.connectedScenes {
        guard let windowScene = scene as? UIWindowScene else { continue }
        for window in windowScene.windows where window.isKeyWindow {
          if let root = window.rootViewController { roots.append(root) }
        }
      }
      var queue = roots
      while !queue.isEmpty {
        let current = queue.removeFirst()
        if let tab = current as? UITabBarController, tab.tabBar.items?.count == 4 {
          return tab
        }
        queue.append(contentsOf: current.children)
      }
      return nil
    }
  }
}

@MainActor
private final class HomeFeedState: ObservableObject {
  @Published var posts: [Post] = []
  @Published var cursor: String?
  @Published var snapshot: Int?
  @Published var failed = false
  @Published var allHidden = false
  @Published var offlineReason: String?
}

struct Home: View {
  let reader: Reader
  @ObservedObject var store: LibraryStore
  var scrollToTopToken: Int = 0
  @StateObject private var feed = HomeFeedState()
  @State private var pending = 0
  @State private var loading = false
  @State private var updateError = false
  @State private var mode = "edition"
  @State private var didStart = false
  @State private var reselect = 0
  @AppStorage("shiqu.start") private var startup = "last"
  @AppStorage("shiqu.lastMode") private var lastMode = "edition"
  @State private var generation = 0
  @State private var editionRefreshToken = 0

  @State private var status = ""
  @State private var importing = false
  @State private var lastSuccess: Int?
  @State private var lastSyncedAt: Int?
  @State private var showingCache = false
  @State private var consecutiveOfflineFailures = 0
  private let offlineErrorThreshold = 3
  @Environment(\.dynamicTypeSize) private var dynamicTypeSize

  private let modes = [
    ("edition", "精选"),
    ("recommend", "推荐"),
    ("latest", "最新"),
    ("hot", "热议"),
  ]

  @MainActor
  func loadStatus() async {
    if let s: ServiceStatus = try? await reader.load("/v1/status") {
      lastSuccess = s.last_success
    }
  }

  @MainActor
  func importFeed() async {
    importing = true
    defer { importing = false }
    status = ""
    do {
      let added: Int = try await reader.load("/v1/refresh", method: "POST")
      status = added == 0 ? "没有新增" : "新增 \(added) 条"
      await loadStatus()
      await store.loadChannels()
      await fetch()
    } catch let error as ServiceFailure {
      status = error.detail
    } catch let error as URLError where error.code == .timedOut {
      status = "等待超时，稍后查看信息源"
    } catch { status = "订阅更新失败" }
  }

  enum Load {
    case refresh, accept
    case next(String)
  }

  private func recordConnectionSuccess(clearPageFailure: Bool = false) {
    consecutiveOfflineFailures = 0
    feed.offlineReason = nil
    updateError = false
    showingCache = false
    if clearPageFailure { feed.failed = false }
  }

  private func isAuthError(_ error: Error) -> Bool {
    (error as? URLError)?.code == .userAuthenticationRequired
  }

  private func selectMode(_ nextMode: String) {
    guard nextMode != mode else { return }
    mode = nextMode
    lastMode = nextMode
    generation += 1
    feed.posts = []
    feed.cursor = nil
    feed.snapshot = nil
    pending = 0
    feed.failed = false
    updateError = false
    feed.allHidden = false
    feed.offlineReason = nil
    showingCache = false
    consecutiveOfflineFailures = 0
    guard nextMode != "edition" else {
      editionRefreshToken += 1
      return
    }
    if nextMode != "recommend" { restoreCachedMode(nextMode) }
    // Re-rank on entry even when interests changed without new posts.
    let action: Load = (nextMode == "recommend" || feed.snapshot == nil) ? .accept : .refresh
    Task { await fetch(action) }
  }

  @MainActor
  func checkUpdates(_ current: Int, for targetMode: String, gen: Int) async throws {
    let count: Int = try await reader.load("/v1/updates?after=\(current)&mode=\(targetMode)")
    if feed.snapshot == current && generation == gen {
      pending = count
      consecutiveOfflineFailures = 0
    }
  }

  private func persistCache(_ activeMode: String) {
    guard let snap = feed.snapshot else { return }
    let nowTS = Int(Date().timeIntervalSince1970)
    lastSyncedAt = nowTS
    FeedCache.save(
      items: feed.posts,
      snapshot: snap,
      next: feed.cursor,
      allHidden: feed.allHidden,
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
      feed.posts = cached.items
      feed.snapshot = cached.snapshot
      feed.cursor = cached.next
      feed.allHidden = cached.allHidden
      lastSyncedAt = cached.syncedAt
      showingCache = true
      store.ingest(cached.items)
    }
  }

  @MainActor
  func fetch(_ action: Load = .refresh) async {
    let activeGen = generation
    let activeMode = mode
    while loading && activeGen == generation {
      do { try await Task.sleep(for: .milliseconds(80)) } catch { return }
    }
    guard !Task.isCancelled, activeGen == generation else { return }
    loading = true
    defer { loading = false }

    if case .next(let position) = action {
      do {
        guard feed.cursor == position else { return }
        let page: Page = try await reader.load("/v1/posts?mode=\(activeMode)&cursor=\(position)")
        guard activeGen == generation else { return }
        feed.posts += page.items
        feed.cursor = page.next
        feed.allHidden = page.all_hidden ?? false
        recordConnectionSuccess(clearPageFailure: true)
        store.ingest(page.items)
      } catch {
        if Task.isCancelled || activeGen != generation { return }
        feed.failed = true
      }
      return
    }

    var attempts = 0
    while !Task.isCancelled && activeGen == generation {
      do {
        if case .refresh = action, let current = feed.snapshot {
          try await checkUpdates(current, for: activeMode, gen: activeGen)
          var refreshed: [Post] = []
          var position: String? = "\(activeMode).\(current).0"
          while refreshed.count < feed.posts.count, let next = position {
            let page: Page = try await reader.load("/v1/posts?mode=\(activeMode)&cursor=\(next)")
            guard activeGen == generation else { return }
            refreshed += page.items
            position = page.next
            feed.allHidden = page.all_hidden ?? false
          }
          guard activeGen == generation else { return }
          feed.posts = refreshed
          feed.cursor = position
          recordConnectionSuccess(clearPageFailure: true)
          store.ingest(refreshed)
          persistCache(activeMode)
          await loadStatus()
          return
        } else {
          let page: Page = try await reader.load("/v1/posts?mode=\(activeMode)")
          guard activeGen == generation else { return }
          feed.posts = page.items
          feed.snapshot = page.snapshot
          pending = 0
          feed.cursor = page.next
          feed.allHidden = page.all_hidden ?? false
          recordConnectionSuccess(clearPageFailure: true)
          store.ingest(page.items)
          persistCache(activeMode)
          await loadStatus()
          return
        }
      } catch {
        if Task.isCancelled || activeGen != generation || isAuthError(error) { return }
        attempts += 1
        if attempts < offlineErrorThreshold {
          let delayMs = attempts == 1 ? 300 : 600
          do { try await Task.sleep(for: .milliseconds(delayMs)) } catch { return }
          continue
        }
        let reason = Session.describeNetworkError(error)
        if feed.snapshot == nil {
          feed.failed = true
          feed.offlineReason = reason
        } else {
          updateError = true
          feed.offlineReason = reason
        }
        return
      }
    }
  }

  @MainActor
  func watch() async {
    if mode != "edition" && mode != "recommend" && feed.snapshot == nil {
      restoreCachedMode(mode)
      await fetch()
    }
    while !Task.isCancelled {
      do { try await Task.sleep(for: .seconds(5)) } catch { return }
      guard mode != "edition", let current = feed.snapshot, !loading else { continue }
      let activeGen = generation
      let activeMode = mode
      do {
        try await checkUpdates(current, for: activeMode, gen: activeGen)
        await loadStatus()
      } catch {
        if Task.isCancelled || isAuthError(error) { return }
        if feed.snapshot == current && activeGen == generation {
          consecutiveOfflineFailures += 1
          if consecutiveOfflineFailures >= offlineErrorThreshold {
            updateError = true
            feed.offlineReason = Session.describeNetworkError(error)
          }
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
        BrandMark(size: 36)
        Text("拾趣").font(.title.bold())
        Spacer()
        if mode != "edition" && pending > 0 {
          Button("有 \(pending) 条新帖") { Task { await fetch(.accept) } }
            .font(.subheadline.bold()).padding(.horizontal, 12).frame(minHeight: 44)
            .foregroundStyle(.black).background(Theme.brandYellow, in: Capsule())
        }
        if mode != "edition" && updateError && feed.offlineReason == nil {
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
          if mode == "edition" {
            editionRefreshToken += 1
          } else {
            Task { await fetch() }
          }
        } label: {
          Image(systemName: "arrow.clockwise").frame(width: 44, height: 44)
        }.accessibilityLabel("刷新")
      }.padding(.horizontal, 20).padding(.vertical, 8)
      modeTabsRow
        .padding(.horizontal, 20)
        .dynamicTypeSize(...DynamicTypeSize.accessibility2)
        .frame(minHeight: 44)
      if mode == "recommend" { StyleRow(reader: reader, store: store) }
      TabView(
        selection: Binding(
          get: { mode },
          set: { next in selectMode(next) }
        )
      ) {
        ForEach(modes, id: \.0) { value, _ in
          ZStack {
            if value == "edition" {
              DailyEditionView(
                reader: reader,
                store: store,
                scrollToTopToken: mode == "edition" ? scrollToTopToken + reselect : 0,
                refreshToken: editionRefreshToken,
                onSwitchMode: { next in
                  withAnimation(.easeInOut(duration: 0.2)) { selectMode(next) }
                }
              )
            } else if value == mode {
              HomeFeedPage(
                reader: reader,
                store: store,
                feed: feed,
                targetMode: value,
                statusLine: statusLine,
                importing: importing,
                scrollToTopToken: scrollToTopToken + reselect,
                onImport: { Task { await importFeed() } },
                onFetch: { action in await fetch(action) },
                onSwitchMode: { next in
                  withAnimation(.easeInOut(duration: 0.2)) { selectMode(next) }
                }
              )
            } else {
              Color(uiColor: .systemGroupedBackground)
            }
          }
          .tag(value)
        }
      }
      .tabViewStyle(.page(indexDisplayMode: .never))
      .background(Color(uiColor: .systemGroupedBackground))
      StateErrorBar(store: store)
      if mode != "edition", let reason = feed.offlineReason, !feed.posts.isEmpty {
        offlineBanner(reason: reason)
      }
    }
    .toolbar(.hidden, for: .navigationBar)
    .onAppear {
      guard !didStart else { return }
      didStart = true
      let initial = startup == "last" ? lastMode : startup
      if modes.contains(where: { $0.0 == initial }) { selectMode(initial) }
    }
    .task { await watch() }
    .onChange(of: store.preferencesSyncedVersion) { _, _ in
      if mode == "edition" {
        editionRefreshToken += 1
      } else {
        generation += 1
        feed.snapshot = nil
        feed.posts = []
        feed.cursor = nil
        Task { await fetch(.accept) }
      }
    }
    .onChange(of: store.eventsVersion) { _, _ in
      if mode == "edition" {
        editionRefreshToken += 1
      } else if mode == "recommend" {
        generation += 1
        feed.snapshot = nil
        feed.posts = []
        feed.cursor = nil
        Task { await fetch(.accept) }
      }
    }
  }

  private var modeTabsRow: some View {
    HStack(spacing: 0) {
      ForEach(Array(modes.enumerated()), id: \.element.0) { idx, entry in
        let value = entry.0
        let label = entry.1
        Button {
          if mode == value { reselect += 1 }
          else { withAnimation(.easeInOut(duration: 0.2)) { selectMode(value) } }
        } label: {
          Text(label)
            .font(.headline)
            .fontWeight(mode == value ? .bold : .regular)
            .foregroundStyle(mode == value ? Color.primary : Color.secondary)
            .fixedSize(horizontal: true, vertical: false)
            .background(alignment: .bottom) {
              if mode == value {
                Capsule().fill(Theme.brandYellow).frame(height: 4).offset(y: 4)
              }
            }
        }
        .buttonStyle(.plain)
        .frame(minHeight: 44)
        .accessibilityAddTraits(mode == value ? .isSelected : [])
        .accessibilityIdentifier("tab-\(value)")
        if idx < modes.count - 1 {
          Spacer(minLength: 16)
        }
      }
    }
    .animation(.easeInOut(duration: 0.2), value: mode)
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
          if let current = feed.snapshot {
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
}

private struct HomeFeedPage: View {
  let reader: Reader
  @ObservedObject var store: LibraryStore
  @ObservedObject var feed: HomeFeedState
  let targetMode: String
  let statusLine: String
  let importing: Bool
  let scrollToTopToken: Int
  let onImport: () -> Void
  let onFetch: (Home.Load) async -> Void
  let onSwitchMode: (String) -> Void

  var body: some View {
    ScrollViewReader { proxy in
      ScrollView {
        VStack(spacing: 0) {
          Color.clear.frame(height: 0).id("home-top-\(targetMode)")
          if targetMode != "recommend" {
            HStack(spacing: 12) {
              if !statusLine.isEmpty {
                Text(statusLine).font(.caption).foregroundStyle(.secondary)
                  .lineLimit(1)
                  .accessibilityIdentifier("sync-status")
              }
              Spacer()
              Button(action: onImport) {
                HStack(spacing: 6) {
                  if importing { ProgressView().controlSize(.mini).tint(.black) }
                  Text(importing ? "更新中" : "立即更新")
                }.font(.caption.bold()).foregroundStyle(.black)
                  .padding(.horizontal, 12).padding(.vertical, 7)
                  .background(Theme.brandYellow, in: Capsule())
                  .frame(minHeight: 44)
              }
              .disabled(importing)
              .opacity(importing ? 0.45 : 1.0)
              .font(.subheadline.bold())
            }
            .padding(.horizontal, 16)
            .padding(.top, 6)
          }
          if feed.posts.isEmpty {
            VStack(spacing: 12) {
              if feed.failed {
                VStack(spacing: 8) {
                  if let reason = feed.offlineReason, feed.cursor == nil {
                    Text(reason).font(.footnote).foregroundStyle(.secondary)
                  }
                  Button(feed.cursor == nil ? "加载失败，点此重试" : "重试下一页") {
                    Task { await onFetch(feed.cursor.map(Home.Load.next) ?? .refresh) }
                  }
                }.padding()
              } else if feed.snapshot != nil {
                emptyOrEndView
              } else {
                ProgressView().padding()
              }
            }
            .frame(maxWidth: .infinity)
            .padding(.horizontal, 12)
            .padding(.vertical, 10)
          } else {
            LazyVStack(spacing: 12) {
              ForEach(feed.posts) { post in
                Card(reader: reader, store: store, post: post, feedMode: targetMode)
              }
              if feed.failed {
                VStack(spacing: 8) {
                  if let reason = feed.offlineReason, feed.cursor == nil {
                    Text(reason).font(.footnote).foregroundStyle(.secondary)
                  }
                  Button(feed.cursor == nil ? "加载失败，点此重试" : "重试下一页") {
                    Task { await onFetch(feed.cursor.map(Home.Load.next) ?? .refresh) }
                  }
                }.padding()
              } else if let cursor = feed.cursor {
                ProgressView().padding().task(id: "\(targetMode)-\(cursor)") {
                  await onFetch(.next(cursor))
                }
              } else if feed.snapshot != nil {
                emptyOrEndView
              } else {
                ProgressView().padding()
              }
            }.padding(.horizontal, 12).padding(.vertical, 10)
          }
        }
      }
      .refreshable { await onFetch(.accept) }
      .onChange(of: feed.snapshot) { oldSnap, newSnap in
        if let oldSnap, let newSnap, oldSnap != newSnap {
          proxy.scrollTo("home-top-\(targetMode)", anchor: .top)
        }
      }
      .onChange(of: scrollToTopToken) { _, _ in
        withAnimation(.easeOut(duration: 0.25)) {
          proxy.scrollTo("home-top-\(targetMode)", anchor: .top)
        }
      }
    }
  }

  @ViewBuilder
  private var emptyOrEndView: some View {
    if feed.posts.isEmpty && feed.allHidden {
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
    } else if feed.posts.isEmpty && targetMode == "hot" {
      VStack(spacing: 12) {
        Text("暂无可比较热度的讨论").font(.headline)
        Text("当前来源还没有提供回复数信号。").font(.footnote).foregroundStyle(.secondary)
        HStack(spacing: 12) {
          Button("切换到最新") { onSwitchMode("latest") }
            .buttonStyle(.borderedProminent)
            .tint(.yellow)
            .foregroundStyle(.black)
            .accessibilityIdentifier("hot-empty-latest")
          Button("切换到推荐") { onSwitchMode("recommend") }
        }
      }
      .padding(24)
    } else {
      Text(feed.posts.isEmpty ? "暂无文章" : "已经到底了").foregroundStyle(.secondary).padding()
    }
  }
}

struct Recommendation: Codable {
  let bucket, topic: String
  let matches, relaxed: [String]
  let quality, qualityReason: String?
  let correction: Double?
  let affinity: Double
  let seen: Bool

  var reason: String {
    if let correction, correction > 0 { return "更多 · " + topic }
    if let match = matches.first { return "兴趣 · " + match }
    return bucket == "new" ? "探索 · " + topic : "延伸阅读"
  }
}

private struct ReadingStyle: Codable {
  var style = "balanced"
  var custom = [60, 25, 15]
  static let choices = [("focused", "专注"), ("balanced", "均衡"), ("explore", "探索"), ("custom", "自定义")]
  var name: String { Self.choices.first { $0.0 == style }?.1 ?? "均衡" }
}

private struct StyleRow: View {
  let reader: Reader
  @ObservedObject var store: LibraryStore
  @Environment(\.colorScheme) private var scheme
  @State private var value = ReadingStyle()
  @State private var managing = false
  @State private var draft = ReadingStyle().custom
  @State private var editing = false
  @State private var saving = false
  @State private var failed = false

  func choose(_ style: String) {
    var next = value
    next.style = style
    if style == "custom" { next.custom = draft }
    saving = true
    Task {
      defer { saving = false }
      do {
        value = try await reader.load("/v1/recommendations", method: "PUT", body: JSONEncoder().encode(next))
        editing = false
        store.notifyEventsChanged()
      } catch { failed = true }
    }
  }

  var body: some View {
    HStack {
      Text("为你推荐").font(.subheadline.bold())
      Spacer()
      Menu {
        ForEach(ReadingStyle.choices, id: \.0) { key, label in
          Button(label) {
            if key == "custom" { draft = value.custom; editing = true }
            else { choose(key) }
          }
        }
        Divider()
        Button("管理推荐反馈") { managing = true }
      } label: {
        HStack(spacing: 5) {
          Text(value.name)
          Image(systemName: "chevron.down").font(.caption2.bold())
        }
        .font(.subheadline.bold()).foregroundStyle(Theme.tagForeground(scheme))
        .padding(.horizontal, 12).padding(.vertical, 7)
        .background(Theme.tagBackground(scheme), in: Capsule())
        .frame(minHeight: 44)
      }.accessibilityIdentifier("recommend-style").disabled(saving)
    }
    .padding(.horizontal, 18)
    .background(Color(uiColor: .systemGroupedBackground))
    .task {
      do {
        let saved: ReadingStyle = try await reader.load("/v1/recommendations")
        guard saved.custom.count == 3 else { throw URLError(.cannotParseResponse) }
        value = saved
      }
      catch { if !Task.isCancelled { failed = true } }
    }
    .sheet(isPresented: $managing) { FeedbackManager(reader: reader, store: store) }
    .sheet(isPresented: $editing) {
      NavigationStack {
        Form {
          ForEach(0..<3, id: \.self) { i in
            Stepper("\(["已知", "延伸", "陌生"][i])  \(draft[i])%", value: $draft[i], in: 0...100, step: 5)
          }
          Text("当前合计 \(draft.reduce(0,+))%，三项之和须为 100%。").font(.footnote)
          Button("保存") { choose("custom") }.disabled(saving || draft.reduce(0,+) != 100)
        }.navigationTitle("自定义比例")
        .toolbar { Button("取消") { editing = false } }
      }
    }
    .alert("推荐风格同步失败", isPresented: $failed) { Button("知道了") {} }
  }
}

struct StartupPicker: View {
  @AppStorage("shiqu.start") private var startup = "last"
  var body: some View {
    Picker("启动栏目", selection: $startup) {
      Text("上次栏目").tag("last")
      Text("精选").tag("edition")
      Text("推荐").tag("recommend")
      Text("最新").tag("latest")
      Text("热议").tag("hot")
    }
  }
}
