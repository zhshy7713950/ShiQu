import SwiftUI

struct DailyEditionSummary: Codable, Identifiable, Equatable {
  let edition_id: Int?
  let date_key: String
  let date_label: String
  let weekday_label: String
  let status: String
  let generation_mode: String
  let fallback_note: String?
  let empty_reason: String?
  let window_hours: Int?
  let backfilled: Bool?
  let item_count: Int
  let read_count: Int
  let total_minutes: Int
  let lead_title: String?
  let published_at: Int?

  var id: String { date_key }

  enum CodingKeys: String, CodingKey {
    case edition_id = "id"
    case date_key, date_label, weekday_label, status, generation_mode
    case fallback_note, empty_reason, window_hours, backfilled
    case item_count, read_count, total_minutes, lead_title, published_at
  }
}

struct DailyEditionItem: Codable, Identifiable, Equatable {
  let section: String?
  let position: Int
  let post_id: Int?
  let original_post_id: Int
  let article_available: Bool
  let archived_notice: String?
  let title: String
  let translated_title: String?
  let is_translated: Bool
  let source: String
  let topic: String
  let link: String?
  let discussion_url: String?
  let image: String?
  let published: Int?
  let estimated_minutes: Int
  let reason: String
  let reason_source: String?
  let score_snapshot: Int?
  let tier_snapshot: String?
  let read_at: Int?
  let saved_version: Int?
  let liked_version: Int?
  let saved: Bool
  let liked: Bool
  let event_cluster: EventClusterInfo?

  var id: String { "\(position)-\(original_post_id)" }
}

struct DailyEditionDetail: Codable, Equatable {
  let edition_id: Int?
  let date_key: String
  let date_label: String
  let weekday_label: String
  let status: String
  let generation_mode: String
  let fallback_note: String?
  let empty_reason: String?
  let window_hours: Int?
  let backfilled: Bool?
  let item_count: Int
  let read_count: Int
  let total_minutes: Int
  let lead_title: String?
  let published_at: Int?
  let rule_version: String?
  let provider_name: String?
  let model_id: String?
  let intro: String?
  let items: [DailyEditionItem]

  enum CodingKeys: String, CodingKey {
    case edition_id = "id"
    case date_key, date_label, weekday_label, status, generation_mode
    case fallback_note, empty_reason, window_hours, backfilled
    case item_count, read_count, total_minutes, lead_title, published_at
    case rule_version, provider_name, model_id, items, intro
  }
}

struct TodayEditionResponse: Codable {
  let date_key: String
  let beijing_time: String?
  let settings: BriefSettings?
  let today_published: Bool
  let pending_status: String?
  let pending_message: String?
  let next_publish_time: String?
  let edition: DailyEditionDetail?
  let latest_published: DailyEditionSummary?
  let archive_count: Int
}

struct EditionArchiveResponse: Codable {
  let days: Int
  let today_date_key: String?
  let editions: [DailyEditionSummary]
}

private struct BookmarkRibbonShape: Shape {
  func path(in rect: CGRect) -> Path {
    var path = Path()
    path.move(to: CGPoint(x: rect.minX, y: rect.minY))
    path.addLine(to: CGPoint(x: rect.maxX, y: rect.minY))
    path.addLine(to: CGPoint(x: rect.maxX, y: rect.maxY))
    path.addLine(to: CGPoint(x: rect.midX, y: rect.height * 0.80))
    path.addLine(to: CGPoint(x: rect.minX, y: rect.maxY))
    path.closeSubpath()
    return path
  }
}

struct BriefSettings: Codable {
  var enabled: Bool
  var hour, minute, count: Int
  var sections: [String]

  var time: String { String(format: "%02d:%02d", hour, minute) }
}

private struct BriefOptions: View {
  let reader: Reader
  @State var draft: BriefSettings
  let saved: () -> Void
  @AppStorage("brief.default") private var entry = "last"
  @Environment(\.dismiss) private var dismiss
  @State private var saving = false
  @State private var failure: String?

  var body: some View {
    NavigationStack {
      Form {
        Picker("默认入口", selection: $entry) {
          Text("上次选择").tag("last")
          Text("每日精选").tag("daily")
          Text("我的简报").tag("brief")
        }
        Section {
          Toggle("生成私人简报", isOn: $draft.enabled)
          DatePicker("北京时间", selection: Binding(
            get: { Calendar.current.date(from: DateComponents(hour: draft.hour, minute: draft.minute)) ?? Date() },
            set: {
              draft.hour = Calendar.current.component(.hour, from: $0)
              draft.minute = Calendar.current.component(.minute, from: $0)
            }), displayedComponents: .hourAndMinute)
          Stepper("每期最多 \(draft.count) 篇", value: $draft.count, in: 3...15)
        } footer: {
          Text("已发布的刊期保持原顺序。关闭生成后仍可回看往期。")
        }
        Section("栏目") {
          ForEach(["今日重点", "关注动态", "社区热议", "深度阅读", "意外发现"], id: \.self) { name in
            Toggle(name, isOn: Binding(
              get: { draft.sections.contains(name) },
              set: { on in
                draft.sections.removeAll { $0 == name }
                if on { draft.sections.append(name) }
              }))
          }
        }
        if let failure { Text(failure).foregroundStyle(.red) }
      }
      .navigationTitle("栏目设置")
      .navigationBarTitleDisplayMode(.inline)
      .toolbar {
        Button("完成") {
          saving = true
          Task {
            do {
              let _: BriefSettings = try await reader.load(
                "/v1/briefs/settings", method: "PUT", body: JSONEncoder().encode(draft))
              saved()
              dismiss()
            } catch {
              failure = Session.describeNetworkError(error)
              saving = false
            }
          }
        }.disabled(saving)
      }
    }
  }
}

