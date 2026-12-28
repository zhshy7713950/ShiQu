import SwiftUI

private enum Dimension: String, Codable, CaseIterable {
  case topic, channel, entity, source

  var title: String {
    switch self {
    case .topic: "细分主题"
    case .channel: "频道"
    case .entity: "实体"
    case .source: "来源"
    }
  }
}

private struct Interest: Codable, Identifiable {
  var dimension: Dimension = .topic
  var name = ""
  var strength = 80
  var manual = true
  var basis: [String: Int] = [:]
  var long = 0.0
  var recent = 0.0
  var day = 0.0
  var change = 0.0
  var id: String { dimension.rawValue + "-" + name }
}

private struct FollowRequest: Encodable {
  let dimension: Dimension
  let name: String
  let strength: Int
  init(_ item: Interest) {
    dimension = item.dimension
    name = item.name
    strength = item.strength
  }
}

private enum LearningMode: String, Decodable { case active, paused, disabled }
private enum LearningAction: String { case pause, resume, disable, reset, clear }

private struct Dashboard: Decodable {
  let items: [Interest]
  let mode: LearningMode
}

struct InterestPanel: View {
  let reader: Reader
  let store: LibraryStore
  let refreshChoice: () async -> Void
  @State private var dashboard: Dashboard?
  @State private var editing: Interest?
  @State private var filter: Dimension?
  @State private var failed = false
  @Environment(\.colorScheme) private var scheme
  @Environment(\.dynamicTypeSize) private var typeSize

  var body: some View {
    Section {
      if failed {
        Button("读取失败，点此重试") { Task { await load() } }
      } else if let loaded = dashboard {
        LazyVGrid(columns: [GridItem(.adaptive(minimum: typeSize.isAccessibilitySize ? 230 : 132))],
                  alignment: .leading, spacing: 10) {
          ForEach(loaded.items.filter(\.manual)) { item in
            Button { editing = item } label: {
              Text("\(item.name)  \(item.strength)").font(.subheadline.bold())
                .foregroundStyle(Theme.tagForeground(scheme))
                .padding(.horizontal, 12).padding(.vertical, 9)
                .background(Theme.tagBackground(scheme), in: Capsule())
            }
            .accessibilityIdentifier(item.id)
          }
          Button { editing = Interest() } label: {
            Label("添加", systemImage: "plus").font(.subheadline.bold())
              .padding(.horizontal, 14).padding(.vertical, 9)
              .background(Theme.cardSurface, in: Capsule())
          }.accessibilityIdentifier("add-interest")
        }.buttonStyle(.plain)
        .sheet(item: $editing) { item in
          InterestEditor(item: item) { value, remove in
            dashboard = try await reader.load("/v1/interests/profile", method: remove ? "DELETE" : "PUT",
                                              body: JSONEncoder().encode(FollowRequest(value)))
            store.notifyEventsChanged()
            editing = nil
          }
        }
      } else { ProgressView() }
    } header: { Text("主动关注").font(.headline).foregroundStyle(.primary) }
    .listRowBackground(Color.clear)
    .listRowInsets(EdgeInsets())
    .listRowSeparator(.hidden)
    .task { await load() }
    if let dashboard {
      if !dashboard.items.isEmpty {
        ranking(dashboard.items.filter { !$0.manual && (filter == nil || $0.dimension == filter) })
      }
      LearningControls(reader: reader, mode: dashboard.mode) { response in
        self.dashboard = response
        Task { await refreshChoice() }
        store.notifyEventsChanged()
      }
    }
  }

