import SwiftUI

struct DiscoverView: View {
  let reader: Reader
  @ObservedObject var store: LibraryStore
  @Binding var selectedTab: Int
  var scrollToTopToken: Int = 0
  @State private var hotItems: [Post] = []
  @State private var hotOffset = 0
  @State private var hotNextOffset: Int?
  @State private var hotTotal = 0
  @State private var hotSnapshot: Int?
  @State private var loadingHot = false
  @State private var hotError = false
  @Environment(\.colorScheme) private var scheme
  @Environment(\.dynamicTypeSize) private var dynamicTypeSize

  private var visibleChannels: [ChannelItem] {
    store.channels.filter { !$0.hidden }
  }

  func loadHot(offset: Int = 0) async {
    guard !loadingHot else { return }
    loadingHot = true
    defer { loadingHot = false }
    var path = "/v1/discover/hot?offset=\(offset)&limit=3"
    if offset > 0, let snap = hotSnapshot { path += "&snapshot=\(snap)" }
    do {
      let resp: DiscoverHotResponse = try await reader.load(path)
      hotItems = resp.items
      hotOffset = resp.offset
      hotNextOffset = resp.next_offset
      hotTotal = resp.total
      hotSnapshot = resp.snapshot
      hotError = false
      store.ingest(resp.items)
    } catch {
      hotOffset = offset
      hotError = true
    }
  }

  func reload() async {
    await store.loadChannels()
    await loadHot(offset: 0)
  }

