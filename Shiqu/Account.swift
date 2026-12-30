import SwiftUI

struct Login: View {
  @ObservedObject var session: Session
  @State private var name = ""
  @State private var password = ""
  @State private var busy = false

  var body: some View {
    ScrollView {
      VStack(alignment: .leading, spacing: 18) {
        BrandMark(size: 68)
        Text("登录拾趣").font(.largeTitle.bold())
        Text("连接你的阅读服务").foregroundStyle(.secondary)
        VStack(spacing: 0) {
          TextField("NAS 地址", text: $session.address).keyboardType(.URL).padding()
          Divider().padding(.leading)
          TextField("账号", text: $name).textContentType(.username).padding()
          Divider().padding(.leading)
          SecureField("密码", text: $password).textContentType(.password).padding()
        }
        .background(Color(uiColor: .secondarySystemGroupedBackground), in: RoundedRectangle(cornerRadius: 18))
        Button {
          busy = true
          Task {
            await session.login(name: name, password: password)
            password = ""
            busy = false
          }
        } label: {
          Text(busy ? "正在登录…" : "登录").bold().foregroundStyle(.black).frame(maxWidth: .infinity)
            .padding()
            .background(Theme.brandYellow, in: RoundedRectangle(cornerRadius: 16))
            .opacity(password.isEmpty || name.isEmpty || busy ? 0.4 : 1.0)
        }.disabled(password.isEmpty || name.isEmpty || busy)
        if !session.message.isEmpty { Text(session.message).foregroundStyle(.red) }
      }.textFieldStyle(.plain).autocorrectionDisabled().textInputAutocapitalization(.never)
        .disabled(busy).padding(28)
    }.scrollDismissesKeyboard(.interactively)
      .background(Color(uiColor: .systemGroupedBackground))
  }
}

struct Account: View {
  private enum StatDestination: Hashable { case history, likes }

  struct Device: Decodable, Identifiable {
    let id, created: Int
    let current: Bool
    let device: String
  }

  @ObservedObject var session: Session
  let reader: Reader
  @ObservedObject var store: LibraryStore
  @Binding var selectedTab: Int
  var scrollToTopToken: Int = 0
  @State private var devices: [Device] = []
  @State private var status: ServiceStatus?
  @State private var aiEnabled: Bool?
  @State private var failed = false
  @State private var statDestination: StatDestination?
  @Environment(\.colorScheme) private var scheme

  private var versionText: String {
    let ver = Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "1.3.0"
    let build = Bundle.main.object(forInfoDictionaryKey: "CFBundleVersion") as? String ?? "37"
    return "拾趣 \(ver) (\(build))"
  }

  func reload(_ remove: Int? = nil) async {
    do {
      if let remove { _ = try await reader.data("/v1/sessions/\(remove)", method: "DELETE") }
      devices = try await reader.load("/v1/sessions")
      status = try await reader.load("/v1/status")
      if let ov: AIOverview = try? await reader.load("/v1/ai/overview") {
        aiEnabled = ov.settings.enabled
      } else {
        aiEnabled = nil
      }
      await store.loadStats()
      await store.loadChannels()
      failed = false
    } catch { status = nil; failed = true }
  }

