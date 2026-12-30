import SwiftUI

enum SearchScope: String {
  case all
  case saved

  var title: String { self == .saved ? "搜索收藏" : "搜索全部" }
  var placeholder: String {
    self == .saved ? "搜索标题、正文、标签或备注" : "搜索标题、正文、来源或频道"
  }
}

struct SearchView: View {
  let reader: Reader
  @ObservedObject var store: LibraryStore
  let scope: SearchScope
  @FocusState private var inputFocused: Bool
  @State private var query = ""
  @State private var submitted = ""
  @State private var results: [Post] = []
  @State private var searching = false
  @State private var failed = false
  @Environment(\.dynamicTypeSize) private var dynamicTypeSize

  @State private var hasMore = false
  @State private var searchID = UUID()

  private func performSearch(_ text: String, append: Bool = false) async {
    let request = UUID()
    searchID = request
    let offset = append ? results.count : 0
    let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
    inputFocused = false
    submitted = trimmed
    failed = false
    guard !trimmed.isEmpty else {
      searching = false
      results = []
      return
    }
    searching = true
    defer { if searchID == request { searching = false } }
    let encoded = store.encodeQuery(trimmed)
    do {
      let page = scope == .saved ? "&limit=31&offset=\(offset)" : ""
      let resp: SearchResponse = try await reader.load(
        "/v1/search?q=\(encoded)&scope=\(scope.rawValue)" + page)
      guard request == searchID else { return }
      hasMore = scope == .saved && resp.items.count > 30
      let loaded = hasMore ? Array(resp.items.prefix(30)) : resp.items
      if append {
        let existing = Set(results.map(\.id))
        results += loaded.filter { !existing.contains($0.id) }
      } else { results = loaded }
      store.ingest(resp.items)
    } catch {
      if searchID == request { failed = true }
    }
  }

  private func clear() {
    searchID = UUID()
    searching = false
    query = ""
    submitted = ""
    results = []
    failed = false
  }

  var body: some View {
    VStack(spacing: 0) {
      HStack(spacing: 8) {
        HStack {
          Image(systemName: "magnifyingglass").foregroundStyle(.secondary)
          TextField(scope.placeholder, text: $query)
            .textInputAutocapitalization(.never)
            .autocorrectionDisabled()
            .focused($inputFocused)
            .submitLabel(.search)
            .onSubmit { Task { await performSearch(query) } }
            .accessibilityIdentifier("search-input")
          if !query.isEmpty {
            Button {
              clear()
              inputFocused = true
            } label: {
              Image(systemName: "xmark.circle.fill").foregroundStyle(.secondary)
            }
            .accessibilityLabel("清空")
            if hasMore {
              Button("加载更多") { Task { await performSearch(submitted, append: true) } }
                .disabled(searching)
            }
          }
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 9)
        .background(Color(uiColor: .secondarySystemGroupedBackground), in: RoundedRectangle(cornerRadius: 12))

        Button("搜索") {
          Task { await performSearch(query) }
        }
        .fontWeight(.semibold)
        .accessibilityIdentifier("search-submit")
      }
      .padding(12)

      StateErrorBar(store: store)

      ScrollView {
        LazyVStack(spacing: 10) {
          if searching && results.isEmpty {
            ProgressView().padding(30)
          } else if failed {
            Button("搜索失败，点此重试") {
              Task { await performSearch(query) }
            }
            .padding(30)
          } else if submitted.isEmpty {
            VStack(spacing: 14) {
              Image(systemName: scope == .saved ? "bookmark" : "text.magnifyingglass")
                .font(.title2.weight(.medium)).foregroundStyle(.black)
                .frame(width: 54, height: 54).background(Theme.brandYellow, in: Circle())
              Text(scope == .saved ? "输入关键词搜索你的收藏" : "输入关键词搜索全库文章、正文和讨论")
              .font(.footnote)
              .foregroundStyle(.secondary)
            }.frame(maxWidth: .infinity).padding(.top, 54)
          } else if results.isEmpty {
            VStack(spacing: 12) {
              Image(systemName: "magnifyingglass").font(.largeTitle).foregroundStyle(.secondary)
              Text("没有找到相关内容").font(.headline)
              Button("清空搜索") { clear() }
                .buttonStyle(.borderedProminent)
                .tint(Theme.brandYellow)
                .foregroundStyle(.black)
                .accessibilityIdentifier("clear-search")
            }
            .padding(36)
          } else {
            ForEach(results) { post in
              NavigationLink {
                Detail(reader: reader, store: store, id: post.id, scene: "search")
              } label: {
                HStack(spacing: 12) {
                  PostThumb(reader: reader, post: post)
                  VStack(alignment: .leading, spacing: 5) {
                    let display = store.displayTitle(for: post)
                    TranslatedListTitle(
                      text: display.text,
                      isTranslated: display.isTranslated,
                      lineLimit: dynamicTypeSize.isAccessibilitySize ? nil : 3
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
              .accessibilityIdentifier("search-result-\(post.id)")
            }
          }
        }
        .padding(.horizontal, 12)
        .padding(.bottom, 16)
      }
      .background(Color(uiColor: .systemGroupedBackground))
    }
    .onAppear {
      inputFocused = submitted.isEmpty
      if scope == .saved && !submitted.isEmpty { Task { await performSearch(submitted) } }
    }
    .scrollDismissesKeyboard(.interactively)
    .navigationTitle(scope.title)
    .navigationBarTitleDisplayMode(.inline)
    .onChange(of: store.saveVersion) { _, _ in
      if scope == .saved && !submitted.isEmpty {
        Task { await performSearch(submitted) }
      }
    }
  }
}