  var body: some View {
    VStack(alignment: .leading, spacing: 0) {
      HStack {
        Text("发现").font(.title.bold())
        Spacer()
        NavigationLink {
          SearchView(reader: reader, store: store, scope: .all)
        } label: {
          Image(systemName: "magnifyingglass").frame(width: 44, height: 44)
        }
        .accessibilityLabel("搜索全部")
        .accessibilityIdentifier("discover-search")
      }
      .padding(.horizontal, 20)
      .padding(.vertical, 8)

      ScrollViewReader { proxy in
        ScrollView {
          VStack(alignment: .leading, spacing: 12) {
            Color.clear.frame(height: 0).id("discover-top")
            bannerCard
            HStack {
              NavigationLink {
                Exploration(reader: reader, store: store, mode: .box)
              } label: {
                Label("今日盲盒", systemImage: "gift")
              }
              Spacer()
              NavigationLink {
                Exploration(reader: reader, store: store, mode: .channel)
              } label: {
                Label("随机选一站", systemImage: "map")
              }
            }
            .font(.subheadline.bold()).padding(.horizontal, 12).frame(minHeight: 44)

            WatchStrip(reader: reader, store: store)

          VStack(alignment: .leading, spacing: 14) {
            HStack {
              Text("探索频道").font(.headline)
              Spacer()
              NavigationLink {
                HiddenTopicsView(store: store)
              } label: {
                Text("屏蔽管理").font(.caption).foregroundStyle(.secondary)
              }
            }
            if visibleChannels.isEmpty {
              VStack(spacing: 10) {
                Text("频道已全部隐藏").font(.subheadline).foregroundStyle(.secondary)
                Button("恢复全部频道") {
                  store.restoreAllTopics()
                }
                .font(.subheadline.bold())
                .accessibilityIdentifier("discover-restore-all")
              }
              .frame(maxWidth: .infinity)
              .padding(.vertical, 12)
            } else {
              LazyVGrid(
                columns: Array(
                  repeating: GridItem(.flexible(), spacing: 8),
                  count: dynamicTypeSize.isAccessibilitySize ? 2 : 4
                ),
                spacing: 14
              ) {
                ForEach(visibleChannels) { channel in
                  NavigationLink {
                    ChannelFeedView(reader: reader, store: store, topic: channel.topic)
                  } label: {
                    VStack(spacing: 7) {
                      TopicStyle.glyph(channel.topic, among: visibleChannels.map(\.topic))
                        .font(.title3)
                        .foregroundStyle(TopicStyle.tint(for: channel.topic, scheme: scheme))
                        .frame(width: 44, height: 44)
                        .background(
                          TopicStyle.background(for: channel.topic, scheme: scheme),
                          in: RoundedRectangle(cornerRadius: 15)
                        )
                      Text(channel.topic)
                        .font(.caption)
                        .foregroundStyle(.primary)
                        .lineLimit(2)
                        .multilineTextAlignment(.center)
                    }
                  }
                  .buttonStyle(.plain)
                  .accessibilityLabel(channel.topic)
                  .accessibilityValue(TopicStyle.icons[channel.topic]?.1 ?? "")
                  .accessibilityIdentifier("channel-\(channel.topic)")
                }
              }
            }
          }
          .padding(16)
          .background(
            Color(uiColor: .secondarySystemGroupedBackground),
            in: RoundedRectangle(cornerRadius: 20)
          )

          NavigationLink {
            SourceSquare(reader: reader)
          } label: {
            HStack {
              Label("信息源广场", systemImage: "square.grid.2x2.fill").font(.headline)
              Spacer()
              Image(systemName: "chevron.right").foregroundStyle(.secondary)
            }
            .padding(16)
            .background(Color(uiColor: .secondarySystemGroupedBackground),
                        in: RoundedRectangle(cornerRadius: 20))
          }
          .buttonStyle(.plain)
          .accessibilityIdentifier("source-square")

          VStack(alignment: .leading, spacing: 10) {
            HStack {
              Text("大家在聊").font(.headline)
              Spacer()
              if let next = hotNextOffset {
                Button {
                  Task { await loadHot(offset: next) }
                } label: {
                  Label("换一批", systemImage: "arrow.triangle.2.circlepath")
                    .font(.caption.bold())
                    .foregroundStyle(.secondary)
                }
                .accessibilityIdentifier("discover-next-batch")
              } else if hotTotal > 3 {
                Button("已到底 · 回到第一批") {
                  Task { await loadHot(offset: 0) }
                }
                .font(.caption.bold())
                .foregroundStyle(.secondary)
                .accessibilityIdentifier("discover-reset-batch")
              } else if !hotItems.isEmpty {
                Text("已到底").font(.caption).foregroundStyle(.secondary)
                  .accessibilityIdentifier("discover-end")
              }
            }

            if hotError {
              VStack(spacing: 10) {
                Text("热议加载失败").font(.subheadline).foregroundStyle(.secondary)
                Button("重试") { Task { await loadHot(offset: hotOffset) } }
                  .font(.subheadline.bold())
              }
              .frame(maxWidth: .infinity)
              .padding(.vertical, 16)
            } else if hotItems.isEmpty && !loadingHot {
              VStack(spacing: 10) {
                Text("暂无可比较热度的讨论").font(.subheadline).foregroundStyle(.secondary)
                Button("去首页看看最新") { selectedTab = 0 }
                  .font(.subheadline.bold())
                  .accessibilityIdentifier("discover-go-latest")
              }
              .frame(maxWidth: .infinity)
              .padding(.vertical, 16)
            } else {
              ForEach(Array(hotItems.enumerated()), id: \.element.id) { idx, post in
                NavigationLink {
                  Detail(reader: reader, store: store, id: post.id, scene: "discover")
                } label: {
                  HStack(alignment: .top, spacing: 12) {
                    Text(String(format: "%02d", hotOffset + idx + 1))
                      .font(.system(.headline, design: .serif, weight: .bold).italic())
                      .foregroundStyle(.orange)
                      .frame(width: 26, alignment: .leading)
                    VStack(alignment: .leading, spacing: 5) {
                      let display = store.displayTitle(for: post)
                      TranslatedListTitle(
                        text: display.text,
                        isTranslated: display.isTranslated,
                        lineLimit: dynamicTypeSize.isAccessibilitySize ? nil : 3
                      )
                      HStack(spacing: 4) {
                        Text(post.source)
                        if let count = post.reply_count {
                          Text("· \(count) 条讨论")
                        }
                      }
                      .font(.caption)
                      .foregroundStyle(.secondary)
                    }
                    Spacer(minLength: 0)
                    PostThumb(reader: reader, post: post, size: CGSize(width: 68, height: 56), channels: visibleChannels.map(\.topic))
                  }
                  .padding(14)
                  .background(Color(uiColor: .secondarySystemGroupedBackground), in: RoundedRectangle(cornerRadius: 18))
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("hot-item-\(post.id)")
              }
            }
          }
          }
          .padding(12)
        }
        .background(Color(uiColor: .systemGroupedBackground))
        .refreshable { await reload() }
        .onChange(of: scrollToTopToken) { _, _ in
          withAnimation(.easeOut(duration: 0.25)) {
            proxy.scrollTo("discover-top", anchor: .top)
          }
        }
      }
    }
    .toolbar(.hidden, for: .navigationBar)
    .task { if hotSnapshot == nil { await reload() } }
    .onChange(of: store.preferencesSyncedVersion) { _, _ in
      Task { await loadHot(offset: 0) }
    }
  }

  @ViewBuilder
  private var bannerCard: some View {
    if !visibleChannels.isEmpty {
      NavigationLink {
        Exploration(reader: reader, store: store)
      } label: {
        HStack {
          VStack(alignment: .leading, spacing: 8) {
            Text("随便看看").font(.system(.title2, design: .serif, weight: .bold))
            Text("去兴趣之外的地方逛逛").font(.subheadline)
            Text("带我出发  →").font(.subheadline.bold()).padding(.top, 8)
          }
          Spacer()
          Image(systemName: "paperplane.fill")
            .font(.system(size: dynamicTypeSize.isAccessibilitySize ? 32 : 60))
            .foregroundStyle(.blue).rotationEffect(.degrees(12))
        }
        .foregroundStyle(Theme.bannerForeground(scheme))
        .padding(20)
        .background(Theme.bannerBackground(scheme), in: RoundedRectangle(cornerRadius: 20))
      }
      .buttonStyle(.plain)
      .accessibilityIdentifier("discover-banner")
    } else {
      HStack {
        VStack(alignment: .leading, spacing: 6) {
          Text("已隐藏全部频道").font(.system(.title3, design: .serif, weight: .bold))
          Text("恢复后即可继续在首页和发现页浏览。")
            .font(.caption)
            .opacity(0.8)
          Button("恢复全部频道") {
            store.restoreAllTopics()
          }
          .font(.subheadline.bold())
          .foregroundStyle(.black)
          .padding(.horizontal, 14)
          .padding(.vertical, 9)
          .background(Theme.brandYellow, in: Capsule())
          .padding(.top, 6)
        }
        Spacer()
      }
      .foregroundStyle(Theme.bannerForeground(scheme))
      .padding(20)
      .background(Theme.bannerBackground(scheme), in: RoundedRectangle(cornerRadius: 20))
    }
  }
}

private struct Exploration: View {
  enum Mode: String { case roam, channel, box }
  struct Draw: Decodable {
    let items: [Post]
    let stations: [String]
  }
  let reader: Reader
  @ObservedObject var store: LibraryStore
  @Environment(\.dismiss) private var dismiss
  @State var mode = Mode.roam
  @State private var showAll = false
  @State private var index = 0
  @State private var posts: [Post] = []
  @State private var loading = true
  @State private var failed = false
  @State private var request = UUID()
  @State private var stations: [String] = []
  @State private var includeFamiliar = false
  @State private var station: String?
  @Environment(\.colorScheme) private var scheme

