import SwiftUI

private struct Listing: Decodable, Identifiable {
  let name, url, category, language, basis: String
  let admitted: Bool
  let source: SourceItem?
  var id: String { url }
  var state: String {
    guard admitted else { return "暂不可用" }
    guard let source else { return "未订阅" }
    return source.enabled ? "已订阅" : "已暂停"
  }
  var health: String {
    guard let source else { return "暂无采集记录" }
    if source.failures > 0 { return source.last_error }
    guard let time = source.last_success else { return "暂无采集记录" }
    return "上次成功 " + Date(timeIntervalSince1970: Double(time)).formatted()
  }
}

struct SourceSquare: View {
  let reader: Reader
  @State private var rows: [Listing] = []
  @State private var language = ""
  @State private var category = ""
  @State private var manual = ""
  @State private var query = ""
  @State private var error = ""

  private var matches: [Listing] {
    rows.filter {
      (language.isEmpty || $0.language == language)
        && (category.isEmpty || $0.category == category)
        && (query.isEmpty || $0.name.localizedCaseInsensitiveContains(query))
    }
  }

  private func reload() async {
    do {
      rows = try await reader.load("/v1/square")
      error = ""
    } catch {
      self.error = "目录更新失败，下拉重试"
    }
  }

  var body: some View {
    List {
      Section {
        TextField("搜索来源名称", text: $query)
          .autocorrectionDisabled()
        HStack {
          Menu(language.isEmpty ? "全部语言" : language == "zh" ? "中文" : "英文") {
            Button("全部语言") { language = "" }
            Button("中文") { language = "zh" }
            Button("英文") { language = "en" }
          }.accessibilityIdentifier("语言")
          Spacer()
          Menu(category.isEmpty ? "全部分类" : category) {
            Button("全部分类") { category = "" }
            ForEach(Set(rows.map(\.category)).sorted(), id: \.self) { value in
              Button(value) { category = value }
            }
          }.accessibilityIdentifier("分类")
        }.buttonStyle(.borderless)
      }
      Section {
        DisclosureGroup("手动添加公开 RSS") {
          TextField("订阅地址", text: $manual)
            .keyboardType(.URL).textInputAutocapitalization(.never).autocorrectionDisabled()
          Text("仅订阅允许公开阅读的来源，保留标题与原文链接。").font(.caption)
          Subscribe(reader: reader, label: "验证并添加", urls: manual.isEmpty ? [] : [manual], refresh: reload)
        }
        NavigationLink("管理订阅、暂停与取消") { SourcesView(reader: reader) }
        if !category.isEmpty && !matches.isEmpty {
          Subscribe(reader: reader, label: "订阅当前专题（\(matches.count)）",
                    urls: matches.map(\.url), refresh: reload)
        }
      }
      if !error.isEmpty { Text(error) }
      Section("找到 \(matches.count) 个来源") {
        ForEach(matches) { row in
          NavigationLink {
            SourcePreview(reader: reader, row: row)
          } label: {
            VStack(alignment: .leading, spacing: 6) {
              Text(row.name).font(.headline)
              Text("\(row.category) · \(row.language == "zh" ? "中文" : "英文") · \(row.state)")
                .font(.subheadline).foregroundStyle(.secondary)
              if row.source != nil { Text(row.health).font(.caption) }
            }
          }.accessibilityIdentifier("preview-" + row.name)
        }
      }
    }
    .navigationTitle("信息源广场")
    .navigationBarTitleDisplayMode(.inline)
    .scrollDismissesKeyboard(.immediately)
    .task { await reload() }
    .refreshable { await reload() }
  }
}

private struct SourcePreview: View {
  struct Preview: Decodable {
    struct Article: Decodable { let title, link: String }
    let gap: Double?
    let items: [Article]
  }
  let reader: Reader
  let row: Listing
  @State private var preview: Preview?
  @State private var error = ""

  func load() async {
    guard row.admitted else { return }
    do {
      preview = try await reader.load("/v1/square/preview", method: "POST",
                                      body: JSONEncoder().encode(["url": row.url]))
      error = ""
    } catch {
      self.error = (error as? ServiceFailure)?.detail ?? "预览失败"
    }
  }

  var body: some View {
    List {
      Section {
        Text(row.health)
        Text(row.admitted ? row.basis : "访问受限或许可待核").font(.footnote)
        Text(row.url).font(.caption).foregroundStyle(.secondary).textSelection(.enabled)
      }
      if row.admitted {
        if row.source == nil {
          Subscribe(reader: reader, label: "订阅此来源", urls: [row.url], refresh: {})
        } else {
          NavigationLink("管理订阅、暂停与取消") { SourcesView(reader: reader) }
        }
        Section("最近文章") {
          if let preview {
            if let gap = preview.gap {
              Text("样本平均发布间隔约 \(max(1, Int(gap / 60))) 分钟").font(.caption)
            } else { Text("暂无更新频率数据") }
            ForEach(preview.items.indices, id: \.self) { i in
              let item = preview.items[i]
              if let url = URL(string: item.link), ["http", "https"].contains(url.scheme) {
                Link(item.title, destination: url)
              } else { Text(item.title) }
            }
          } else if !error.isEmpty {
            Text(error)
            Button("重试") { Task { await load() } }
          } else { ProgressView() }
        }
      }
    }
    .navigationTitle(row.name)
    .navigationBarTitleDisplayMode(.inline)
    .task { await load() }
  }
}

private struct Subscribe: View {
  struct Result: Decodable {
    let url, message, status: String
  }
  let reader: Reader
  let label: String
  let urls: [String]
  let refresh: () async -> Void
  @State private var results: [Result] = []
  @State private var busy = false

  func merge(_ incoming: [Result], _ selected: [String]) {
    if selected == urls {
      results = incoming
    } else if let index = results.firstIndex(where: { selected.contains($0.url) }),
              let item = incoming.first {
      results[index] = item
    }
  }

  func send(_ selected: [String]) async {
    busy = true
    defer { busy = false }
    do {
      let received: [Result] = try await reader.load("/v1/square/subscribe", method: "POST",
                                      body: JSONEncoder().encode(["urls": selected]))
      merge(received, selected)
    } catch {
      merge(selected.map { Result(url: $0, message: "未收到结果", status: "failed") }, selected)
    }
    await refresh()
  }

  var body: some View {
    if urls.count == 1, let result = results.first, result.url == urls.first,
       result.status != "failed" {
      NavigationLink("管理订阅、暂停与取消") { SourcesView(reader: reader) }
    } else {
      Button(label) { Task { await send(urls) } }
        .buttonStyle(.borderedProminent).tint(.yellow).foregroundStyle(.black)
        .disabled(busy || urls.isEmpty)
    }
    if busy { ProgressView() }
    ForEach(results.indices, id: \.self) { i in
      let result = results[i]
      VStack(alignment: .leading) {
        Text(result.message)
        if result.status == "failed" {
          Text(result.url).font(.caption).foregroundStyle(.secondary)
          Button("重试此项") { Task { await send([result.url]) } }
            .buttonStyle(.bordered).disabled(busy)
        }
      }
    }
  }
}
