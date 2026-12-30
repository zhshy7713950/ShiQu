import SwiftUI
import PDFKit

let archiveLabels = ["complete": "完整归档", "partial": "部分归档", "failed": "归档失败", "link": "仅链接", "pending": "等待归档"]

private struct Version: Decodable, Identifiable {
  let id, created: Int
  let url, digest, status: String
  var date: Date { Date(timeIntervalSince1970: Double(created)) }
}

private struct ArchiveInfo: Decodable {
  let status, reason: String
  let versions: [Version]
  let retry: Bool
}

struct ArchiveView: View {
  let reader: Reader
  let id: Int
  @State private var info: ArchiveInfo?
  @State private var busy = false
  @State private var error = ""

  private func load(update: Bool = false) async {
    busy = true
    defer { busy = false }
    do {
      let refresh = update && info?.status == "complete"
      let path = "/v1/archives/\(id)" + (refresh ? "?refresh=true" : "")
      info = try await reader.load(path, method: update ? "POST" : "GET")
      error = ""
    } catch { self.error = (error as? ServiceFailure)?.detail ?? "无法读取归档，请刷新" }
  }

  var body: some View {
    List {
      if !error.isEmpty { Text(error).foregroundStyle(.red) }
      if let info {
        Section("NAS 快照") {
          Text(archiveLabels[info.status] ?? info.status).bold()
          if !info.reason.isEmpty { Text(info.reason).foregroundStyle(.secondary) }
          if info.retry {
            Button(info.status == "complete" ? "检查更新" : "重试归档") {
              Task { await load(update: true) }
            }.disabled(busy)
          }
        }
        Section("历史版本") {
          ForEach(info.versions) { version in
            let label = version.id == info.versions.last?.id ? "首版" : (version.id == info.versions.first?.id ? "最新版" : "历史版")
            NavigationLink {
              SnapshotView(reader: reader, version: version, label: label)
            } label: {
              VStack(alignment: .leading, spacing: 6) {
                Text("\(label) · \(archiveLabels[version.status] ?? version.status)")
                Text(version.date.formatted()).font(.footnote)
                Text("SHA-256 \(version.digest.prefix(16))").font(.caption.monospaced()).foregroundStyle(.secondary)
              }
            }
            .accessibilityIdentifier(version.id == info.versions.first?.id ? "archive-current" : "archive-history")
          }
        }
      }
      if busy { ProgressView() }
    }
    .navigationTitle("文章归档")
    .task { await load() }
  }
}

private struct Snapshot: Decodable {
  struct Comment: Decodable { let author, body: String }
  struct Translation: Decodable { let task_type, result_text: String }
  let title, body: String
  let image, author, source, link, discussion_url: String?
  let published: Int?
  let blocks: [ContentBlock]
  let comments: [Comment]
  let translations: [Translation]
}

private struct SnapshotView: View {
  let reader: Reader
  let version: Version
  let label: String
  @State private var article: Snapshot?
  @State private var message = ""
  @Environment(\.colorScheme) private var scheme

  var body: some View {
    ScrollView {
      VStack(alignment: .leading, spacing: 16) {
        if let article {
          Text(article.title).font(.system(.title, design: .serif).bold()).accessibilityIdentifier("snapshot-title")
          Text([article.author,article.source].compactMap { $0 }.joined(separator: " · "))
          if let ts = article.published { Text(Date(timeIntervalSince1970: Double(ts)).formatted()).font(.caption) }
          if let path = article.image { BlockImage(reader: reader, path: path, alt: "封面") }
          if !article.blocks.contains(where: { $0.text != nil }) { Text(article.body) }
          ForEach(Array(article.blocks.enumerated()), id: \.offset) { _, block in
            if let text = block.text { Text(text) }
            if block.type == "image", let path = block.url {
              BlockImage(reader: reader, path: path, alt: block.alt ?? "插图")
            }
            ForEach(block.links ?? [], id: \.self) { link in
              if link.url.hasPrefix("/v1/archives/") {
                NavigationLink(link.text) { Attachment(reader: reader, path: link.url) }
              }
            }
          }
          ForEach(Array(article.translations.enumerated()), id: \.offset) { _, item in
            Divider()
            Text(item.task_type == "summary" ? "摘要" : "翻译").bold()
            Text(item.result_text)
          }
          ForEach(Array(article.comments.enumerated()), id: \.offset) { _, item in
            Divider()
            Text(item.author).bold()
            Text(item.body)
          }
          ForEach([article.link,article.discussion_url].compactMap { $0 }, id: \.self) { path in
            if let url = URL(string: path), ["https","http"].contains(url.scheme) {
              Link(path, destination: url).font(.caption)
            }
          }
        } else if message.isEmpty { ProgressView() } else { Text(message) }
      }.padding(22).frame(maxWidth: .infinity, alignment: .leading)
    }
    .background(Theme.readerPaper(scheme))
    .navigationTitle("\(label) · \(version.date.formatted())")
    .navigationBarTitleDisplayMode(.inline)
    .task {
      do { article = try await reader.load(version.url) }
      catch { message = (error as? ServiceFailure)?.detail ?? "快照加载失败" }
    }
  }
}