  var body: some View {
    ScrollViewReader { proxy in
    List {
      Text("我的").font(.largeTitle.bold()).listRowBackground(Color.clear)
        .id("account-top")
      Section {
        VStack(alignment: .leading, spacing: 14) {
          VStack(alignment: .leading, spacing: 6) {
            Label(failed ? "阅读服务暂不可达" : (status == nil ? "正在检查连接" : "阅读服务已连接"), systemImage: failed ? "wifi.slash" : "externaldrive.connected.to.line.below")
              .font(.headline)
            Text(reader.base.absoluteString).font(.caption).foregroundStyle(.secondary)
            if let last = status?.last_success {
              Text("上次成功更新 · \(Date(timeIntervalSince1970: Double(last)).formatted(.dateTime.month().day().hour().minute()))")
                .font(.caption2).foregroundStyle(.secondary)
            }
          }
          HStack(spacing: 0) {
            Button {
              statDestination = .history
            } label: {
              statCell(value: store.stats.read, label: "最近读过")
            }
            .buttonStyle(.borderless)
            .accessibilityIdentifier("stat-read")

            Divider().frame(height: 30)

            Button {
              selectedTab = 2
            } label: {
              statCell(value: store.stats.saved, label: "我的收藏")
            }
            .buttonStyle(.borderless)
            .accessibilityIdentifier("stat-saved")

            Divider().frame(height: 30)

            Button {
              statDestination = .likes
            } label: {
              statCell(value: store.stats.liked, label: "喜欢")
            }
            .buttonStyle(.borderless)
            .accessibilityIdentifier("stat-liked")
          }
        }
        .padding(.vertical, 6)
        .listRowBackground(Theme.accountCardBackground(scheme))
      }
      Section("阅读与个性化") {
        WatchLink(reader: reader, store: store)
        StartupPicker()
        NavigationLink {
          InterestSetup(reader: reader, store: store)
        } label: {
          Label("兴趣画像", systemImage: "chart.bar.xaxis")
        }
        .accessibilityIdentifier("interest-profile")
        NavigationLink {
          ReadingStats(reader: reader)
        } label: {
          Label("阅读统计", systemImage: "chart.xyaxis.line")
        }.accessibilityIdentifier("reading-stats")
        NavigationLink {
          PostCollectionView(
            reader: reader,
            store: store,
            title: "阅读历史",
            path: "/v1/history",
            emptyText: "还没有阅读记录"
          )
        } label: {
          Label("阅读历史", systemImage: "clock")
        }
        .accessibilityIdentifier("menu-history")

        NavigationLink {
          PostCollectionView(
            reader: reader,
            store: store,
            title: "我的喜欢",
            path: "/v1/likes",
            emptyText: "还没有喜欢的文章"
          )
        } label: {
          Label("我的喜欢", systemImage: "heart")
        }
        .accessibilityIdentifier("menu-likes")

        NavigationLink {
          HiddenTopicsView(store: store)
        } label: {
          HStack {
            Label("兴趣与屏蔽", systemImage: "slider.horizontal.3")
            Spacer()
            if !store.hiddenTopics.isEmpty {
              Text("已隐藏 \(store.hiddenTopics.count)").font(.caption).foregroundStyle(.secondary)
            }
          }
        }
        .accessibilityIdentifier("manage-hidden-topics")
      }
      Section("内容与数据") {
        NavigationLink {
          SourcesView(reader: reader)
        } label: {
          HStack {
            Label("信息源", systemImage: "dot.radiowaves.left.and.right")
            Spacer()
            if let s = status {
              Text(s.usable.map { "可用 \($0) / \(s.total)" } ?? (s.failing > 0 ? "\(s.total) 个 · \(s.failing) 异常" : "\(s.total) 个"))
                .font(.caption)
                .foregroundStyle(s.failing > 0 ? Color.red : Color.secondary)
            }
          }
        }
        .accessibilityIdentifier("manage-sources")

        NavigationLink {
          AIManagementView(reader: reader)
        } label: {
          HStack {
            Label("AI 管理", systemImage: "sparkles")
            Spacer()
            if aiEnabled == true {
              HStack(spacing: 5) {
                StatusDot(color: Theme.statusHealthy, size: 7)
                Text("已开启")
                  .font(.caption)
                  .foregroundStyle(Theme.statusHealthy)
              }
            } else {
              Text("模型与费用")
                .font(.caption)
                .foregroundStyle(.secondary)
            }
          }
        }
        .accessibilityIdentifier("manage-ai")
        NavigationLink {
          StorageView(reader: reader)
        } label: {
          Label("存储管理", systemImage: "internaldrive")
        }
        .accessibilityIdentifier("manage-storage")
        NavigationLink { BackupView(reader: reader) } label: {
          Label("备份与恢复", systemImage: "externaldrive.badge.timemachine")
        }.accessibilityIdentifier("manage-backups")
      }
      Section("通用设置") {
        AppIconMenu()
        Text("登录设备").font(.headline)
        ForEach(devices) { device in
          HStack {
            VStack(alignment: .leading) {
              Text("\(device.device) · #\(device.id)")
              Text(
                Date(timeIntervalSince1970: Double(device.created)),
                format: .dateTime.month().day().hour().minute().second()
              )
              .font(.caption).foregroundStyle(.secondary)
            }
            Spacer()
            if device.current {
              Text("本机").foregroundStyle(.secondary)
            } else {
              Button("撤销") { Task { await reload(device.id) } }.foregroundStyle(.red)
            }
          }
        }
        if failed { Text("设备操作失败，请重试") }
        Button("刷新设备") { Task { await reload() } }
      }
      Section {
        Button("退出登录", role: .destructive) { Task { await session.logout() } }
          .accessibilityIdentifier("logout-button")
      } footer: {
        Text(versionText)
          .font(.caption)
          .foregroundStyle(.secondary)
          .frame(maxWidth: .infinity, alignment: .center)
          .padding(.top, 8)
          .accessibilityIdentifier("app-version")
      }
    }
    .onChange(of: scrollToTopToken) { _, _ in
      withAnimation(.easeOut(duration: 0.25)) {
        proxy.scrollTo("account-top", anchor: .top)
      }
    }
    .navigationDestination(item: $statDestination) { dest in
      switch dest {
      case .history:
        PostCollectionView(
          reader: reader,
          store: store,
          title: "阅读历史",
          path: "/v1/history",
          emptyText: "还没有阅读记录"
        )
      case .likes:
        PostCollectionView(
          reader: reader,
          store: store,
          title: "我的喜欢",
          path: "/v1/likes",
          emptyText: "还没有喜欢的文章"
        )
      }
    }
    .task { await reload() }
    }
  }