  private func draw(_ target: Mode, station: String? = nil) {
    if target != .roam { includeFamiliar = false }
    self.station = station
    showAll = false
    index = 0
    mode = target
    loading = true
    request = UUID()
  }

  private var unread: [Post] {
    posts.filter { !store.isRead(postID: $0.id, readAt: $0.read_at) }
  }

  private func detail(_ post: Post) -> some View {
    Detail(reader: reader, store: store, id: post.id, scene: "explore", allowEvent: false)
      .onDisappear { if mode == .box { loading = true; request = UUID() } }
  }

  private var box: some View {
    ScrollView {
      VStack(spacing: 18) {
        if !unread.isEmpty {
          let card = unread[index % unread.count]
          VStack(spacing: 18) {
            PostThumb(reader: reader, post: card, size: CGSize(width: 160, height: 128))
            Text(store.displayTitle(for: card).text)
              .font(.system(.title2, design: .serif, weight: .bold))
              .multilineTextAlignment(.center)
            Text((card.exploration_topic ?? card.topic) + " · " + card.source).font(.subheadline).foregroundStyle(.secondary)
            NavigationLink("打开这篇") { detail(card) }
              .buttonStyle(.borderedProminent).tint(Theme.brandYellow).foregroundStyle(.black)
          }
          .padding(24).frame(maxWidth: .infinity)
          .background(Color(uiColor: .secondarySystemGroupedBackground), in: RoundedRectangle(cornerRadius: 22))
          .shadow(color: .blue.opacity(0.12), radius: 0, x: 7, y: -7)
          if unread.count > 1 { Button("再抽一张") { index += 1 } }
        } else {
          Text("今天的盲盒已读完").font(.headline)
        }
        Button("查看盲盒全部文章") { showAll = true }
      }.padding(24)
    }
    .background(Color(uiColor: .systemGroupedBackground))
  }

