import SwiftUI

private struct Watch: Identifiable, Decodable {
  let id: Int
  let kind, name: String
  let aliases: [String]
  let paused: Bool
  var path: String { "/v1/watches/\(id)" }
}

struct WatchLink: View {
  let reader: Reader
  @ObservedObject var store: LibraryStore

  var body: some View {
    NavigationLink {
      WatchList(reader: reader, store: store)
    } label: {
      Label("我的追踪", systemImage: "scope")
        .frame(maxWidth: .infinity, alignment: .leading)
    }
    .accessibilityIdentifier("watch-list")
  }
}

struct WatchStrip: View {
  let reader: Reader
  @ObservedObject var store: LibraryStore
  @Environment(\.colorScheme) private var scheme
  @State private var watches: [Watch] = []
  @State private var adding = false

  func reload() async {
    watches = (try? await reader.load("/v1/watches")) ?? []
  }

  var body: some View {
    VStack(alignment: .leading, spacing: 4) {
      HStack {
        WatchLink(reader: reader, store: store).font(.headline)
        Button { adding = true } label: {
          Image(systemName: "plus").frame(width: 44, height: 44)
        }.accessibilityLabel("快速添加追踪")
      }
      if !watches.isEmpty {
        ScrollView(.horizontal, showsIndicators: false) {
          HStack {
            ForEach(watches) { item in
              NavigationLink {
                WatchResults(reader: reader, store: store, item: item)
              } label: {
                HStack {
                  if item.paused { Image(systemName: "pause.fill").accessibilityLabel("已暂停") }
                  Text(item.name).lineLimit(1)
                }
                .font(.subheadline.bold()).padding(.horizontal, 14).padding(.vertical, 9)
                .foregroundStyle(Theme.tagForeground(scheme))
                .background(Theme.tagBackground(scheme), in: Capsule())
                .frame(minHeight: 44)
              }
              .accessibilityIdentifier("quick-\(item.name)")
            }
          }
        }
      }
    }
    .padding(.horizontal, 12)
    .task { await reload() }
    .sheet(isPresented: $adding) {
      WatchEditor(reader: reader, item: nil) { _ in Task { await reload() } }
    }
  }
}

private struct WatchList: View {
  let reader: Reader
  @ObservedObject var store: LibraryStore
  @State private var items: [Watch]?
  @State private var adding = false
  @State private var failed = false

  func reload() async {
    do {
      items = try await reader.load("/v1/watches")
      failed = false
    } catch {
      if !Task.isCancelled { failed = true }
    }
  }

  var body: some View {
    List {
      if failed {
        Button("追踪加载失败，点此重试") { Task { await reload() } }
      } else if let items {
        if items.isEmpty {
          ContentUnavailableView("还没有追踪", systemImage: "scope",
            description: Text("添加关键词或实体，只在已订阅内容中匹配。"))
        }
        ForEach(items) { item in
          NavigationLink {
            WatchResults(reader: reader, store: store, item: item)
          } label: {
            VStack(alignment: .leading) {
              Text(item.name).font(.headline)
              Text(item.paused ? "\(item.kind) · 已暂停" : item.kind).font(.caption).foregroundStyle(.secondary)
            }
          }
          .accessibilityIdentifier("watch-\(item.name)")
        }
      } else { ProgressView() }
      Button("添加追踪", systemImage: "plus") { adding = true }
    }
    .navigationTitle("我的追踪")
    .task { await reload() }
    .refreshable { await reload() }
    .sheet(isPresented: $adding) {
      WatchEditor(reader: reader, item: nil) { _ in Task { await reload() } }
    }
  }
}

private struct WatchEditor: View {
  let reader: Reader
  let item: Watch?
  let saved: (Watch) -> Void
  @Environment(\.dismiss) private var dismiss
  @State private var kind = "关键词"
  @State private var name = ""
  @State private var aliases = ""
  @State private var message = ""
  @State private var busy = false

  func save() async {
    busy = true
    defer { busy = false }
    let words = aliases.isEmpty ? [] : aliases.components(separatedBy: CharacterSet(charactersIn: ",，、"))
    do {
      let data = try JSONSerialization.data(withJSONObject: ["kind": kind, "name": name, "aliases": words] as [String: Any])
      let result: Watch = try await reader.load(item?.path ?? "/v1/watches",
        method: item == nil ? "POST" : "PUT", body: data)
      saved(result)
      dismiss()
    } catch {
      message = (error as? ServiceFailure)?.detail ?? "保存失败，请重试"
    }
  }

