import SwiftUI

struct SourceItem: Decodable, Identifiable {
  let id: Int
  let name: String
  let url: String
  let topic: String
  let interval_sec: Int
  let allow_extract: Bool
  let comment_options: [String]?
  let can_extract: Bool?
  let comment_policy: String?
  let comment_policy_note: String?
  let enabled: Bool
  let next_due: Int
  let failures: Int
  let last_success: Int?
  let last_attempt: Int?
  let last_error: String
  let last_added: Int
  let sample_id: Int?

  var intervalLabel: String {
    if interval_sec < 3600 { return "\(interval_sec / 60) 分钟" }
    return "\(interval_sec / 3600) 小时"
  }
}

struct SourcesView: View {
  let reader: Reader
  @State private var issuesOnly = false
  private var issues: [SourceItem] {
    sources.filter { $0.enabled && ($0.failures > 0 || $0.last_success == nil || $0.sample_id == nil) }
  }
  @State private var sources: [SourceItem] = []
  @State private var message = ""
  @State private var busyID: Int?
  @State private var editing: SourceItem?
  @State private var showAdd = false
  @State private var confirmDelete: SourceItem?
  @Environment(\.colorScheme) private var scheme
  @Environment(\.dynamicTypeSize) private var dynamicTypeSize

  func reload() async {
    do {
      sources = try await reader.load("/v1/sources")
    } catch let err as ServiceFailure {
      message = err.detail
    } catch {
      message = "加载订阅列表失败"
    }
  }

  func toggle(_ item: SourceItem) async {
    busyID = item.id
    defer { busyID = nil }
    do {
      let body = try JSONEncoder().encode(["enabled": !item.enabled])
      let _: SourceItem = try await reader.load(
        "/v1/sources/\(item.id)", method: "PATCH", body: body)
      message = item.enabled ? "已暂停 \(item.name)" : "已恢复 \(item.name)"
      await reload()
    } catch let err as ServiceFailure {
      message = err.detail
    } catch {
      message = "更新订阅状态失败"
    }
  }

  func refresh(_ item: SourceItem) async {
    struct RefreshResult: Decodable {
      let added: Int
      let source: SourceItem
    }
    busyID = item.id
    defer { busyID = nil }
    do {
      let res: RefreshResult = try await reader.load(
        "/v1/sources/\(item.id)/refresh", method: "POST")
      message = res.added == 0 ? "\(item.name)：没有新增" : "\(item.name)：新增 \(res.added) 条"
      await reload()
    } catch let err as ServiceFailure {
      message = err.detail
      await reload()
    } catch let error as URLError where error.code == .timedOut {
      message = "等待超时，采集可能仍在继续。稍后下拉查看结果"
      await reload()
    } catch {
      message = "刷新失败"
      await reload()
    }
  }

  func remove(_ item: SourceItem) async {
    busyID = item.id
    defer { busyID = nil }
    do {
      _ = try await reader.data("/v1/sources/\(item.id)", method: "DELETE")
      message = "已移除 \(item.name)，既有文章已保留"
      await reload()
    } catch let err as ServiceFailure {
      message = err.detail
    } catch {
      message = "移除失败"
    }
  }