struct DailyEditionView: View {
  let reader: Reader
  @ObservedObject var store: LibraryStore
  var scrollToTopToken: Int
  var refreshToken: Int
  var onSwitchMode: (String) -> Void

  @AppStorage("brief.last") private var last = false
  @AppStorage("brief.default") private var entry = "last"
  @State private var selection: Bool?

  var body: some View {
    let personal = selection ?? (entry == "last" ? last : entry == "brief")
    Magazine(reader: reader, store: store, publication: personal ? .brief : .daily, switchIssue: {
      last = !personal
      selection = !personal
    }, scrollToTopToken: scrollToTopToken, refreshToken: refreshToken, onSwitchMode: onSwitchMode)
    .id(personal)
    .onAppear { selection = personal }
  }
}

private enum Publication {
  case daily, brief

  var root: String { self == .brief ? "/v1/briefs" : "/v1/editions" }
  var today: String { root + (self == .brief ? "/today" : "/today?auto_tick=true") }
  var archive: String { self == .brief ? root : root + "?days=30" }
  var allowsCache: Bool { self == .daily }
}

private struct Magazine: View {
  let reader: Reader
  @ObservedObject var store: LibraryStore
  let publication: Publication
  private var personal: Bool { publication == .brief }
  let switchIssue: () -> Void
  @Environment(\.scenePhase) private var scenePhase
  @State private var showSettings = false
  var scrollToTopToken: Int = 0
  var refreshToken: Int = 0
  var onSwitchMode: (String) -> Void = { _ in }

  @State private var selectedDateKey: String? = nil
  @State private var selectedSummary: DailyEditionSummary? = nil
  @State private var requestSeq = 0
  @State private var todayPayload: TodayEditionResponse? = nil
  @State private var activeEdition: DailyEditionDetail? = nil
  @State private var loading = false
  @State private var errorMessage: String? = nil
  @State private var showingCache = false
  @State private var showingArchive = false
  @State private var failedImages: Set<String> = []
  @State private var openedURL: PresentedURL? = nil
  @State private var hasLoadedInitial = false

  @Environment(\.colorScheme) private var scheme

  private var isViewingToday: Bool {
    selectedDateKey == nil
  }

  private func isHTTP(_ raw: String?) -> URL? {
    guard let raw, let url = URL(string: raw),
      let s = url.scheme?.lowercased(), s == "http" || s == "https"
    else { return nil }
    return url
  }

  private func validImagePath(_ path: String?) -> String? {
    guard let path, path.hasPrefix("/v1/"), !failedImages.contains(path) else {
      return nil
    }
    return path
  }

  private func coverPost(for item: DailyEditionItem, imagePath: String) -> Post {
    Post(
      id: item.post_id ?? item.original_post_id,
      title: item.title,
      body: "",
      author: "",
      source: item.source,
      topic: item.topic,
      published: item.published,
      collected: item.published,
      image: imagePath,
      link: item.link,
      source_icon: nil,
      excerpt: nil,
      content_kind: nil,
      content_note: nil,
      blocks: nil,
      discussions: nil,
      read_at: item.read_at,
      liked: item.liked,
      saved: item.saved,
      saved_at: nil,
      folder_id: nil,
      post_kind: nil,
      discussion_url: item.discussion_url,
      reply_count: nil,
      score: item.score_snapshot,
      ai_title: nil,
      ai_summary: nil,
      ai_full_translation: nil,
      ai_score: nil,
      event_cluster: item.event_cluster
    )
  }

  private func displayTitle(for item: DailyEditionItem) -> String {
    if item.article_available,
       let postID = item.post_id,
       let known = store.knownAITitles[postID]?.translated_title,
       !known.isEmpty
    {
      return known
    }
    if item.is_translated, let tr = item.translated_title, !tr.isEmpty {
      return tr
    }
    return item.title
  }

  private func isTranslated(_ item: DailyEditionItem) -> Bool {
    if item.is_translated, let tr = item.translated_title, !tr.isEmpty {
      return true
    }
    if item.article_available,
       let postID = item.post_id,
       let known = store.knownAITitles[postID]?.translated_title,
       !known.isEmpty
    {
      return true
    }
    return false
  }

  private func isRead(_ item: DailyEditionItem) -> Bool {
    store.isRead(postID: item.post_id, readAt: item.read_at)
  }

  private func isSaved(_ item: DailyEditionItem) -> Bool {
    store.isSaved(postID: item.post_id, fallback: item.saved)
  }

  private func liveReadCount(_ edition: DailyEditionDetail) -> Int {
    edition.items.filter { isRead($0) }.count
  }

  private func metaLine(for item: DailyEditionItem) -> String {
    if personal && !item.article_available { return "往期简报" }
    var parts = [item.section, item.source].compactMap { $0 }
    if isTranslated(item) { parts.append("译") }
    parts.append("\(max(1, item.estimated_minutes)) 分钟")
    if isRead(item) { parts.append("已读") }
    return parts.joined(separator: " · ")
  }

  @MainActor
  private func loadToday(forceNetwork: Bool = false) async {
    requestSeq += 1
    let seq = requestSeq
    if personal {
      activeEdition = nil
      todayPayload = nil
    }
    selectedDateKey = nil
    selectedSummary = nil
    errorMessage = nil
    if publication.allowsCache && !forceNetwork && activeEdition == nil {
      if let cached = FeedCache.loadEdition(
        dateKey: "today", server: reader.base.absoluteString, token: reader.token)
      {
        activeEdition = cached
        showingCache = true
        store.ingestEditionItems(cached.items)
      }
    }
    loading = true
    do {
      let resp: TodayEditionResponse = try await reader.load(publication.today)
      guard requestSeq == seq && selectedDateKey == nil else { return }
      todayPayload = resp
      activeEdition = resp.edition
      showingCache = false
      errorMessage = nil
      loading = false
      failedImages = []
      if let ed = resp.edition {
        store.ingestEditionItems(ed.items)
        guard publication.allowsCache else { return }
        FeedCache.saveEdition(
          ed, dateKey: "today", server: reader.base.absoluteString, token: reader.token)
        FeedCache.saveEdition(
          ed, dateKey: ed.date_key, server: reader.base.absoluteString, token: reader.token)
      }
    } catch {
      guard requestSeq == seq && selectedDateKey == nil else { return }
      loading = false
      errorMessage = Session.describeNetworkError(error)
      if activeEdition != nil {
        showingCache = true
      }
    }
  }