  @ViewBuilder private func ranking(_ inferred: [Interest]) -> some View {
      Section {
        if inferred.isEmpty {
          Text("有效阅读、喜欢或收藏后，这里会显示推断兴趣。")
            .font(.subheadline).foregroundStyle(.secondary)
        }
        ForEach(inferred) { item in
          Button { editing = item } label: {
            VStack(alignment: .leading, spacing: 9) {
              HStack {
                Text(item.name).font(.body.weight(.medium))
                Text(item.dimension.title).font(.caption).foregroundStyle(.secondary)
                Spacer()
                Text("\(item.strength)").bold().monospacedDigit()
              }
              ProgressView(value: Double(item.strength), total: 100).tint(Theme.brandYellow)
            }.padding(.vertical, 4).contentShape(Rectangle())
          }.buttonStyle(.plain).accessibilityIdentifier("inferred-" + item.id)
        }
      } header: {
        HStack {
          Text("长期兴趣").font(.headline).foregroundStyle(.primary)
          Spacer()
          Menu {
            Button("全部") { filter = nil }
            ForEach(Dimension.allCases, id: \.self) { dim in
              Button(dim.title) { filter = dim }
            }
          } label: { Label(filter?.title ?? "全部", systemImage: "line.3.horizontal.decrease") }
        }
      }
      let rising = inferred.filter { $0.change > 0 }.sorted { $0.change > $1.change }
      Section {
        if rising.isEmpty { Text("暂无上升趋势").foregroundStyle(.secondary) }
        ForEach(rising.prefix(5)) { item in
          Button { editing = item } label: {
            VStack(alignment: .leading, spacing: 4) {
              HStack {
                Text(item.name).bold()
                Spacer()
                Text("↑ \(item.change.formatted(.number.precision(.fractionLength(0...1)))) 分")
                  .foregroundStyle(Theme.statusHealthy)
              }
              Text("\(item.dimension.title) · 较前 14 天").font(.caption).foregroundStyle(.secondary)
            }
          }.buttonStyle(.plain)
        }
      } header: { Text("近期上升 · 14 天").font(.headline).foregroundStyle(.primary) }
  }

  private func load() async {
    do {
      dashboard = try await reader.load("/v1/interests/profile")
      failed = false
    } catch { failed = true }
  }
}

private let signalNames = ["read": "有效打开", "liked": "喜欢", "saved": "收藏", "shared": "分享",
                           "reread": "回读", "duration": "超过 30 秒", "progress": "超过 80%"]

private struct InterestEditor: View {
  @State var item: Interest
  let save: (Interest, Bool) async throws -> Void
  @State private var busy = false
  @State private var failed = false
  @Environment(\.dismiss) private var dismiss
  @State private var removing = false
  private let isNew: Bool

  init(item: Interest, save: @escaping (Interest, Bool) async throws -> Void) {
    _item = State(initialValue: item)
    isNew = item.name.isEmpty
    self.save = save
  }

  var body: some View {
    NavigationStack {
      Form {
        Section {
          Picker("类型", selection: $item.dimension) {
            ForEach(Dimension.allCases, id: \.self) { Text($0.title).tag($0) }
          }
          TextField("输入名称", text: $item.name)
            .autocorrectionDisabled().textInputAutocapitalization(.never)
            .accessibilityIdentifier("interest-name")
        }.disabled(!isNew)
        Section("兴趣强度") {
          HStack {
            Button { item.strength = max(1, item.strength - 5) } label: {
              Image(systemName: "minus.circle").frame(width: 44, height: 44)
            }.accessibilityLabel("降低强度")
            Spacer()
            Text("\(item.strength)").font(.title2.bold()).monospacedDigit()
            Spacer()
            Button { item.strength = min(100, item.strength + 5) } label: {
              Image(systemName: "plus.circle").frame(width: 44, height: 44)
            }.accessibilityLabel("提高强度").accessibilityIdentifier("increase-strength")
          }.buttonStyle(.plain)
        }
        if !item.basis.isEmpty {
          Section(item.manual ? "关注依据" : "系统推断依据") {
            ForEach(item.basis.keys.sorted(), id: \.self) { key in
              Text("\(signalNames[key] ?? key) \(item.basis[key] ?? 0) 次")
            }
            LabeledContent("长期 · 180 天", value: item.long.formatted(.number.precision(.fractionLength(2))))
            LabeledContent("近期 · 14 天", value: item.recent.formatted(.number.precision(.fractionLength(2))))
            LabeledContent("临时 · 24 小时", value: item.day.formatted(.number.precision(.fractionLength(2))))
          }
        }
        if failed { Text("保存失败，请重试").foregroundStyle(.red) }
        Button {
          busy = true
          Task {
            defer { busy = false }
            do { try await save(item, false) } catch { failed = true }
          }
        } label: {
          Text("保存关注").bold().foregroundStyle(.black).frame(maxWidth: .infinity)
            .padding(.vertical, 14).background(Theme.brandYellow, in: Capsule())
        }
        .disabled(item.name.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty || item.name.count > 64)
        .listRowInsets(EdgeInsets()).listRowBackground(Color.clear)
        .accessibilityIdentifier("save-interest")
        if !isNew {
          Button("删除兴趣", role: .destructive) { removing = true }
            .alert("删除这个兴趣？", isPresented: $removing) {
              Button("取消", role: .cancel) {}
              Button("确认删除", role: .destructive) {
                busy = true
                Task {
                  defer { busy = false }
                  do { try await save(item, true) } catch { failed = true }
                }
              }
            } message: { Text("保留历史、喜欢和收藏。只有新的行为才能重新学到这项兴趣。") }
        }
      }
      .disabled(busy)
      .navigationTitle(isNew ? "新关注" : "调整兴趣").navigationBarTitleDisplayMode(.inline)
      .toolbar { ToolbarItem(placement: .cancellationAction) { Button("取消") { dismiss() } } }
    }
  }
}