  private func statCell(value: Int, label: String) -> some View {
    VStack(spacing: 3) {
      Text("\(value)").font(.title3.bold()).foregroundStyle(.primary)
      Text(label).font(.caption).foregroundStyle(.secondary)
    }
    .frame(maxWidth: .infinity)
  }
}

private struct StorageView: View {
  struct Usage: Decodable {
    let count: Int
    let bytes: Int64
  }
  struct Report: Decodable {
    let posts, jobs, results, comments, ledger, feedback, editions, media: Usage
    let media_limit: Int64
  }
  let reader: Reader
  @State private var report: Report?
  @State private var busy = false
  @State private var message = ""
  @State private var action = ""
  @State private var confirming = false

  private func row(_ name: String, _ value: Usage) -> some View {
    LabeledContent("\(name) · \(value.count)", value: ByteCountFormatter.string(
      fromByteCount: value.bytes, countStyle: .file))
  }

  private func refresh(_ operation: String = "") async {
    guard !busy else { return }
    busy = true
    defer { busy = false }
    message = ""
    do {
      if !operation.isEmpty {
        _ = try await reader.data("/v1/storage/" + operation, method: "DELETE")
      }
      report = try await reader.load("/v1/storage")
      if !operation.isEmpty { message = "清理完成" }
    } catch {
      message = "无法确认存储状态，请下拉刷新。"
    }
  }

  var body: some View {
    List {
      if let r = report {
        Section {
          row("文章", r.posts)
          row("译文、摘要与评分", r.results)
          row("评论", r.comments)
          row("任务", r.jobs)
          row("调用明细", r.ledger)
          row("精选刊物", r.editions)
          row("反馈", r.feedback)
          row("图片", r.media)
        } header: {
          Text("NAS 分类占用")
        } footer: {
          Text("按数据内容估算，清理后数据库空间可复用。图片上限 " +
            ByteCountFormatter.string(fromByteCount: r.media_limit, countStyle: .binary) + "。")
        }
        Section {
          Button("清理 AI 缓存") { action = "cache"; confirming = true }
          Button("清理过期数据") { action = "expired"; confirming = true }
        } footer: {
          Text("保留收藏及获准结果、未结账记录和月汇总。反馈可在 AI 管理中单独删除。")
        }
        .disabled(busy)
      }
      if busy { ProgressView() }
      if !message.isEmpty { Text(message) }
    }
    .navigationTitle("存储管理")
    .task { await refresh() }
    .refreshable { await refresh() }
    .confirmationDialog(action == "cache" ? "清除未收藏文章的译文、摘要、评分和评论？重新生成可能产生费用。" :
      "清理过期文章、刊物、任务及调用明细？", isPresented: $confirming, titleVisibility: .visible) {
      Button("确认清理", role: .destructive) { Task { await refresh(action) } }
      Button("取消", role: .cancel) {}
    }
  }
}

private struct AppIconMenu: View {
  @ObservedObject private var icon = AppIconSelection.shared
  @State private var changing = false
  @State private var failed = false