  private func selectArchiveDate(_ dateKey: String, summary: DailyEditionSummary? = nil) {
    requestSeq += 1
    let seq = requestSeq
    selectedDateKey = dateKey
    selectedSummary = summary
    errorMessage = nil
    showingCache = false
    failedImages = []
    // Never retain or fall back to today's edition when switching to an archive date.
    activeEdition = nil
    if publication.allowsCache, let cached = FeedCache.loadEdition(
      dateKey: dateKey, server: reader.base.absoluteString, token: reader.token),
      cached.date_key == dateKey
    {
      activeEdition = cached
      showingCache = true
      store.ingestEditionItems(cached.items)
    }
    Task { await fetchArchiveDate(dateKey, seq: seq) }
  }

  @MainActor
  private func fetchArchiveDate(_ dateKey: String, seq: Int) async {
    loading = true
    do {
      let detail: DailyEditionDetail = try await reader.load(publication.root + "/" + dateKey)
      guard requestSeq == seq && selectedDateKey == dateKey else { return }
      activeEdition = detail
      showingCache = false
      errorMessage = nil
      loading = false
      failedImages = []
      store.ingestEditionItems(detail.items)
      guard publication.allowsCache else { return }
      FeedCache.saveEdition(
        detail, dateKey: dateKey, server: reader.base.absoluteString, token: reader.token)
    } catch {
      guard requestSeq == seq && selectedDateKey == dateKey else { return }
      loading = false
      errorMessage = Session.describeNetworkError(error)
      // Only keep cached content if it genuinely belongs to this exact requested date_key.
      if personal || activeEdition?.date_key != dateKey {
        activeEdition = nil
      } else {
        showingCache = true
      }
    }
  }

  @MainActor
  private func reloadCurrent(forceNetwork: Bool = true) async {
    if let dateKey = selectedDateKey {
      requestSeq += 1
      let seq = requestSeq
      errorMessage = nil
      if personal { activeEdition = nil }
      await fetchArchiveDate(dateKey, seq: seq)
    } else {
      await loadToday(forceNetwork: forceNetwork)
    }
  }

  var body: some View {
    ScrollViewReader { proxy in
      ScrollView {
        VStack(alignment: .leading, spacing: 12) {
          Color.clear.frame(height: 0).id("edition-top")

          editionHeaderView
          if personal, isViewingToday, let settings = todayPayload?.settings {
            HStack {
              Text("北京时间 " + settings.time).font(.caption).foregroundStyle(.secondary)
              Spacer()
              Button("栏目设置", systemImage: "slider.horizontal.3") { showSettings = true }
                .font(.subheadline)
            }
            .padding(.horizontal, 20)
            .sheet(isPresented: $showSettings) {
              BriefOptions(reader: reader, draft: settings) {
                Task { await loadToday(forceNetwork: true) }
              }
            }
          }

          if showingCache, let err = errorMessage, activeEdition != nil {
            cacheNoticeBanner(err)
          }

          if let edition = activeEdition {
            if edition.items.isEmpty {
              emptyEditionCard(edition)
            } else {
              if let intro = edition.intro, !intro.isEmpty {
                Text(intro).font(.subheadline).lineSpacing(4)
                  .padding(.horizontal, 20).accessibilityIdentifier("brief-intro")
              }
              if let lead = edition.items.first {
                leadCard(lead)
              }
              let rest = Array(edition.items.dropFirst())
              if !rest.isEmpty {
                compactListCard(rest)
              }
              if personal {
                let live = edition.items.filter(\.article_available)
                if !live.isEmpty {
                  let missing = live.filter { !isSaved($0) }
                  Button {
                    for item in missing {
                      if let id = item.post_id { store.setSaved(id, value: true) }
                    }
                  } label: {
                    Text(missing.isEmpty ? "本期已收藏" : "收藏本期 \(live.count) 篇")
                      .bold().frame(maxWidth: .infinity, minHeight: 44)
                  }
                  .foregroundStyle(.black)
                  .background(Theme.brandYellow, in: Capsule())
                  .padding(.horizontal, 20)
                  .accessibilityIdentifier("brief-save")
                }
              }
            }
          } else if let dateKey = selectedDateKey {
            if loading {
              ProgressView("正在加载往期…")
                .frame(maxWidth: .infinity)
                .padding(.vertical, 48)
            } else {
              archiveErrorCard(dateKey: dateKey)
            }
          } else if let payload = todayPayload, !payload.today_published {
            pendingEditionCard(payload)
          } else if let err = errorMessage {
            todayErrorCard(err)
          } else {
            ProgressView("正在加载今日刊…")
              .frame(maxWidth: .infinity)
              .padding(.vertical, 48)
          }
        }
        .padding(.bottom, 20)
      }
      .background(Theme.pageBackground)
      .refreshable {
        await reloadCurrent(forceNetwork: true)
      }
      .onChange(of: scrollToTopToken) { _, _ in
        withAnimation(.easeOut(duration: 0.25)) {
          proxy.scrollTo("edition-top", anchor: .top)
        }
      }
    }
    .task {
      guard !hasLoadedInitial else {
        if personal { await reloadCurrent() }
        return
      }
      hasLoadedInitial = true
      await loadToday(forceNetwork: false)
    }
    .onChange(of: scenePhase) { _, phase in
      if personal && phase == .active { Task { await reloadCurrent() } }
    }
    .onChange(of: refreshToken) { _, _ in
      Task { await reloadCurrent(forceNetwork: true) }
    }
    .sheet(isPresented: $showingArchive) {
      NavigationStack {
        EditionArchiveView(
          reader: reader, publication: publication,
          selectedDateKey: selectedDateKey,
          onSelect: { summary in
            showingArchive = false
            if let todayKey = todayPayload?.date_key, summary.date_key == todayKey, todayPayload?.settings?.enabled != false {
              Task { await loadToday(forceNetwork: true) }
            } else {
              selectArchiveDate(summary.date_key, summary: summary)
            }
          }
        )
      }
    }
    .sheet(item: $openedURL) { item in
      SafariSheet(url: item.url)
    }
  }