private struct Attachment: View {
  let reader: Reader
  let path: String
  @State private var pdf: PDFDocument?
  @State private var failed = false
  var body: some View {
    Group {
      if let pdf { PDFPageView(document: pdf) }
      else if failed { Text("附件不可用") }
      else { ProgressView() }
    }.task {
      if let bytes = try? await reader.data(path) { pdf = PDFDocument(data: bytes) }
      failed = pdf == nil
    }
  }
}

private struct PDFPageView: UIViewRepresentable {
  let document: PDFDocument
  func makeUIView(context: Context) -> PDFView {
    let view = PDFView()
    view.autoScales = true
    view.document = document
    return view
  }
  func updateUIView(_ uiView: PDFView, context: Context) {}
}

struct ArchiveStorage: View {
  struct Usage: Decodable {
    let articles, assets, manifests, limit, total: Int
    let warning, enabled: Bool
  }
  let reader: Reader
  @State private var usage: Usage?
  @State private var input = ""
  @State private var message = ""

  func reload(_ bytes: Int? = nil) async {
    do {
      let data = try bytes.map { try JSONEncoder().encode(["limit": $0]) }
      let result: Usage = try await reader.load("/v1/archive-storage", method: bytes == nil ? "GET" : "PUT", body: data)
      usage = result
      input = String(result.limit)
      message = ""
    } catch { message = "无法读取或修改预警线" }
  }

  var body: some View {
    Form {
      if let usage {
        if usage.enabled {
          Section("归档占用") {
            LabeledContent("总计", value: usage.total.formatted(.byteCount(style: .file)))
            LabeledContent("正文", value: usage.articles.formatted(.byteCount(style: .file)))
            LabeledContent("共享图片与附件", value: usage.assets.formatted(.byteCount(style: .file)))
            LabeledContent("清单", value: usage.manifests.formatted(.byteCount(style: .file)))
          }
          Section("预警线（字节）") {
            TextField("容量", text: $input).keyboardType(.numberPad)
            Button("保存预警线") {
              if let n = Int(input), n > 0 { Task { await reload(n) } } else { message = "请输入正整数" }
            }
            if usage.warning { Text("已达预警线，新增大文件暂停。调整后请重试归档。").foregroundStyle(.orange) }
          }
        } else { Text("NAS 尚未启用归档") }
      }
      if !message.isEmpty { Text(message).foregroundStyle(.red) }
    }
    .navigationTitle("归档容量")
    .task { await reload() }
  }
}

struct ArchiveTrash: View {
  struct Entry: Decodable, Identifiable {
    let id, removed, permanent, saved_version: Int
    let title: String
  }
  let reader: Reader
  @ObservedObject var store: LibraryStore
  @State private var entries = [Entry]()
  @State private var confirm = false
  @State private var message = ""
  @State private var busy = false

  private func change(_ operation: () async throws -> Void) async {
    guard !busy else { return }
    busy = true
    defer { busy = false }
    do {
      try await operation()
      entries = try await reader.load("/v1/archive-trash")
      message = ""
    } catch { message = (error as? ServiceFailure)?.detail ?? "回收站操作失败，请刷新" }
  }

  var body: some View {
    List {
      Section("取消收藏后保留 30 天，长期保留项除外") {
        if !message.isEmpty { Text(message).foregroundStyle(.red) }
        if entries.isEmpty { Text("回收站为空") }
        ForEach(entries) { item in
          VStack(alignment: .leading, spacing: 8) {
            Text(item.title).bold()
            if item.permanent == 1 { Text("长期保留").font(.caption) }
            else {
              Text("到期 " + Date(timeIntervalSince1970: Double(item.removed + 2592000)).formatted()).font(.caption)
            }
            HStack {
              Button("恢复收藏") {
                Task {
                  await change {
                    let data = try JSONSerialization.data(withJSONObject: ["saved": true, "saved_version": item.saved_version] as [String: Any])
                    let result: StateUpdateResult = try await reader.load("/v1/posts/\(item.id)/state", method: "PUT", body: data)
                    store.acceptSave(result)
                    await store.refreshOverview()
                  }
                }
              }
              Spacer()
              Button(item.permanent == 1 ? "取消长期保留" : "长期保留") {
                Task {
                  await change {
                    let data = try JSONEncoder().encode(["permanent": item.permanent == 0])
                    _ = try await reader.data("/v1/archive-trash/\(item.id)", method: "PUT", body: data)
                  }
                }
              }
            }.buttonStyle(.borderless)
            NavigationLink("查看归档") { ArchiveView(reader: reader, id: item.id) }
          }
        }
      }
      if !entries.isEmpty { Button("清空回收站", role: .destructive) { confirm = true } }
    }
    .disabled(busy)
    .confirmationDialog("彻底删除全部归档，包括长期保留的项目？", isPresented: $confirm, titleVisibility: .visible) {
      Button("永久删除", role: .destructive) {
        Task { await change { _ = try await reader.data("/v1/archive-trash?confirm=true", method: "DELETE") } }
      }
    }
    .task { await change {} }
    .refreshable { await change {} }
    .navigationTitle("归档回收站")
  }
}