  var body: some View {
    List {
      if !message.isEmpty {
        Text(message).font(.footnote).foregroundStyle(.secondary)
          .accessibilityIdentifier("source-message")
      }
      if sources.isEmpty {
        Text("还没有订阅源，点右上角添加").foregroundStyle(.secondary)
      }
      if !issues.isEmpty || issuesOnly {
        Toggle(isOn: $issuesOnly) {
          Label("只看待检查的源（\(issues.count)）", systemImage: "line.3.horizontal.decrease.circle")
            .font(.subheadline.weight(.medium))
        }.tint(Theme.accentText(scheme))
      }
      ForEach(issuesOnly ? issues : sources) { item in
        VStack(alignment: .leading, spacing: 6) {
          HStack {
            if busyID == item.id { ProgressView().controlSize(.small) }
            Text(item.name).font(.headline).layoutPriority(1)
            Text("# \(item.topic)").font(.caption2.bold())
              .foregroundStyle(Theme.tagForeground(scheme))
              .padding(.horizontal, 8).padding(.vertical, 3)
              .background(Theme.tagBackground(scheme), in: Capsule())
            Spacer()
            Text(!item.enabled ? "已暂停" : (item.failures > 0 ? "异常" : (item.last_success == nil ? "待更新" : (item.sample_id == nil ? "暂无文章" : "正常"))))
              .font(.caption.bold())
              .foregroundStyle(!item.enabled ? Color.secondary : (item.failures > 0 ? Color.red : (item.sample_id == nil ? Color.secondary : Color.green)))
          }
          Text(item.url).font(.caption).foregroundStyle(.secondary).lineLimit(1)
            .truncationMode(.middle)
            .contextMenu { Button("复制订阅地址") { UIPasteboard.general.string = item.url } }
          HStack(spacing: 12) {
            Text("每 \(item.intervalLabel)")
            if let last = item.last_success {
              Text("成功 \(Date(timeIntervalSince1970: Double(last)).formatted(.dateTime.hour().minute()))")
            } else {
              Text("尚未成功")
            }
            Text("新增 \(item.last_added)")
          }.font(.caption2).foregroundStyle(.secondary)
          if !item.last_error.isEmpty {
            Text(item.last_error).font(.caption).foregroundStyle(.red)
          }
          if dynamicTypeSize.isAccessibilitySize {
            VStack(alignment: .leading, spacing: 8) {
              HStack(spacing: 16) {
                Button("刷新") { Task { await refresh(item) } }
                  .disabled(!item.enabled || busyID == item.id)
                Button(item.enabled ? "暂停" : "恢复") { Task { await toggle(item) } }
                  .disabled(busyID == item.id)
              }
              HStack(spacing: 16) {
                Button("编辑") { editing = item }
                Spacer()
                Button("移除", role: .destructive) { confirmDelete = item }
                  .disabled(busyID == item.id)
              }
            }
            .font(.subheadline)
            .buttonStyle(.borderless)
            .padding(.top, 4)
          } else {
            HStack(spacing: 16) {
              Button("刷新") { Task { await refresh(item) } }
                .disabled(!item.enabled || busyID == item.id)
              Button(item.enabled ? "暂停" : "恢复") { Task { await toggle(item) } }
                .disabled(busyID == item.id)
              Button("编辑") { editing = item }
              Spacer()
              Button("移除", role: .destructive) { confirmDelete = item }
                .disabled(busyID == item.id)
            }
            .font(.subheadline)
            .buttonStyle(.borderless)
            .padding(.top, 4)
          }
        }
        .padding(.vertical, 6)
        .swipeActions(edge: .leading) {
          Button { Task { await refresh(item) } } label: {
            Label("立即更新", systemImage: "arrow.clockwise")
          }.tint(Theme.accentText(scheme)).disabled(!item.enabled || busyID != nil)
        }
        .accessibilityIdentifier("source-\(item.id)")
      }
    }
    .navigationTitle("信息源")
    .toolbar {
      ToolbarItem(placement: .topBarTrailing) {
        Button {
          showAdd = true
        } label: {
          Label("添加订阅", systemImage: "plus")
        }.accessibilityIdentifier("add-source")
      }
    }
    .refreshable { await reload() }
    .task { await reload() }
    .sheet(isPresented: $showAdd) {
      SourceEditor(reader: reader, existing: nil) { saved in
        message = "已添加 \(saved.name)"
        Task { await reload() }
      }
    }
    .sheet(item: $editing) { item in
      SourceEditor(reader: reader, existing: item) { saved in
        message = "已保存 \(saved.name)"
        Task { await reload() }
      }
    }
    .confirmationDialog(
      "移除订阅源？",
      isPresented: Binding(
        get: { confirmDelete != nil },
        set: { if !$0 { confirmDelete = nil } }),
      titleVisibility: .visible
    ) {
      if let target = confirmDelete {
        Button("移除 \(target.name)", role: .destructive) {
          confirmDelete = nil
          Task { await remove(target) }
        }
      }
      Button("取消", role: .cancel) { confirmDelete = nil }
    } message: {
      Text("移除后不再抓取更新，已收录的文章和个人记录会保留。")
    }
  }
}

struct SourceEditor: View {
  let reader: Reader
  let existing: SourceItem?
  let onSaved: (SourceItem) -> Void
  @Environment(\.dismiss) private var dismiss

  @State private var name = ""
  @State private var url = ""
  @State private var topic = "技术"
  @State private var intervalSec = 7200
  @State private var allowExtract = false
  @State private var commentPolicy = "none"
  @State private var errorText = ""
  @State private var saving = false

  private let commentPolicies = [
    ("none", "不读取（仅原讨论入口）"),
    ("read_only", "仅阅读（不发给 AI）"),
    ("read_and_ai", "允许阅读与 AI 翻译总结"),
  ]