  private var route: some View {
    VStack(spacing: 12) {
      ForEach(Array(stations.enumerated()), id: \.element) { i, topic in
        Button {
          draw(.channel, station: topic)
        } label: {
          HStack {
            TopicStyle.glyph(topic, among: stations)
            Text(topic).font(.subheadline.bold())
          }
          .padding(.horizontal, 16).frame(minHeight: 44)
          .background(Color(uiColor: .systemBackground), in: Capsule())
        }
        .accessibilityLabel(topic)
        .accessibilityIdentifier("station")
        .buttonStyle(.plain)
        .frame(maxWidth: .infinity, alignment: i.isMultiple(of: 2) ? .leading : .trailing)
      }
    }
    .background {
      GeometryReader { geo in
        Path { path in
          let height = geo.size.height / CGFloat(max(stations.count, 1))
          for i in stations.indices {
            let point = CGPoint(x: geo.size.width * (i.isMultiple(of: 2) ? 0.2 : 0.8),
                                y: height * (CGFloat(i) + 0.5))
            if i == 0 { path.move(to: point) }
            else { path.addLine(to: point) }
          }
        }.stroke(.blue.opacity(0.55), style: StrokeStyle(lineWidth: 2, dash: [5, 6]))
      }
    }
    .padding().background(Theme.bannerBackground(scheme), in: RoundedRectangle(cornerRadius: 18))
  }

