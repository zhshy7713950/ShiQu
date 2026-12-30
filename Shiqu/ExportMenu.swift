import SwiftUI

struct ExportMenu: View {
  let reader: Reader
  let title: String
  var ids: [Int]? = nil
  var folder: Int? = nil
  @State private var job: Task<Void, Never>?
  @State private var file: URL?
  @State private var sharing = false
  @State private var failure = ""

  var body: some View {
    Group {
      if job != nil {
        Button("取消导出") { job?.cancel() }
      } else {
        Menu(title) {
          ForEach(["Markdown", "HTML", "JSON", "CSV", "PDF", "ZIP"], id: \.self) { format in
            Button(format == "ZIP" ? "完整 ZIP" : format) {
              job = Task { await export(format.lowercased()) }
            }
          }
          Text("解压后查看文件及 manifest.json 中的跳过项")
        }
      }
    }
    .sheet(isPresented: $sharing, onDismiss: clean) {
      if let file { ArticleShareSheet(url: file) {} }
    }
    .onDisappear {
      job?.cancel()
      if !sharing { clean() }
    }
    .alert("导出失败", isPresented: Binding(get: { !failure.isEmpty }, set: { _ in failure = "" })) {
      Button("好") {}
    } message: { Text(failure) }
  }

  private func clean() {
    if let file { try? FileManager.default.removeItem(at: file) }
    file = nil
  }

  private func export(_ format: String) async {
    defer { job = nil }
    do {
      struct Scope: Encodable {
        let format: String
        let ids: [Int]?
        let folder_id: Int?
      }
      let body = try JSONEncoder().encode(Scope(format: format, ids: ids, folder_id: folder))
      let request = try reader.request("/v1/exports", method: "POST", body: body)
      let (tmp, response) = try await Reader.network.download(for: request)
      defer { try? FileManager.default.removeItem(at: tmp) }
      if (response as? HTTPURLResponse)?.statusCode != 200 {
        try await reader.validate(response, data: Data(contentsOf: tmp))
      }
      try Task.checkCancellation()
      let url = FileManager.default.temporaryDirectory
        .appendingPathComponent("拾趣-\(format)-\(UUID().uuidString).zip")
      try FileManager.default.moveItem(at: tmp, to: url)
      file = url
      sharing = true
    } catch {
      if !Task.isCancelled { failure = (error as? ServiceFailure)?.detail ?? "请检查连接后重试" }
    }
  }
}
