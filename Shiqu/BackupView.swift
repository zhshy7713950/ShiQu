import SwiftUI

private struct BackupStatus: Decodable {
  struct Point: Decodable, Identifiable {
    let id: String
    let created, total, added: Int
  }
  struct Record: Decodable {
    let created: Int
    let action: String
    let ok: Bool
    let directory: String?
  }
  let points: [Point]
  let records: [Record]
  let same_disk, available: Bool
}

struct BackupView: View {
  let reader: Reader
  @State private var status: BackupStatus?
  @State private var busy = false
  @State private var message = ""
  @State private var target: String?

  private func run(_ path: String = "") async {
    guard !busy else { return }
    busy = true
    defer { busy = false }
    message = ""
    do {
      if !path.isEmpty {
        struct Receipt: Decodable { let directory: String? }
        let result: Receipt = try await reader.load(path, method: "POST")
        message = result.directory.map { "已恢复到 " + $0 }
          ?? (path.hasSuffix("verify") ? "验证通过" : "备份完成")
      }
      status = try await reader.load("/v1/backups")
    } catch {
      message = (error as? ServiceFailure)?.detail ?? "无法确认结果，请下拉刷新记录"
      status = try? await reader.load("/v1/backups")
    }
  }

  var body: some View {
    List {
      Section {
        Button("立即备份") { Task { await run("/v1/backups") } }
        if busy { ProgressView() }
        if !message.isEmpty { Text(message).textSelection(.enabled) }
        if status?.available == false { Text("请检查备份挂载与清单").foregroundStyle(.orange) }
        if status?.same_disk == true { Text("同盘备份无法抵御磁盘故障").foregroundStyle(.orange) }
      } footer: {
        Text("每日自动备份并验证，失败后每 30 分钟重试。保留 7 日、4 周、6 月。请单独保管密钥。")
      }
      Section("恢复点") {
        ForEach(status?.points ?? []) { point in
          VStack(alignment: .leading, spacing: 8) {
            Text(Date(timeIntervalSince1970: Double(point.created)).formatted())
            Text("总量 \(size(point.total)) · 新增 \(size(point.added))")
              .font(.footnote).foregroundStyle(.secondary)
            HStack {
              Button("验证") { Task { await run("/v1/backups/\(point.id)/verify") } }
              Spacer()
              Button("恢复到新目录") { target = point.id }
            }.buttonStyle(.borderless)
          }
        }
      }
      Section("最近记录") {
        ForEach(Array((status?.records ?? []).enumerated()), id: \.offset) { _, row in
          let title = ["daily":"自动备份与验证","verify":"验证","restore":"隔离恢复","backup":"立即备份"][row.action] ?? row.action
          VStack(alignment: .leading) {
            Text(title + (row.ok ? "成功" : "失败"))
            Text(Date(timeIntervalSince1970: Double(row.created)).formatted()).foregroundStyle(.secondary)
            if let directory = row.directory { Text(directory).textSelection(.enabled) }
          }.font(.footnote)
        }
      }
    }
    .disabled(busy)
    .navigationTitle("备份与恢复")
    .task { await run() }
    .refreshable { await run() }
    .confirmationDialog("恢复到 NAS 新目录，现用服务保持不变", isPresented: Binding(
      get: { target != nil }, set: { if !$0 { target = nil } }), titleVisibility: .visible, presenting: target
    ) { id in
      Button("确认恢复") { Task { await run("/v1/backups/\(id)/restore") } }
      Button("取消", role: .cancel) {}
    }
  }

  private func size(_ bytes: Int) -> String {
    ByteCountFormatter.string(fromByteCount: Int64(bytes), countStyle: .file)
  }
}