  var body: some View {
    VStack(spacing: 0) {
      if mode != .roam || posts.isEmpty || failed || loading {
        HStack {
          Button { dismiss() } label: {
            Image(systemName: "chevron.left").frame(width: 44, height: 44)
          }.accessibilityLabel("返回发现")
          Text(mode == .box ? "今日盲盒" : mode == .channel ? "探索频道" : "随机漫游").font(.headline)
          Spacer()
          if mode == .box && !loading && !failed && !posts.isEmpty {
            Text("已读 \(posts.count - unread.count) / \(posts.count)").padding(.trailing)
          }
        }
      }
      if loading {
        Spacer()
        ProgressView()
        Spacer()
      } else if failed {
        ContentUnavailableView {
          Label("暂时无法探索", systemImage: "wifi.exclamationmark")
        } actions: {
          Button("重试") { draw(mode) }
        }
      } else if let first = posts.first {
        if mode == .roam {
          Detail(reader: reader, store: store, id: first.id, scene: "explore", allowEvent: false)
            .id(first.id)
        } else if mode == .box && !showAll {
          box
        } else {
          List {
            Section {
              ForEach(posts) { post in
                NavigationLink {
                  detail(post)
                } label: {
                  HStack {
                    PostThumb(reader: reader, post: post, channels: posts.map(\.topic))
                    VStack(alignment: .leading) {
                      Text(post.exploration_topic ?? post.topic).font(.caption).foregroundStyle(.secondary)
                      Text(store.displayTitle(for: post).text).font(.headline)
                    }
                    if store.isRead(postID: post.id, readAt: post.read_at) {
                      Image(systemName: "checkmark.circle.fill").accessibilityLabel("已读")
                    }
                  }
                }.accessibilityValue(mode == .box ? post.exploration_topic ?? post.topic : post.topic)
                .accessibilityIdentifier("explore-item")
              }
            } header: {
              if mode == .box {
                Button("返回抽卡") { showAll = false }
              } else {
                Label(first.topic, systemImage: "map").font(.title2.bold())
              }
            }
            if mode == .channel && !stations.isEmpty {
              Section("选择下一站") {
                route.listRowInsets(EdgeInsets()).listRowBackground(Color.clear)
              }
            }
          }
        }
      } else {
        ContentUnavailableView {
          Label(includeFamiliar ? "暂时没有可抽取的未读文章" : "暂时没有更多陌生内容", systemImage: "map")
        } description: {
          Text(includeFamiliar ? "过去 24 小时抽过的文章和同一事件不会重复出现。" : "探索只抽取兴趣之外的未读文章，三个入口共用 24 小时去重记录。")
        } actions: {
          if mode == .roam && !includeFamiliar {
            Button("也看看熟悉主题的未读文章") {
              includeFamiliar = true
              draw(.roam)
            }
          }
        }
      }
      Divider()
      HStack(spacing: 16) {
        Button(mode == .roam ? "再来一篇" : "随机漫游") { draw(.roam) }
        if mode != .box { Button("今日盲盒") { draw(.box) } }
        Button(mode == .channel ? "换个频道" : "探索频道") { draw(.channel) }
      }
      .font(.subheadline.bold()).frame(minHeight: 48).disabled(loading)
    }
    .toolbar(.hidden, for: .navigationBar, .tabBar)
    .frame(maxWidth: .infinity, maxHeight: .infinity)
    .contentShape(Rectangle())
    .simultaneousGesture(
      DragGesture(minimumDistance: 20, coordinateSpace: .global)
        .onEnded { value in
          // The embedded reader handles its own swipe back.
          guard mode != .roam || posts.isEmpty || failed || loading,
                value.startLocation.x <= 28 else { return }
          let dx = value.translation.width
          if dx > abs(value.translation.height) * 1.4 &&
              (dx > 80 || value.predictedEndTranslation.width > 160) {
            dismiss()
          }
        }
    )
    .task(id: request) {
      guard loading else { return }
      do {
        var path = URLComponents()
        path.path = "/v1/discover/\(mode.rawValue)"
        if includeFamiliar { path.queryItems = [URLQueryItem(name: "include_familiar", value: "true")] }
        if let station { path.queryItems = [URLQueryItem(name: "topic", value: station)] }
        guard let url = path.string else { throw URLError(.badURL) }
        let response: Draw = try await reader.load(url, method: "POST")
        stations = response.stations
        try Task.checkCancellation()
        posts = response.items
        store.ingest(posts)
        failed = false
      } catch {
        if Task.isCancelled { return }
        failed = true
      }
      loading = false
    }
  }
}

struct ChannelFeedView: View {
  let reader: Reader
  @ObservedObject var store: LibraryStore
  let topic: String
  @State private var posts: [Post] = []
  @State private var cursor: String?
  @State private var loading = false
  @State private var failed = false

  func load(reset: Bool = true) async {
    if loading { return }
    loading = true
    defer { loading = false }
    let encoded = store.encodeQuery(topic)
    var path = "/v1/posts?mode=latest&topic=\(encoded)"
    if !reset, let cursor { path += "&cursor=\(cursor)" }
    do {
      let page: Page = try await reader.load(path)
      if reset {
        posts = page.items
      } else {
        posts += page.items
      }
      cursor = page.next
      store.ingest(page.items)
      failed = false
    } catch {
      failed = true
    }
  }