  // MARK: - Edition Header

  private var editionHeaderView: some View {
    HStack(alignment: .top, spacing: 12) {
      VStack(alignment: .leading, spacing: 5) {
        Text(headerTitle)
          .font(.system(.title2, design: .serif, weight: .bold))
          .foregroundStyle(.primary)
          .accessibilityIdentifier("edition-title")

        if let progressText = headerSubtitle {
          Text(progressText)
            .font(.caption)
            .foregroundStyle(.secondary)
            .accessibilityIdentifier("edition-progress")
        }

        if let edition = activeEdition,
           edition.generation_mode == "local_rule" || edition.backfilled == true
        {
          HStack(spacing: 6) {
            if edition.generation_mode == "local_rule" {
              Text("本地规则生成")
                .font(.caption2.weight(.semibold))
                .foregroundStyle(Theme.tagForeground(scheme))
                .padding(.horizontal, 8)
                .padding(.vertical, 3)
                .background(Theme.tagBackground(scheme), in: Capsule())
                .accessibilityIdentifier("edition-local-rule-badge")
            }
            if edition.backfilled == true {
              Text("今日补刊")
                .font(.caption2.weight(.semibold))
                .foregroundStyle(Theme.eventForeground(scheme))
                .padding(.horizontal, 8)
                .padding(.vertical, 3)
                .background(Theme.eventBackground(scheme), in: Capsule())
                .accessibilityIdentifier("edition-backfilled-badge")
            }
          }
          .padding(.top, 2)
        }
      }

      Spacer(minLength: 8)

      Button(personal ? "每日精选" : "我的简报", action: switchIssue)
        .font(.subheadline.weight(.medium))
        .foregroundStyle(Theme.accentText(scheme))
        .frame(minHeight: 44)
      if isViewingToday {
        Button {
          showingArchive = true
        } label: {
          HStack(spacing: 3) {
            Text("往期")
            Image(systemName: "chevron.right")
              .font(.caption2.weight(.semibold))
          }
          .font(.subheadline)
          .foregroundStyle(Theme.accentText(scheme))
          .frame(minHeight: 44)
        }
        .buttonStyle(.plain)
        .accessibilityIdentifier("edition-archive-button")
      } else {
        Button {
          Task { await loadToday(forceNetwork: true) }
        } label: {
          Text("回到今天")
            .font(.subheadline.weight(.medium))
            .foregroundStyle(Theme.accentText(scheme))
            .frame(minHeight: 44)
        }
        .buttonStyle(.plain)
        .accessibilityIdentifier("edition-back-today")
      }
    }
    .padding(.horizontal, 20)
    .padding(.top, 12)
    .padding(.bottom, 2)
  }

  private var headerTitle: String {
    if personal {
      let name = selectedDateKey.map { _ in (activeEdition?.date_label ?? selectedDateKey ?? "") + "简报" } ?? "我的简报"
      return name + (activeEdition.map { " · \($0.item_count) 篇" } ?? "")
    }
    if let edition = activeEdition {
      if isViewingToday {
        return "今日精选 · \(edition.items.count) 篇"
      }
      return "\(edition.date_label)精选 · \(edition.items.count) 篇"
    }
    if let summary = selectedSummary {
      return "\(summary.date_label)精选 · \(summary.item_count) 篇"
    }
    if let dateKey = selectedDateKey {
      return "\(dateKey) 精选"
    }
    return "今日精选"
  }

  private var headerSubtitle: String? {
    if let edition = activeEdition {
      let readCount = liveReadCount(edition)
      return "\(edition.date_label)　共 \(edition.total_minutes) 分钟　已读 \(readCount)/\(edition.items.count)"
    }
    if let summary = selectedSummary {
      return "\(summary.date_label)　共 \(summary.total_minutes) 分钟　已读 \(summary.read_count)/\(summary.item_count)"
    }
    return nil
  }

  // MARK: - Lead 01 Card

  @ViewBuilder
  private func leadCard(_ item: DailyEditionItem) -> some View {
    if item.article_available, let imagePath = validImagePath(item.image) {
      heroLeadCard(item, imagePath: imagePath)
    } else {
      textLeadCard(item)
    }
  }

  private var ribbon01: some View {
    Text("01")
      .font(.system(size: 20, weight: .bold, design: .serif).italic())
      .foregroundStyle(Theme.ribbonInk)
      .padding(.top, 11)
      .padding(.bottom, 17)
      .padding(.horizontal, 8)
      .background(Theme.brandYellow, in: BookmarkRibbonShape())
      .accessibilityLabel("头条 01")
      .accessibilityIdentifier("edition-ribbon-01")
  }