  var body: some View {
    if UIApplication.shared.supportsAlternateIcons {
      Picker(selection: Binding(get: { icon.current }, set: changeIcon)) {
        Text("好奇眼").tag("CuriousEyes" as String?)
        Text("元气星（默认）").tag(nil as String?)
        Text("拾星猫").tag("StarCat" as String?)
      } label: {
        Label("应用图标", systemImage: "app.dashed")
      }
      .pickerStyle(.menu)
      .disabled(changing)
      .alert("图标更换失败，请稍后重试", isPresented: $failed) {
        Button("好", role: .cancel) {}
      }
    }
  }

  private func changeIcon(_ name: String?) {
    guard !changing, name != icon.current else { return }
    changing = true
    Task { @MainActor in
      do {
        try await UIApplication.shared.setAlternateIconName(name)
      } catch {
        failed = true
      }
      icon.refresh()
      changing = false
    }
  }
}

private struct InterestSetup: View {
  enum Choice: String, Codable { case fresh, `import` }

  struct Profile: Decodable {
    struct Counts: Decodable { let read, liked, saved: Int }
    let choice: Choice?
    let imported: Counts
  }

  let reader: Reader
  let store: LibraryStore
  @State private var profile: Profile?
  @State private var selection: Choice?
  @State private var busy = false
  @State private var failure: String?

  var body: some View {
    List {
      if let failure {
        Section {
          Text(failure)
          Button("重新查看") { Task { await request() } }
        }
      } else if let profile {
        if let choice = profile.choice {
          Section("学习范围") {
            if choice == .import {
              Text("已导入收藏 \(profile.imported.saved) 篇")
              Text("已导入喜欢 \(profile.imported.liked) 篇")
              Text("已导入近 30 天阅读 \(profile.imported.read) 篇")
            } else {
              Text("已从零开始，未导入旧记录")
            }
          }
          InterestPanel(reader: reader, store: store) { await request() }
        } else {
          Section {
            option(.import, "导入已有记录（推荐）", "使用已有喜欢、收藏和近 30 天的阅读记录。")
            option(.fresh, "从零开始", "保留历史、喜欢和收藏，不用旧记录学习。")
          } header: {
            Text("选择学习范围").font(.headline).foregroundStyle(.primary)
          } footer: {
            Text("兴趣学习只在你的 NAS 上进行。确认前不会导入，稍后也可以回来选择。")
          }
          Button {
            if let selection { Task { await request(selection) } }
          } label: {
            Text(busy ? "正在确认…" : "确认选择").bold().foregroundStyle(.black)
              .frame(maxWidth: .infinity).padding(.vertical, 14)
              .background(Theme.brandYellow, in: Capsule())
              .opacity(selection == nil || busy ? 0.45 : 1)
          }
          .listRowInsets(EdgeInsets()).listRowBackground(Color.clear)
          .disabled(selection == nil || busy)
          .accessibilityIdentifier("confirm-learning")
        }
      } else {
        ProgressView("正在读取学习范围…")
      }
    }
    .disabled(busy)
    .navigationTitle("兴趣画像").navigationBarTitleDisplayMode(.inline)
    .task { await request() }
  }

  private func option(_ choice: Choice, _ title: String, _ detail: String) -> some View {
    Button {
      selection = choice
    } label: {
      HStack(spacing: 12) {
        Image(systemName: selection == choice ? "checkmark.circle.fill" : "circle")
          .foregroundStyle(selection == choice ? Theme.brandYellow : Color.secondary)
          .accessibilityHidden(true)
        VStack(alignment: .leading, spacing: 5) {
          Text(title).font(.headline)
          Text(detail).font(.subheadline).foregroundStyle(.secondary)
        }
      }.padding(.vertical, 6)
    }
    .foregroundStyle(.primary)
    .accessibilityAddTraits(selection == choice ? .isSelected : [])
    .accessibilityIdentifier("learn-\(choice.rawValue)")
  }

  private func request(_ choice: Choice? = nil) async {
    guard !busy else { return }
    busy = true
    defer { busy = false }
    do {
      let body = try choice.map { try JSONEncoder().encode(["choice": $0]) }
      profile = try await reader.load("/v1/interests", method: choice == nil ? "GET" : "PUT", body: body)
      failure = nil
    } catch {
      failure = (error as? ServiceFailure)?.detail ?? "暂时无法确认学习范围，请检查 NAS 连接后重新查看。"
    }
  }
}