  var body: some View {
    ScrollView {
      LazyVStack(spacing: 10) {
        StateErrorBar(store: store)
        ForEach(posts) { post in
          Card(reader: reader, store: store, post: post, feedMode: "channel")
        }
        if failed {
          Button("加载失败，重试") { Task { await load(reset: posts.isEmpty) } }.padding()
        } else if let cursor {
          ProgressView().padding().task(id: cursor) { await load(reset: false) }
        } else if posts.isEmpty && !loading {
          ContentUnavailableView("这个频道暂无内容", systemImage: TopicStyle.symbol(for: topic))
            .padding(24)
        } else if !posts.isEmpty {
          Text("已经到底了").foregroundStyle(.secondary).padding()
        }
      }
      .padding(10)
    }
    .background(Color(uiColor: .systemGroupedBackground))
    .navigationTitle(topic)
    .navigationBarTitleDisplayMode(.inline)
    .refreshable { await load(reset: true) }
    .task {
      if posts.isEmpty { await load(reset: true) }
    }
  }
}

struct HiddenTopicsView: View {
  @ObservedObject var store: LibraryStore

  var body: some View {
    List {
      if store.errorMessage != nil {
        Section {
          StateErrorBar(store: store)
            .listRowInsets(EdgeInsets())
            .listRowBackground(Color.clear)
        }
      }
      Section("频道显示") {
        if store.channels.isEmpty {
          Text("暂无频道").foregroundStyle(.secondary)
        }
        ForEach(store.channels) { channel in
          Toggle(
            isOn: Binding(
              get: { store.hiddenTopics.contains(channel.topic) },
              set: { hidden in
                store.setTopicHidden(channel.topic, hidden: hidden)
              }
            )
          ) {
            HStack {
              Text("隐藏「\(channel.topic)」")
              Spacer()
              Text("\(channel.count) 篇").font(.caption).foregroundStyle(.secondary)
            }
          }
          .tint(Theme.statusHealthy)
          .accessibilityIdentifier("hide-topic-\(channel.topic)")
        }
      }
      Section {
        Button("恢复全部频道") {
          store.restoreAllTopics()
        }
        .disabled(store.hiddenTopics.isEmpty)
        .accessibilityIdentifier("restore-all-topics")
      } footer: {
        Text("隐藏频道仅影响首页推荐和发现页展示，不会删除你的收藏或历史记录。")
      }
    }
    .navigationTitle("兴趣与屏蔽")
    .task { await store.loadChannels() }
  }
}

struct PostCollectionView: View {
  let reader: Reader
  @ObservedObject var store: LibraryStore
  let title: String
  let path: String
  let emptyText: String
  @State private var items: [Post] = []
  @State private var loading = false
  @State private var failed = false

  func reload() async {
    loading = true
    defer { loading = false }
    do {
      let list: [Post] = try await reader.load(path)
      items = list
      store.ingest(list)
      failed = false
    } catch {
      failed = true
    }
  }

  var body: some View {
    ScrollView {
      LazyVStack(spacing: 10) {
        StateErrorBar(store: store)
        if failed {
          Button("加载失败，点此重试") { Task { await reload() } }.padding(30)
        } else if items.isEmpty && !loading {
          ContentUnavailableView(emptyText, systemImage: "tray").padding(30)
        } else {
          ForEach(items) { post in
            NavigationLink {
              Detail(reader: reader, store: store, id: post.id, scene: path == "/v1/history" ? "history" : "likes")
            } label: {
              HStack(spacing: 12) {
                PostThumb(reader: reader, post: post)
                VStack(alignment: .leading, spacing: 5) {
                  let display = store.displayTitle(for: post)
                  TranslatedListTitle(
                    text: display.text,
                    isTranslated: display.isTranslated,
                    lineLimit: 2
                  )
                  Text("\(post.source) · #\(post.topic)")
                    .font(.caption)
                    .foregroundStyle(.secondary)
                }
                Spacer(minLength: 0)
              }
              .padding(12)
              .background(
                Color(uiColor: .secondarySystemGroupedBackground),
                in: RoundedRectangle(cornerRadius: 16)
              )
            }
            .buttonStyle(.plain)
            .accessibilityIdentifier("collection-post-\(post.id)")
          }
        }
      }
      .padding(12)
    }
    .background(Color(uiColor: .systemGroupedBackground))
    .navigationTitle(title)
    .navigationBarTitleDisplayMode(.inline)
    .refreshable { await reload() }
    .task { await reload() }
  }
}