  var body: some View {
    NavigationStack {
      Form {
        Picker("类型", selection: $kind) {
          ForEach(["关键词", "产品", "公司", "人物", "话题"], id: \.self) { Text($0) }
        }.pickerStyle(.menu).accessibilityIdentifier("类型")
        TextField("追踪词", text: $name)
        Section {
          TextField("别名", text: $aliases)
        } footer: { Text("可选。中英文别名用逗号分隔。仅在 NAS 本地匹配。") }
        if !message.isEmpty { Text(message).foregroundStyle(.red) }
      }
      .textInputAutocapitalization(.never).autocorrectionDisabled()
      .navigationTitle(item == nil ? "添加追踪" : "编辑追踪")
      .navigationBarTitleDisplayMode(.inline)
      .toolbar {
        ToolbarItem(placement: .cancellationAction) { Button("取消") { dismiss() } }
        ToolbarItem(placement: .confirmationAction) {
          Button("保存追踪") { Task { await save() } }
        }
      }
      .disabled(busy).interactiveDismissDisabled(busy)
      .onAppear {
        if let item {
          kind = item.kind
          name = item.name
          aliases = item.aliases.joined(separator: ",")
        }
      }
    }
  }
}

private struct WatchMatch: Decodable, Identifiable {
  let post: Post
  let reasons: [String]
  var id: Int { post.id }
}

private struct WatchPage: Decodable {
  let watch: Watch
  let items: [WatchMatch]
  let next: Int?
  let unread: Int
}

private struct WatchResults: View {
  let reader: Reader
  @ObservedObject var store: LibraryStore
  @State var item: Watch
  @Environment(\.dismiss) private var dismiss
  @State private var editing = false
  @State private var matches: [WatchMatch]?
  @State private var deleting = false
  @State private var message = ""

  @State private var unread = 0
  @State private var next: Int?
  @State private var loading = false

  func load(before: Int? = nil) async {
    guard !loading else { return }
    loading = true
    defer { loading = false }
    let query = before.map { "?before=\($0)" } ?? ""
    do {
      let page: WatchPage = try await reader.load(item.path + "/matches" + query)
      item = page.watch
      matches = before == nil ? page.items : (matches ?? []) + page.items
      unread = page.unread
      next = page.next
      store.ingest(page.items.map(\.post))
      message = ""
    } catch {
      if !Task.isCancelled { message = "加载失败，下拉重试" }
    }
  }

  var body: some View {
    List {
      Button(item.paused ? "恢复追踪" : "暂停追踪") {
        Task {
          do {
            let data = try JSONEncoder().encode(["paused": !item.paused])
            item = try await reader.load(item.path, method: "PATCH", body: data)
            await load()
          } catch { message = "更新失败，请重试" }
        }
      }
      Button("编辑追踪") { editing = true }.disabled(item.paused)
      Button("删除追踪", role: .destructive) { deleting = true }
      if !message.isEmpty { Text(message).foregroundStyle(.red) }
      if let matches {
        let newlyRead = matches.filter {
          $0.post.read_at == nil && store.isRead(postID: $0.id, readAt: nil)
        }.count
        Text("未读动态 · \(max(0, unread - newlyRead))").font(.subheadline.bold())
        if matches.isEmpty { Text("暂无匹配").foregroundStyle(.secondary) }
        ForEach(matches) { match in
          NavigationLink {
            Detail(reader: reader, store: store, id: match.id, scene: "discover")
          } label: {
            VStack(alignment: .leading, spacing: 6) {
              Text(store.displayTitle(for: match.post).text).font(.system(.headline, design: .serif))
              Text(match.post.source).font(.caption).foregroundStyle(.secondary)
              Text(match.reasons.joined(separator: "／")).font(.footnote)
            }.padding(.vertical, 4)
          }
        }
        if let next {
          Button("加载更多") { Task { await load(before: next) } }.disabled(loading)
        }
      } else if message.isEmpty { ProgressView() }
    }
    .disabled(loading)
    .task { if matches == nil { await load() } }
    .refreshable { await load() }
    .navigationTitle(item.name)
    .sheet(isPresented: $editing) {
      WatchEditor(reader: reader, item: item) { item = $0; matches = nil; Task { await load() } }
    }
    .alert("删除这条追踪？", isPresented: $deleting) {
      Button("取消", role: .cancel) {}
      Button("确认删除", role: .destructive) {
        Task {
          do {
            _ = try await reader.data(item.path, method: "DELETE")
            dismiss()
          } catch { message = "删除失败，请重试" }
        }
      }
    } message: { Text("原文和收藏会保留。") }
  }
}