private struct LearningControls: View {
  let reader: Reader
  let mode: LearningMode
  let changed: (Dashboard) -> Void
  @State private var busy = false
  @State private var message = ""
  @State private var confirm = false
  @State private var clear = false

  var body: some View {
    Section {
      if mode == .disabled {
        Button("启用个性化") { update(.resume) }
      } else {
        Button(mode == .paused ? "恢复学习" : "暂停学习") {
          update(mode == .paused ? .resume : .pause)
        }
        Button("关闭个性化") { update(.disable) }
      }
    } header: {
      Text(mode == .disabled ? "使用通用推荐" : mode == .paused ? "学习已暂停" : "学习中")
    } footer: {
      Text("暂停保留现有兴趣，恢复后不补记。关闭个性化还会停止个人加权。")
    }
    .disabled(busy)

    Section("个人数据") {
      NavigationLink("导出兴趣数据") { InterestExport(reader: reader) }
      Button("重置画像", role: .destructive) { clear = false; confirm = true }
      Button("清除学习明细", role: .destructive) { clear = true; confirm = true }
      if !message.isEmpty { Text(message).font(.subheadline) }
    }
    .disabled(busy)
    .alert(clear ? "清除学习明细？" : "重置画像？", isPresented: $confirm) {
      Button("取消", role: .cancel) {}
      Button(clear ? "确认清除" : "确认重置", role: .destructive) {
        update(clear ? .clear : .reset)
      }
    } message: {
      Text((clear ? "删除推断兴趣和阅读统计明细。" : "清空推断兴趣，保留阅读统计。")
           + "保留关注、屏蔽、历史、喜欢和收藏，旧记录不会重新导入。")
    }
  }

  private func update(_ action: LearningAction) {
    guard !busy else { return }
    busy = true
    message = ""
    Task {
      defer { busy = false }
      do {
        let response: Dashboard = try await reader.load("/v1/interests/control", method: "PUT",
          body: JSONEncoder().encode(["action": action.rawValue]))
        changed(response)
        message = ["reset": "已重置画像", "clear": "已清除学习明细"][action.rawValue] ?? ""
      } catch { message = "无法确认操作结果，请重新打开查看。" }
    }
  }
}

private struct InterestExport: View {
  let reader: Reader
  @State private var text = ""
  @State private var failed = false

  var body: some View {
    List {
      if !text.isEmpty {
        Section {
          ShareLink(item: text) { Label("分享或保存文本", systemImage: "square.and.arrow.up") }
          Text(text).textSelection(.enabled)
        } footer: { Text("包含个人兴趣及行为依据，请仅分享给可信接收方。") }
      } else if failed {
        Button("导出失败，重新读取") { Task { await load() } }
      } else { ProgressView() }
    }
    .navigationTitle("导出兴趣数据")
    .task { await load() }
  }

  private func load() async {
    do { text = String(decoding: try await reader.data("/v1/interests/export"), as: UTF8.self) }
    catch { failed = true }
  }
}