  private func heroLeadCard(_ item: DailyEditionItem, imagePath: String) -> some View {
    let titleText = displayTitle(for: item)
    let meta = metaLine(for: item)
    let saved = isSaved(item)

    return VStack(alignment: .leading, spacing: 0) {
      ZStack(alignment: .topLeading) {
        if let postID = item.post_id {
          NavigationLink {
            Detail(reader: reader, store: store, id: postID, scene: "edition")
          } label: {
            heroCoverBody(item: item, imagePath: imagePath, meta: meta, titleText: titleText)
          }
          .buttonStyle(.plain)
          .accessibilityIdentifier("edition-item-\(item.position)")
        } else {
          heroCoverBody(item: item, imagePath: imagePath, meta: meta, titleText: titleText)
        }

        ribbon01
          .padding(.leading, 19)
          .allowsHitTesting(false)
      }

      VStack(alignment: .leading, spacing: 10) {
        reasonAndBookmarkRow(item: item, saved: saved)
        if let cluster = item.event_cluster, cluster.member_count >= 2 {
          eventClusterButton(cluster: cluster, position: item.position)
        }
      }
      .padding(.horizontal, 17)
      .padding(.vertical, 14)
    }
    .background(Theme.cardSurface, in: RoundedRectangle(cornerRadius: 18, style: .continuous))
    .clipShape(RoundedRectangle(cornerRadius: 18, style: .continuous))
    .padding(.horizontal, 12)
    .accessibilityElement(children: .contain)
    .accessibilityIdentifier("edition-lead-hero-card")
  }

  private func heroCoverBody(
    item: DailyEditionItem,
    imagePath: String,
    meta: String,
    titleText: String
  ) -> some View {
    ZStack(alignment: .bottomLeading) {
      Cover(
        reader: reader,
        post: coverPost(for: item, imagePath: imagePath),
        height: 248,
        onMissing: {
          failedImages.insert(imagePath)
        }
      )
      .frame(maxWidth: .infinity)
      .frame(height: 248)
      .background(Theme.heroGradientBottom.opacity(0.25))
      .clipped()

      LinearGradient(
        stops: [
          .init(color: .clear, location: 0.24),
          .init(color: Theme.heroGradientBottom.opacity(0.92), location: 0.88),
        ],
        startPoint: .top,
        endPoint: .bottom
      )
      .frame(height: 248)

      VStack(alignment: .leading, spacing: 6) {
        Text(meta)
          .font(.caption.weight(.medium))
          .foregroundStyle(.white.opacity(0.92))
          .shadow(color: .black.opacity(0.55), radius: 2, y: 1)

        Text(titleText)
          .font(.system(.title2, design: .serif, weight: .bold))
          .foregroundStyle(.white)
          .lineSpacing(3)
          .multilineTextAlignment(.leading)
          .shadow(color: .black.opacity(0.6), radius: 3, y: 1)
      }
      .padding(.horizontal, 18)
      .padding(.bottom, 18)
      .padding(.top, 52)
    }
    .frame(maxWidth: .infinity)
    .frame(height: 248)
    .contentShape(Rectangle())
  }

  private func textLeadCard(_ item: DailyEditionItem) -> some View {
    let titleText = displayTitle(for: item)
    let meta = metaLine(for: item)
    let saved = isSaved(item)

    return VStack(alignment: .leading, spacing: 12) {
      HStack(alignment: .top, spacing: 12) {
        ribbon01
        VStack(alignment: .leading, spacing: 6) {
          HStack(spacing: 6) {
            Text(meta)
              .font(.caption)
              .foregroundStyle(.secondary)
            if !item.article_available {
              expiredBadge
            }
          }
          if item.article_available, let postID = item.post_id {
            NavigationLink {
              Detail(reader: reader, store: store, id: postID, scene: "edition")
            } label: {
              Text(titleText)
                .font(.system(.title3, design: .serif, weight: .bold))
                .foregroundStyle(.primary)
                .lineSpacing(3)
                .multilineTextAlignment(.leading)
                .frame(maxWidth: .infinity, alignment: .leading)
            }
            .buttonStyle(.plain)
            .accessibilityIdentifier("edition-item-\(item.position)")
          } else {
            Text(titleText)
              .font(.system(.title3, design: .serif, weight: .bold))
              .foregroundStyle(.primary)
              .lineSpacing(3)
              .multilineTextAlignment(.leading)
              .frame(maxWidth: .infinity, alignment: .leading)
              .accessibilityIdentifier("edition-expired-\(item.position)")
          }
        }
        .padding(.top, 10)
      }

      reasonAndBookmarkRow(item: item, saved: saved)

      if !item.article_available {
        expiredFooter(item)
      }

      if let cluster = item.event_cluster, cluster.member_count >= 2 {
        eventClusterButton(cluster: cluster, position: item.position)
      }
    }
    .padding(.horizontal, 17)
    .padding(.bottom, 16)
    .background(Theme.cardSurface, in: RoundedRectangle(cornerRadius: 18, style: .continuous))
    .padding(.horizontal, 12)
    .accessibilityElement(children: .contain)
    .accessibilityIdentifier("edition-lead-text-card")
  }

  private func reasonAndBookmarkRow(item: DailyEditionItem, saved: Bool) -> some View {
    HStack(alignment: .center, spacing: 12) {
      HStack(alignment: .firstTextBaseline, spacing: 8) {
        Text("入选理由")
          .font(.subheadline.bold())
          .foregroundStyle(.primary)
          .fixedSize()
          .background(alignment: .bottom) {
            Rectangle()
              .fill(Theme.reasonHighlight(scheme))
              .frame(height: 7)
          }
        Text(item.reason)
          .font(.subheadline)
          .foregroundStyle(.primary.opacity(0.88))
          .lineSpacing(3)
          .multilineTextAlignment(.leading)
          .frame(maxWidth: .infinity, alignment: .leading)
      }
      .accessibilityIdentifier("edition-reason-\(item.position)")

      if item.article_available, let postID = item.post_id {
        bookmarkButton(postID: postID, saved: saved, position: item.position)
      }
    }
  }

  // MARK: - Compact List 02+