  private let intervals = [
    (1800, "30 分钟"),
    (3600, "1 小时"),
    (7200, "2 小时"),
    (21600, "6 小时"),
    (86400, "24 小时"),
  ]

  struct Payload: Encodable {
    let name: String
    let url: String
    let topic: String
    let interval_sec: Int
    let allow_extract: Bool
    let comment_policy: String
  }

  private var options: [String] {
    guard let existing else { return commentPolicies.map { $0.0 } }
    if url.trimmingCharacters(in: .whitespaces) != existing.url { return ["none"] }
    return existing.comment_options ?? commentPolicies.map { $0.0 }
  }

  private var canExtract: Bool {
    guard let existing else { return true }
    return existing.can_extract != false && url.trimmingCharacters(in: .whitespaces) == existing.url
  }

  func save() async {
    saving = true
    errorText = ""
    defer { saving = false }
    let payload = Payload(
      name: name.trimmingCharacters(in: .whitespaces),
      url: url.trimmingCharacters(in: .whitespaces),
      topic: topic.trimmingCharacters(in: .whitespaces).isEmpty ? "未分类" : topic.trimmingCharacters(in: .whitespaces),
      interval_sec: intervalSec,
      allow_extract: canExtract && allowExtract,
      comment_policy: options.contains(commentPolicy) ? commentPolicy : "none"
    )
    do {
      let data = try JSONEncoder().encode(payload)
      let saved: SourceItem
      if let existing {
        saved = try await reader.load("/v1/sources/\(existing.id)", method: "PATCH", body: data)
      } else {
        saved = try await reader.load("/v1/sources", method: "POST", body: data)
      }
      onSaved(saved)
      dismiss()
    } catch let err as ServiceFailure {
      errorText = err.detail
    } catch {
      errorText = "保存失败，请检查订阅地址"
    }
  }

  var body: some View {
    NavigationStack {
      Form {
        Section("基本信息") {
          TextField("名称", text: $name)
          TextField("订阅地址 (RSS/Atom)", text: $url)
            .keyboardType(.URL)
            .autocorrectionDisabled()
            .textInputAutocapitalization(.never)
          TextField("频道", text: $topic)
        }
        Section("更新策略") {
          Picker("更新周期", selection: $intervalSec) {
            ForEach(intervals, id: \.0) { value, label in
              Text(label).tag(value)
            }
          }
          Toggle("允许补全原文正文", isOn: $allowExtract).tint(Theme.statusHealthy)
            .disabled(!canExtract)
          Picker("评论授权", selection: Binding(
            get: { options.contains(commentPolicy) ? commentPolicy : "none" },
            set: { commentPolicy = $0 }
          )) {
            ForEach(commentPolicies, id: \.0) { value, label in
              Text(label).tag(value).disabled(!options.contains(value))
            }
          }
          .disabled(options.count == 1)
          if let existing, url.trimmingCharacters(in: .whitespaces) != existing.url {
            Text("更换地址后授权会重置，请保存后重新确认。").font(.caption)
          } else if options.count == 1 {
            Text("此来源未开放评论读取，仅可查看原讨论。").font(.caption)
          } else if !options.contains("read_and_ai") {
            Text("此来源的评论仅可阅读，未开放 AI 翻译和总结。").font(.caption)
          } else if let note = existing?.comment_policy_note, !note.isEmpty {
            Text(note).font(.caption).foregroundStyle(.secondary)
          }
        }
        if !errorText.isEmpty {
          Section {
            Text(errorText).foregroundStyle(.red)
          }
        }
      }
      .navigationTitle(existing == nil ? "添加订阅" : "编辑订阅")
      .toolbar {
        ToolbarItem(placement: .cancellationAction) {
          Button("取消") { dismiss() }
        }
        ToolbarItem(placement: .confirmationAction) {
          Button(saving ? "保存中…" : "保存") { Task { await save() } }
            .disabled(saving || name.trimmingCharacters(in: .whitespaces).isEmpty || url.trimmingCharacters(in: .whitespaces).isEmpty)
        }
      }
      .onAppear {
        if let existing {
          name = existing.name
          url = existing.url
          topic = existing.topic
          intervalSec = existing.interval_sec
          allowExtract = existing.allow_extract
          let policy = existing.comment_policy ?? "none"
          commentPolicy = options.contains(policy) ? policy : (options.last ?? "none")
        }
      }
    }
  }
}
