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

  private var featuredChannel: ChannelItem? {
    visibleChannels.first { $0.count > 0 } ?? visibleChannels.first
  }

  func loadHot(offset: Int = 0) async {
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
                      Image(systemName: TopicStyle.symbol(for: channel.topic))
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
                if idx > 0 { Divider() }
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
                    PostThumb(reader: reader, post: post, size: CGSize(width: 68, height: 56))
                  }
                  .padding(.vertical, 4)
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("hot-item-\(post.id)")
              }
            }
          }
          .padding(16)
          .background(
            Color(uiColor: .secondarySystemGroupedBackground),
            in: RoundedRectangle(cornerRadius: 20)
          )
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
    .task { await reload() }
    .onChange(of: store.preferencesSyncedVersion) { _, _ in
      Task { await loadHot(offset: 0) }
    }
  }

  @ViewBuilder
  private var bannerCard: some View {
    if let featured = featuredChannel {
      NavigationLink {
        ChannelFeedView(reader: reader, store: store, topic: featured.topic)
      } label: {
        HStack {
          VStack(alignment: .leading, spacing: 6) {
            Text("浏览频道").font(.system(.title2, design: .serif, weight: .bold))
            Text("\(featured.topic) · 当前 \(featured.count) 篇内容")
              .font(.subheadline)
              .opacity(0.8)
            Label("进入频道", systemImage: "paperplane.fill")
              .font(.subheadline.bold())
              .foregroundStyle(.black)
              .padding(.horizontal, 14)
              .padding(.vertical, 9)
              .background(Theme.brandYellow, in: Capsule())
              .padding(.top, 8)
          }
          Spacer()
          if !dynamicTypeSize.isAccessibilitySize {
            Image(systemName: "paperplane.circle.fill")
              .font(.system(size: 64))
              .foregroundStyle(Theme.bannerForeground(scheme).opacity(0.22))
          }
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
