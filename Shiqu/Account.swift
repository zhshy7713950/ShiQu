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
    let ver = Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "1.0.1"
    let build = Bundle.main.object(forInfoDictionaryKey: "CFBundleVersion") as? String ?? "16"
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
      Section("阅读与偏好") {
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
      Section("订阅与采集") {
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
      }
      Section("登录设备") {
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