  private func compactListCard(_ items: [DailyEditionItem]) -> some View {
    VStack(alignment: .leading, spacing: 0) {
      ForEach(Array(items.enumerated()), id: \.element.id) { index, item in
        compactRow(item)
        if index < items.count - 1 {
          Divider()
        }
      }
    }
    .padding(.horizontal, 15)
    .background(Theme.cardSurface, in: RoundedRectangle(cornerRadius: 18, style: .continuous))
    .padding(.horizontal, 12)
  }

  private func compactRow(_ item: DailyEditionItem) -> some View {
    let numText = String(format: "%02d", item.position)
    let titleText = displayTitle(for: item)
    let translated = isTranslated(item)
    let meta = metaLine(for: item)
    let saved = isSaved(item)
    let thumbPath = item.article_available ? validImagePath(item.image) : nil

    return HStack(alignment: .top, spacing: 10) {
      Text(numText)
        .font(.system(size: 20, design: .serif).italic())
        .foregroundStyle(Theme.editionNumber(scheme))
        .frame(width: 28, alignment: .leading)
        .padding(.top, 1)
        .accessibilityIdentifier("edition-num-\(numText)")

      VStack(alignment: .leading, spacing: 6) {
        if item.article_available, let postID = item.post_id {
          NavigationLink {
            Detail(reader: reader, store: store, id: postID, scene: "edition")
          } label: {
            VStack(alignment: .leading, spacing: 5) {
              TranslatedListTitle(text: titleText, isTranslated: translated, lineLimit: 3)
              Text(meta)
                .font(.caption)
                .foregroundStyle(.secondary)
              if !item.reason.isEmpty {
                Text(item.reason)
                  .font(.footnote)
                  .foregroundStyle(.secondary)
                  .lineSpacing(3)
                  .lineLimit(3)
                  .multilineTextAlignment(.leading)
              }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .contentShape(Rectangle())
          }
          .buttonStyle(.plain)
          .accessibilityIdentifier("edition-item-\(item.position)")
        } else {
          VStack(alignment: .leading, spacing: 6) {
            HStack(alignment: .firstTextBaseline, spacing: 6) {
              TranslatedListTitle(text: titleText, isTranslated: translated, lineLimit: 3)
            }
            HStack(spacing: 6) {
              Text(meta)
                .font(.caption)
                .foregroundStyle(.secondary)
              expiredBadge
            }
            if !item.reason.isEmpty {
              Text(item.reason)
                .font(.footnote)
                .foregroundStyle(.secondary)
                .lineSpacing(3)
                .lineLimit(3)
                .multilineTextAlignment(.leading)
            }
            expiredFooter(item)
          }
          .frame(maxWidth: .infinity, alignment: .leading)
          .accessibilityElement(children: .contain)
          .accessibilityIdentifier("edition-expired-\(item.position)")
        }

        if let cluster = item.event_cluster, cluster.member_count >= 2 {
          eventClusterButton(cluster: cluster, position: item.position)
            .padding(.top, 4)
        }
      }
      .frame(maxWidth: .infinity, alignment: .leading)

      if item.article_available, let postID = item.post_id {
        VStack(alignment: .trailing, spacing: 6) {
          if let thumbPath {
            Cover(
              reader: reader,
              post: coverPost(for: item, imagePath: thumbPath),
              height: 62,
              onMissing: {
                failedImages.insert(thumbPath)
              }
            )
            .frame(width: 70, height: 62)
            .clipShape(RoundedRectangle(cornerRadius: 11, style: .continuous))
          }
          bookmarkButton(postID: postID, saved: saved, position: item.position)
        }
      }
    }
    .padding(.vertical, 16)
  }

  // MARK: - Shared Controls

  private func bookmarkButton(postID: Int, saved: Bool, position: Int) -> some View {
    Button {
      store.setSaved(postID, value: !saved)
    } label: {
      Image(systemName: saved ? "bookmark.fill" : "bookmark")
        .font(.body)
        .foregroundStyle(saved ? Color.orange : Color.secondary)
        .frame(width: 36, height: 36)
        .contentShape(Rectangle())
    }
    .buttonStyle(.plain)
    .accessibilityLabel(saved ? "取消收藏" : "收藏")
    .accessibilityIdentifier("edition-save-\(position)")
  }

  private func eventClusterButton(cluster: EventClusterInfo, position: Int) -> some View {
    NavigationLink {
      EventClusterView(reader: reader, store: store, initialCluster: cluster)
    } label: {
      HStack(spacing: 6) {
        Text("同一事件 · \(cluster.member_count) 个来源")
          .font(.caption.weight(.semibold))
        Spacer(minLength: 4)
        Text("查看不同观点 ›")
          .font(.caption)
      }
      .foregroundStyle(Theme.eventForeground(scheme))
      .padding(.horizontal, 12)
      .padding(.vertical, 9)
      .frame(maxWidth: .infinity)
      .background(Theme.eventBackground(scheme), in: RoundedRectangle(cornerRadius: 11, style: .continuous))
    }
    .buttonStyle(.plain)
    .accessibilityIdentifier("edition-event-\(position)")
  }

  private var expiredBadge: some View {
    Text(personal ? "不可用" : "原文已清理")
      .font(.caption2.weight(.semibold))
      .foregroundStyle(Theme.statusWarning)
      .padding(.horizontal, 7)
      .padding(.vertical, 2)
      .background(Theme.statusWarning.opacity(0.14), in: Capsule())
  }

  private func expiredFooter(_ item: DailyEditionItem) -> some View {
    VStack(alignment: .leading, spacing: 6) {
      let notice = (item.archived_notice?.isEmpty == false)
        ? item.archived_notice!
        : "原文已按保留策略清理，可前往原站查看"
      Text(notice)
        .font(.caption)
        .foregroundStyle(.secondary)
      if let url = isHTTP(item.link) {
        Button {
          openedURL = PresentedURL(url: url)
        } label: {
          Label("查看原站", systemImage: "safari")
            .font(.caption.bold())
            .foregroundStyle(Theme.accentText(scheme))
            .padding(.horizontal, 10)
            .padding(.vertical, 6)
            .background(Theme.tagBackground(scheme), in: Capsule())
        }
        .buttonStyle(.plain)
        .accessibilityIdentifier("edition-open-origin-\(item.position)")
      }
    }
    .padding(.top, 2)
  }

  // MARK: - Pending / Empty / Error States

  private func pendingEditionCard(_ payload: TodayEditionResponse) -> some View {
    ShiquCard(padding: 20) {
      VStack(alignment: .leading, spacing: 12) {
        HStack(spacing: 8) {
          Image(systemName: "clock")
            .font(.title3)
            .foregroundStyle(Theme.accentText(scheme))
          Text(personal ? (payload.settings?.enabled == false ? "私人简报已关闭" : "今日简报筹备中") : "今日精选筹备中")
            .font(.system(.headline, design: .serif, weight: .bold))
        }

        let detailText: String = {
          if let msg = payload.pending_message, !msg.isEmpty { return msg }
          let nextTime = payload.next_publish_time ?? "07:00"
          return "每日北京时间 \(nextTime) 发布今日精选，当前可先翻阅往期、推荐或最新内容。"
        }()
        Text(detailText)
          .font(.subheadline)
          .foregroundStyle(.secondary)
          .lineSpacing(4)

        HStack(spacing: 10) {
          if payload.latest_published != nil || payload.archive_count > 0 {
            Button("查看往期") {
              showingArchive = true
            }
            .buttonStyle(.borderedProminent)
            .tint(Theme.brandYellow)
            .foregroundStyle(.black)
            .accessibilityIdentifier("edition-pending-archive")
          }
          Button("看看推荐") { onSwitchMode("recommend") }
            .buttonStyle(.bordered)
            .accessibilityIdentifier("edition-jump-recommend")
          Button("看看最新") { onSwitchMode("latest") }
            .buttonStyle(.bordered)
            .accessibilityIdentifier("edition-jump-latest")
        }
        .padding(.top, 4)
      }
    }
    .padding(.horizontal, 12)
    .accessibilityElement(children: .contain)
    .accessibilityIdentifier("edition-pending-card")
  }

  private func emptyEditionCard(_ edition: DailyEditionDetail) -> some View {
    ShiquCard(padding: 20) {
      VStack(alignment: .leading, spacing: 12) {
        Text(personal ? "本期没有合适的未读文章" : isViewingToday ? "今日暂无符合精选标准的文章" : "本期暂无符合精选标准的文章")
          .font(.system(.headline, design: .serif, weight: .bold))
        let reason = (edition.empty_reason?.isEmpty == false)
          ? edition.empty_reason!
          : "今日候选文章暂未达到精选标准，已留空不凑数。"
        Text(reason)
          .font(.subheadline)
          .foregroundStyle(.secondary)
          .lineSpacing(4)
          .accessibilityIdentifier("edition-empty-reason")

        HStack(spacing: 10) {
          Button("看看推荐") { onSwitchMode("recommend") }
            .buttonStyle(.borderedProminent)
            .tint(Theme.brandYellow)
            .foregroundStyle(.black)
            .accessibilityIdentifier("edition-jump-recommend")
          Button("看看最新") { onSwitchMode("latest") }
            .buttonStyle(.bordered)
            .accessibilityIdentifier("edition-jump-latest")
          if isViewingToday {
            Button(personal ? "往期简报" : "往期精选") { showingArchive = true }
              .buttonStyle(.bordered)
              .accessibilityIdentifier("edition-empty-archive")
          }
        }
        .padding(.top, 4)
      }
    }
    .padding(.horizontal, 12)
    .accessibilityElement(children: .contain)
    .accessibilityIdentifier("edition-empty-card")
  }

  private func archiveErrorCard(dateKey: String) -> some View {
    ShiquCard(padding: 20) {
      VStack(alignment: .leading, spacing: 12) {
        HStack(spacing: 8) {
          Image(systemName: "wifi.exclamationmark")
            .foregroundStyle(Theme.statusWarning)
          Text("无法加载 \(selectedSummary?.date_label ?? dateKey) 的刊期")
            .font(.headline)
        }
        Text(errorMessage ?? "当前网络不稳定，暂无法读取该期内容。请稍后重试。")
          .font(.subheadline)
          .foregroundStyle(.secondary)
          .lineSpacing(3)

        HStack(spacing: 12) {
          Button("重试") {
            Task { await reloadCurrent(forceNetwork: true) }
          }
          .buttonStyle(.borderedProminent)
          .tint(Theme.brandYellow)
          .foregroundStyle(.black)
          .accessibilityIdentifier("edition-retry-button")

          Button("回到今天") {
            Task { await loadToday(forceNetwork: true) }
          }
          .buttonStyle(.bordered)
          .accessibilityIdentifier("edition-error-back-today")
        }
        .padding(.top, 4)
      }
    }
    .padding(.horizontal, 12)
    .accessibilityElement(children: .contain)
    .accessibilityIdentifier("edition-archive-error")
  }

  private func todayErrorCard(_ message: String) -> some View {
    ShiquCard(padding: 20) {
      VStack(alignment: .leading, spacing: 12) {
        Text(personal ? "简报加载失败" : "今日精选加载失败")
          .font(.headline)
        Text(message)
          .font(.subheadline)
          .foregroundStyle(.secondary)
        HStack(spacing: 12) {
          Button("重试") {
            Task { await loadToday(forceNetwork: true) }
          }
          .buttonStyle(.borderedProminent)
          .tint(Theme.brandYellow)
          .foregroundStyle(.black)
          .accessibilityIdentifier("edition-retry-button")

          Button("看看最新") { onSwitchMode("latest") }
            .buttonStyle(.bordered)
            .accessibilityIdentifier("edition-jump-latest")
        }
      }
    }
    .padding(.horizontal, 12)
    .accessibilityElement(children: .contain)
    .accessibilityIdentifier("edition-today-error")
  }

  private func cacheNoticeBanner(_ message: String) -> some View {
    HStack(spacing: 10) {
      Image(systemName: "wifi.slash")
        .foregroundStyle(.orange)
      Text("\(message) · 显示本地缓存")
        .font(.caption.bold())
        .foregroundStyle(.primary)
      Spacer()
      Button("重试") {
        Task { await reloadCurrent(forceNetwork: true) }
      }
      .font(.caption.bold())
      .foregroundStyle(.blue)
      .accessibilityIdentifier("edition-cache-retry")
    }
    .padding(.horizontal, 14)
    .padding(.vertical, 9)
    .background(Color.orange.opacity(0.14), in: RoundedRectangle(cornerRadius: 12, style: .continuous))
    .padding(.horizontal, 12)
    .accessibilityElement(children: .contain)
    .accessibilityIdentifier("edition-cache-banner")
  }
}

private struct EditionArchiveView: View {
  let reader: Reader
  let publication: Publication
  private var personal: Bool { publication == .brief }
  let selectedDateKey: String?
  let onSelect: (DailyEditionSummary) -> Void

  @State private var editions: [DailyEditionSummary] = []
  @State private var todayDateKey: String? = nil
  @State private var loading = false
  @State private var errorMessage: String? = nil
  @State private var showingCache = false

  @Environment(\.dismiss) private var dismiss
  @Environment(\.colorScheme) private var scheme

  @MainActor
  private func loadArchive() async {
    loading = true
    errorMessage = nil
    if publication.allowsCache, editions.isEmpty,
       let cached = FeedCache.loadEditionArchive(
         server: reader.base.absoluteString, token: reader.token)
    {
      editions = cached.editions
      todayDateKey = cached.today_date_key
      showingCache = true
    }
    do {
      let resp: EditionArchiveResponse = try await reader.load(publication.archive)
      editions = resp.editions
      todayDateKey = resp.today_date_key
      showingCache = false
      errorMessage = nil
      loading = false
      guard publication.allowsCache else { return }
      FeedCache.saveEditionArchive(
        resp, server: reader.base.absoluteString, token: reader.token)
    } catch {
      loading = false
      errorMessage = Session.describeNetworkError(error)
    }
  }

  var body: some View {
    List {
      if showingCache, let err = errorMessage {
        Section {
          HStack {
            Image(systemName: "wifi.slash").foregroundStyle(.orange)
            Text("\(err) · 显示缓存目录").font(.caption)
            Spacer()
            Button("重试") { Task { await loadArchive() } }
              .font(.caption.bold())
          }
        }
      }

      if editions.isEmpty && !loading {
        Section {
          VStack(alignment: .leading, spacing: 8) {
            Text(errorMessage ?? (personal ? "最近 90 天还没有已发布的简报" : "最近 30 天还没有已发布的精选"))
              .font(.subheadline)
              .foregroundStyle(.secondary)
            if errorMessage != nil {
              Button("重试") { Task { await loadArchive() } }
                .font(.subheadline.bold())
                .accessibilityIdentifier("edition-archive-list-retry")
            }
          }
          .padding(.vertical, 8)
        }
      } else {
        Section(personal ? "最近 90 天简报" : "最近 30 天精选") {
          ForEach(editions) { summary in
            let isTodayRow = summary.date_key == todayDateKey
            let isCurrent = selectedDateKey == summary.date_key
              || (selectedDateKey == nil && isTodayRow)
            Button {
              onSelect(summary)
            } label: {
              HStack(alignment: .center, spacing: 12) {
                VStack(alignment: .leading, spacing: 4) {
                  HStack(spacing: 6) {
                    Text("\(summary.date_label) · \(summary.weekday_label)")
                      .font(.headline)
                      .foregroundStyle(.primary)
                    if isTodayRow {
                      Text("今日")
                        .font(.caption2.bold())
                        .padding(.horizontal, 6)
                        .padding(.vertical, 2)
                        .background(Theme.brandYellow, in: Capsule())
                        .foregroundStyle(.black)
                    }
                    if summary.generation_mode == "local_rule" {
                      Text("本地规则")
                        .font(.caption2)
                        .foregroundStyle(Theme.tagForeground(scheme))
                        .padding(.horizontal, 6)
                        .padding(.vertical, 2)
                        .background(Theme.tagBackground(scheme), in: Capsule())
                    }
                  }
                  if let lead = summary.lead_title, !lead.isEmpty {
                    Text(lead)
                      .font(.subheadline)
                      .foregroundStyle(.secondary)
                      .lineLimit(1)
                  }
                  Text("\(summary.item_count) 篇 · 共 \(summary.total_minutes) 分钟 · 已读 \(summary.read_count)/\(summary.item_count)")
                    .font(.caption)
                    .foregroundStyle(.secondary)
                }
                Spacer()
                if isCurrent {
                  Image(systemName: "checkmark")
                    .font(.caption.bold())
                    .foregroundStyle(Theme.accentText(scheme))
                } else {
                  Image(systemName: "chevron.right")
                    .font(.caption)
                    .foregroundStyle(.tertiary)
                }
              }
              .padding(.vertical, 4)
              .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityIdentifier("edition-archive-row-\(summary.date_key)")
          }
        }
      }
    }
    .overlay {
      if loading && editions.isEmpty {
        ProgressView("加载往期…")
      }
    }
    .navigationTitle(personal ? "往期简报" : "往期精选")
    .navigationBarTitleDisplayMode(.inline)
    .toolbar {
      ToolbarItem(placement: .cancellationAction) {
        Button("关闭") { dismiss() }
      }
    }
    .task { await loadArchive() }
  }
}
