import SwiftUI

struct UserStats: Decodable, Equatable {
  let read: Int
  let saved: Int
  let liked: Int
}

struct FolderItem: Decodable, Identifiable, Equatable {
  let id: Int
  let name: String
  let created_at: Int
  let count: Int
}

struct ChannelItem: Decodable, Identifiable, Equatable {
  let topic: String
  let count: Int
  let hidden: Bool
  var id: String { topic }
}

struct ChannelsResponse: Decodable {
  let channels: [ChannelItem]
  let hidden_topics: [String]
}

struct HiddenTopicsResponse: Decodable {
  let hidden_topics: [String]
}

struct SavesResponse: Decodable {
  let items: [Post]
  let total: Int
}

struct SearchResponse: Decodable {
  let items: [Post]
  let query: String
  let scope: String
}

struct DiscoverHotResponse: Decodable {
  let items: [Post]
  let offset: Int
  let next_offset: Int?
  let has_more: Bool
  let total: Int
  let snapshot: Int?
}

struct StateUpdateResult: Decodable {
  let post_id: Int
  let read_at: Int?
  let liked: Bool
  let saved: Bool
  let saved_at: Int?
  let liked_version: Int?
  let saved_version: Int?
  let folder_id: Int?
  let stats: UserStats
}

enum TopicStyle {
  static let icons = [
    "技术": ("chevron.left.forwardslash.chevron.right", "代码"), "科技": ("cpu", "芯片"),
    "社区": ("bubble.left.and.bubble.right", "双对话框"), "讨论": ("quote.opening", "引号"),
    "动手做": ("wrench.adjustable", "扳手"), "工具": ("briefcase", "工具箱"),
    "太空": ("moon.stars", "环行星"), "科学": ("flask", "烧瓶"),
    "在路上": ("signpost.right.and.left", "路标"), "旅行": ("suitcase.rolling", "行李箱"),
    "见闻": ("binoculars", "望远镜"), "宝藏网站": ("shippingbox", "宝箱"),
    "家庭实验室": ("house", "房屋"), "设计": ("pencil.tip", "笔尖"),
    "人文": ("book", "书本"), "生活": ("cup.and.saucer", "茶杯")
  ]

  static func symbol(for topic: String) -> String { icons[topic]?.0 ?? "tag" }

  @ViewBuilder
  static func glyph(_ topic: String, among names: [String] = []) -> some View {
    if topic == "太空" {
      ZStack {
        Circle().stroke(lineWidth: 1.8).frame(width: 17, height: 17)
        Ellipse().stroke(lineWidth: 1.6).frame(width: 27, height: 7).rotationEffect(.degrees(-26))
      }
    } else if let icon = icons[topic] {
      Image(systemName: icon.0)
    } else {
      Text(shortName(topic, among: names)).font(.caption.bold()).lineLimit(1).minimumScaleFactor(0.45)
    }
  }

  static func shortName(_ topic: String, among names: [String]) -> String {
    var length = 2
    while length < topic.count && names.contains(where: { $0 != topic && $0.hasPrefix(topic.prefix(length)) }) {
      length += 1
    }
    return String(topic.prefix(length))
  }

  static func tint(for topic: String, scheme: ColorScheme = .light) -> Color {
    switch topic {
    case "在路上", "旅行":
      return scheme == .dark
        ? Color(red: 0.45, green: 0.76, blue: 0.96)
        : Color(red: 0.16, green: 0.48, blue: 0.67)
    case "动手做", "工具":
      return scheme == .dark
        ? Color(red: 0.98, green: 0.66, blue: 0.36)
        : Color(red: 0.78, green: 0.41, blue: 0.15)
    case "家庭实验室", "太空", "科学":
      return scheme == .dark
        ? Color(red: 0.38, green: 0.82, blue: 0.70)
        : Color(red: 0.13, green: 0.51, blue: 0.42)
    case "技术", "科技", "社区":
      return scheme == .dark
        ? Color(red: 0.70, green: 0.64, blue: 0.98)
        : Color(red: 0.42, green: 0.35, blue: 0.76)
    default:
      return Theme.accentText(scheme)
    }
  }

  static func background(for topic: String, scheme: ColorScheme = .light) -> Color {
    tint(for: topic, scheme: scheme).opacity(scheme == .dark ? 0.22 : 0.14)
  }
}

@MainActor
final class LibraryStore: ObservableObject {
  let reader: Reader
  @Published var stats = UserStats(read: 0, saved: 0, liked: 0)
  @Published var folders: [FolderItem] = []
  @Published var channels: [ChannelItem] = []
  @Published var hiddenTopics: Set<String> = []
  @Published var likedOverrides: [Int: Bool] = [:]
  @Published var savedOverrides: [Int: Bool] = [:]
  @Published var folderOverrides: [Int: Int?] = [:]
  @Published var readIDs: Set<Int> = []
  @Published var errorMessage: String?
  @Published var saveVersion = 0
  @Published var saveRollbackVersion = 0
  @Published var preferencesSyncedVersion = 0
  @Published var eventsVersion = 0
  @Published var knownAITitles: [Int: AITitleResult] = [:]
  private var retryAction: (() async -> Void)?

  private var confirmedLiked: [Int: Bool] = [:]
  private var desiredLiked: [Int: Bool] = [:]
  private var likedRevision: [Int:Int] = [:]
  private var savedRevision: [Int:Int] = [:]
  private var likeSeq: [Int: Int] = [:]
  private var syncingLikes: Set<Int> = []

  private var confirmedSaved: [Int: Bool] = [:]
  private var desiredSaved: [Int: Bool] = [:]
  private var saveSeq: [Int: Int] = [:]
  private var syncingSaves: Set<Int> = []
  private var confirmedFolders: [Int: Int?] = [:]

  private var confirmedHiddenTopics: Set<String> = []
  private var desiredHiddenTopics: Set<String>? = nil
  private var topicsSeq = 0
  private var syncingHiddenTopics = false

  private let maxAutoRetries = 3
  private var retrySleeps: [String: (id: UUID, task: Task<Void, Never>)] = [:]

  private var statsEpoch = 0
  private var topicsEpoch = 0

  private func isAuthError(_ error: Error) -> Bool {
    (error as? URLError)?.code == .userAuthenticationRequired
  }

  private func cancelRetrySleep(_ key: String) {
    retrySleeps.removeValue(forKey: key)?.task.cancel()
  }

  private func waitBeforeRetry(attempt: Int, key: String) async {
    let delays = [300, 600, 1000]
    let ms = delays[min(max(attempt - 1, 0), delays.count - 1)]
    let id = UUID()
    let task: Task<Void, Never> = Task {
      try? await Task.sleep(for: .milliseconds(ms))
    }
    retrySleeps[key] = (id: id, task: task)
    await task.value
    if retrySleeps[key]?.id == id {
      retrySleeps.removeValue(forKey: key)
    }
  }

  init(reader: Reader) {
    self.reader = reader
  }

  func isLiked(_ post: Post) -> Bool {
    likedOverrides[post.id] ?? (post.liked ?? false)
  }

  func isSaved(_ post: Post) -> Bool {
    savedOverrides[post.id] ?? (post.saved ?? false)
  }

  func isSaved(postID: Int?, fallback: Bool) -> Bool {
    guard let postID else { return fallback }
    return savedOverrides[postID] ?? fallback
  }

  func isRead(postID: Int?, readAt: Int?) -> Bool {
    if readAt != nil { return true }
    guard let postID else { return false }
    return readIDs.contains(postID)
  }

  func ingestEditionItems(_ items: [DailyEditionItem]) {
    for item in items {
      guard item.article_available, let postID = item.post_id else { continue }
      mergeState(id: postID, liked: item.liked, saved: item.saved,
                 likeVersion: item.liked_version, saveVersion: item.saved_version)
      if item.read_at != nil {
        readIDs.insert(postID)
      }
    }
  }

  func folderID(for post: Post) -> Int? {
    if let overridden = folderOverrides[post.id] { return overridden }
    return post.folder_id
  }

  func acceptSave(_ result: StateUpdateResult) {
    let id = result.post_id
    savedRevision[id] = result.saved_version
    savedOverrides[id] = result.saved
    confirmedSaved[id] = result.saved
    folderOverrides[id] = result.folder_id
    confirmedFolders[id] = result.folder_id
  }

  private func mergeState(id: Int, liked: Bool?, saved: Bool?, likeVersion: Int?, saveVersion: Int?) {
    if let liked, (likeVersion ?? 0) >= likedRevision[id, default: 0],
       desiredLiked[id] == nil && !syncingLikes.contains(id) {
      likedRevision[id] = likeVersion ?? 0
      confirmedLiked[id] = liked
      likedOverrides[id] = liked
    }
    if let saved, (saveVersion ?? 0) >= savedRevision[id, default: 0],
       desiredSaved[id] == nil && !syncingSaves.contains(id) {
      savedRevision[id] = saveVersion ?? 0
      confirmedSaved[id] = saved
      savedOverrides[id] = saved
    }
  }

  func ingest(_ posts: [Post]) {
    for p in posts {
      mergeState(id: p.id, liked: p.liked, saved: p.saved,
                 likeVersion: p.liked_version, saveVersion: p.saved_version)
      if (p.saved_version ?? 0) >= savedRevision[p.id, default: 0],
         desiredSaved[p.id] == nil && !syncingSaves.contains(p.id) {
        confirmedFolders[p.id] = p.folder_id
        folderOverrides[p.id] = .some(p.folder_id)
      }
      if p.read_at != nil { readIDs.insert(p.id) }
      if let ai = p.ai_title, !ai.translated_title.isEmpty {
        knownAITitles[p.id] = ai
      }
    }
  }

  func recordAITitle(_ postID: Int, _ result: AITitleResult) {
    if !result.translated_title.isEmpty {
      knownAITitles[postID] = result
    }
  }

  func resolvedAITitle(for post: Post) -> AITitleResult? {
    post.ai_title ?? knownAITitles[post.id]
  }

  func displayTitle(for post: Post) -> (text: String, isTranslated: Bool) {
    if let ai = resolvedAITitle(for: post), !ai.translated_title.isEmpty {
      return (ai.translated_title, true)
    }
    return (post.title, false)
  }

  func clearError() {
    errorMessage = nil
    retryAction = nil
  }

  func notifyEventsChanged() {
    eventsVersion += 1
  }

  func retryLast() async {
    guard let action = retryAction else { return }
    clearError()
    await action()
  }

  func loadStats() async {
    let epoch = statsEpoch
    if let result: UserStats = try? await reader.load("/v1/stats") {
      if statsEpoch == epoch && syncingLikes.isEmpty && syncingSaves.isEmpty {
        stats = result
      }
    }
  }

  func loadFolders() async {
    if let result: [FolderItem] = try? await reader.load("/v1/folders") {
      folders = result
    }
  }

  func loadChannels() async {
    let epoch = topicsEpoch
    if let result: ChannelsResponse = try? await reader.load("/v1/channels") {
      if topicsEpoch == epoch && !syncingHiddenTopics && desiredHiddenTopics == nil {
        channels = result.channels
        hiddenTopics = Set(result.hidden_topics)
        confirmedHiddenTopics = hiddenTopics
      }
    }
  }

  func loadPreferences() async {
    let epoch = topicsEpoch
    if let result: HiddenTopicsResponse = try? await reader.load("/v1/preferences") {
      if topicsEpoch == epoch && !syncingHiddenTopics && desiredHiddenTopics == nil {
        hiddenTopics = Set(result.hidden_topics)
        confirmedHiddenTopics = hiddenTopics
      }
    }
  }

  func refreshOverview() async {
    async let s: () = loadStats()
    async let f: () = loadFolders()
    async let c: () = loadChannels()
    _ = await (s, f, c)
  }

  private func sendState(
    postID: Int,
    payload: [String: Any],
    failureText: String,
    retry: @escaping () async -> Void
  ) async -> Bool {
    let sleepKey = "state-\(postID)"
    cancelRetrySleep(sleepKey)
    var lastError: Error?
    for attempt in 0...maxAutoRetries {
      do {
        let body = try JSONSerialization.data(withJSONObject: payload)
        let res: StateUpdateResult = try await reader.load(
          "/v1/posts/\(postID)/state", method: "PUT", body: body)
        if desiredLiked[postID] == nil && !syncingLikes.contains(postID) {
          likedOverrides[postID] = res.liked
          confirmedLiked[postID] = res.liked
        }
        if desiredSaved[postID] == nil && !syncingSaves.contains(postID) {
          savedRevision[postID] = res.saved_version
          savedOverrides[postID] = res.saved
          confirmedSaved[postID] = res.saved
          folderOverrides[postID] = res.folder_id
          confirmedFolders[postID] = res.folder_id
        }
        if res.read_at != nil { readIDs.insert(postID) }
        if syncingLikes.isEmpty && syncingSaves.isEmpty {
          stats = res.stats
        }
        clearError()
        if payload["saved"] != nil || payload.keys.contains("folder_id") {
          saveVersion += 1
          await loadFolders()
        }
        return true
      } catch {
        lastError = error
        if isAuthError(error) { break }
        if attempt < maxAutoRetries {
          await waitBeforeRetry(attempt: attempt + 1, key: sleepKey)
        }
      }
    }
    errorMessage = (lastError as? ServiceFailure)?.detail ?? failureText
    retryAction = retry
    return false
  }

  @discardableResult
  func markRead(_ postID: Int) async -> Bool {
    let sleepKey = "read-\(postID)"
    cancelRetrySleep(sleepKey)
    var lastError: Error?
    for attempt in 0...maxAutoRetries {
      guard !Task.isCancelled else { return false }
      let epoch = statsEpoch
      do {
        let body = try JSONSerialization.data(withJSONObject: ["read": true, "preview": true])
        let res: StateUpdateResult = try await reader.load(
          "/v1/posts/\(postID)/state", method: "PUT", body: body)
        if res.read_at != nil { readIDs.insert(postID) }
        if statsEpoch == epoch && syncingLikes.isEmpty && syncingSaves.isEmpty {
          stats = res.stats
        } else {
          stats = UserStats(read: res.stats.read, saved: stats.saved, liked: stats.liked)
        }
        clearError()
        return true
      } catch {
        if Task.isCancelled || isAuthError(error) { return false }
        lastError = error
        if attempt < maxAutoRetries {
          await waitBeforeRetry(attempt: attempt + 1, key: sleepKey)
        }
      }
    }
    guard !Task.isCancelled else { return false }
    errorMessage = (lastError as? ServiceFailure)?.detail ?? "已读记录同步失败，可点重试"
    retryAction = { [weak self] in _ = await self?.markRead(postID) }
    return false
  }

  func setLiked(_ postID: Int, value: Bool) {
    let current = likedOverrides[postID] ?? (confirmedLiked[postID] ?? false)
    likedOverrides[postID] = value
    desiredLiked[postID] = value
    likeSeq[postID, default: 0] += 1
    statsEpoch += 1
    cancelRetrySleep("like-\(postID)")
    if current != value {
      stats = UserStats(
        read: stats.read, saved: stats.saved, liked: max(0, stats.liked + (value ? 1 : -1)))
    }
    if !syncingLikes.contains(postID) {
      syncingLikes.insert(postID)
      Task { await self.flushLiked(postID) }
    }
  }

  private func flushLiked(_ postID: Int) async {
    defer { syncingLikes.remove(postID) }
    let sleepKey = "like-\(postID)"
    while let target = desiredLiked[postID] {
      let seq = likeSeq[postID] ?? 0
      let epoch = statsEpoch
      var succeeded = false
      var lastError: Error?
      for attempt in 0...maxAutoRetries {
        guard likeSeq[postID] == seq else { break }
        do {
          var mutation: [String: Any] = ["liked": target]
          mutation["liked_version"] = likedRevision[postID]
          let body = try JSONSerialization.data(withJSONObject: mutation)
          let res: StateUpdateResult = try await reader.load(
            "/v1/posts/\(postID)/state", method: "PUT", body: body)
          likedRevision[postID] = res.liked_version
          confirmedLiked[postID] = res.liked
          succeeded = true
          if likeSeq[postID] == seq {
            desiredLiked.removeValue(forKey: postID)
            likedOverrides[postID] = res.liked
            if statsEpoch == epoch && syncingSaves.isEmpty && desiredLiked.isEmpty {
              stats = res.stats
            }
            clearError()
          }
          break
        } catch {
          lastError = error
          if error is ServiceFailure || isAuthError(error) || likeSeq[postID] != seq { break }
          if attempt < maxAutoRetries {
            await waitBeforeRetry(attempt: attempt + 1, key: sleepKey)
          }
        }
      }
      if likeSeq[postID] != seq { continue }
      if !succeeded {
        let message = (lastError as? ServiceFailure)?.detail ?? "喜欢状态未保存，请重试"
        rollbackLiked(postID, failedValue: target, message: message)
        return
      }
    }
  }

  private func rollbackLiked(_ postID: Int, failedValue: Bool, message: String) {
    desiredLiked.removeValue(forKey: postID)
    let fallback = confirmedLiked[postID] ?? false
    let current = likedOverrides[postID] ?? failedValue
    likedOverrides[postID] = fallback
    if current != fallback {
      statsEpoch += 1
      stats = UserStats(
        read: stats.read, saved: stats.saved, liked: max(0, stats.liked + (fallback ? 1 : -1)))
    }
    errorMessage = message
    retryAction = { [weak self] in self?.setLiked(postID, value: failedValue) }
  }

  func setSaved(_ postID: Int, value: Bool) {
    let current = savedOverrides[postID] ?? (confirmedSaved[postID] ?? false)
    savedOverrides[postID] = value
    if !value { folderOverrides[postID] = nil }
    desiredSaved[postID] = value
    saveSeq[postID, default: 0] += 1
    statsEpoch += 1
    cancelRetrySleep("save-\(postID)")
    if current != value {
      stats = UserStats(
        read: stats.read, saved: max(0, stats.saved + (value ? 1 : -1)), liked: stats.liked)
    }
    if !syncingSaves.contains(postID) {
      syncingSaves.insert(postID)
      Task { await self.flushSaved(postID) }
    }
  }

  private func flushSaved(_ postID: Int) async {
    defer { syncingSaves.remove(postID) }
    let sleepKey = "save-\(postID)"
    while let target = desiredSaved[postID] {
      let seq = saveSeq[postID] ?? 0
      let epoch = statsEpoch
      var succeeded = false
      var lastError: Error?
      for attempt in 0...maxAutoRetries {
        guard saveSeq[postID] == seq else { break }
        do {
          var mutation: [String: Any] = ["saved": target]
          mutation["saved_version"] = savedRevision[postID]
          let body = try JSONSerialization.data(withJSONObject: mutation)
          let res: StateUpdateResult = try await reader.load(
            "/v1/posts/\(postID)/state", method: "PUT", body: body)
          savedRevision[postID] = res.saved_version
          confirmedSaved[postID] = res.saved
          confirmedFolders[postID] = res.folder_id
          succeeded = true
          if saveSeq[postID] == seq {
            desiredSaved.removeValue(forKey: postID)
            savedOverrides[postID] = res.saved
            folderOverrides[postID] = res.folder_id
            if statsEpoch == epoch && syncingLikes.isEmpty && desiredSaved.isEmpty {
              stats = res.stats
            }
            saveVersion += 1
            clearError()
            Task { await self.loadFolders() }
          }
          break
        } catch {
          lastError = error
          if error is ServiceFailure || isAuthError(error) || saveSeq[postID] != seq { break }
          if attempt < maxAutoRetries {
            await waitBeforeRetry(attempt: attempt + 1, key: sleepKey)
          }
        }
      }
      if saveSeq[postID] != seq { continue }
      if !succeeded {
        let fallbackMsg = target ? "收藏未保存，请重试" : "取消收藏未成功，请重试"
        let message = (lastError as? ServiceFailure)?.detail ?? fallbackMsg
        rollbackSaved(postID, failedValue: target, message: message)
        return
      }
    }
  }

  private func rollbackSaved(_ postID: Int, failedValue: Bool, message: String) {
    desiredSaved.removeValue(forKey: postID)
    let fallback = confirmedSaved[postID] ?? false
    let current = savedOverrides[postID] ?? failedValue
    savedOverrides[postID] = fallback
    folderOverrides[postID] = confirmedFolders[postID] ?? nil
    if current != fallback {
      statsEpoch += 1
      stats = UserStats(
        read: stats.read, saved: max(0, stats.saved + (fallback ? 1 : -1)), liked: stats.liked)
    }
    saveRollbackVersion += 1
    errorMessage = message
    retryAction = { [weak self] in self?.setSaved(postID, value: failedValue) }
  }

  @discardableResult
  func setFolder(_ postID: Int, folderID: Int?) async -> Bool {
    let payload: [String: Any] = [
      "saved_version": savedRevision[postID] ?? 0,
      "saved": true,
      "folder_id": folderID ?? NSNull(),
    ]
    return await sendState(
      postID: postID,
      payload: payload,
      failureText: "归类未保存，请重试"
    ) { [weak self] in
      await self?.setFolder(postID, folderID: folderID)
    }
  }

  func encodeQuery(_ value: String) -> String {
    var allowed = CharacterSet.urlQueryAllowed
    allowed.remove(charactersIn: "&+=#?")
    return value.addingPercentEncoding(withAllowedCharacters: allowed) ?? value
  }

  private func applyHiddenTopicsLocally(_ set: Set<String>) {
    hiddenTopics = set
    channels = channels.map {
      ChannelItem(topic: $0.topic, count: $0.count, hidden: set.contains($0.topic))
    }
  }

  func setTopicHidden(_ topic: String, hidden: Bool) {
    var next = hiddenTopics
    if hidden {
      next.insert(topic)
    } else {
      next.remove(topic)
    }
    applyHiddenTopicsLocally(next)
    desiredHiddenTopics = next
    topicsSeq += 1
    topicsEpoch += 1
    cancelRetrySleep("topics")
    if !syncingHiddenTopics {
      syncingHiddenTopics = true
      Task { await self.flushHiddenTopics() }
    }
  }

  func restoreAllTopics() {
    applyHiddenTopicsLocally([])
    desiredHiddenTopics = []
    topicsSeq += 1
    topicsEpoch += 1
    cancelRetrySleep("topics")
    if !syncingHiddenTopics {
      syncingHiddenTopics = true
      Task { await self.flushHiddenTopics() }
    }
  }

  private func flushHiddenTopics() async {
    struct Body: Encodable { let hidden_topics: [String] }
    defer { syncingHiddenTopics = false }
    let sleepKey = "topics"
    while let target = desiredHiddenTopics {
      let seq = topicsSeq
      var succeeded = false
      var lastError: Error?
      for attempt in 0...maxAutoRetries {
        guard topicsSeq == seq else { break }
        do {
          let body = try JSONEncoder().encode(Body(hidden_topics: Array(target).sorted()))
          let res: HiddenTopicsResponse = try await reader.load(
            "/v1/preferences/hidden-topics", method: "PUT", body: body)
          let confirmed = Set(res.hidden_topics)
          confirmedHiddenTopics = confirmed
          succeeded = true
          if topicsSeq == seq {
            desiredHiddenTopics = nil
            applyHiddenTopicsLocally(confirmed)
            preferencesSyncedVersion += 1
            clearError()
          }
          break
        } catch {
          lastError = error
          if isAuthError(error) || topicsSeq != seq { break }
          if attempt < maxAutoRetries {
            await waitBeforeRetry(attempt: attempt + 1, key: sleepKey)
          }
        }
      }
      if topicsSeq != seq { continue }
      if !succeeded {
        desiredHiddenTopics = nil
        applyHiddenTopicsLocally(confirmedHiddenTopics)
        topicsEpoch += 1
        let fallbackMsg = target.isEmpty ? "恢复频道失败，请重试" : "屏蔽偏好保存失败，请重试"
        errorMessage = (lastError as? ServiceFailure)?.detail ?? fallbackMsg
        retryAction = { [weak self] in
          guard let self else { return }
          self.applyHiddenTopicsLocally(target)
          self.desiredHiddenTopics = target
          self.topicsSeq += 1
          self.topicsEpoch += 1
          self.cancelRetrySleep("topics")
          if !self.syncingHiddenTopics {
            self.syncingHiddenTopics = true
            Task { await self.flushHiddenTopics() }
          }
        }
        return
      }
    }
  }
}

struct TranslatedListTitle: View {
  let text: String
  let isTranslated: Bool
  var lineLimit: Int? = 3

  var body: some View {
    HStack(alignment: .firstTextBaseline, spacing: 5) {
      if isTranslated {
        Text("译")
          .font(.caption2.bold())
          .padding(.horizontal, 4)
          .padding(.vertical, 1)
          .background(Theme.brandYellow, in: RoundedRectangle(cornerRadius: 4))
          .foregroundStyle(.black)
      }
      Text(text)
        .font(.subheadline.bold())
        .foregroundStyle(.primary)
        .lineLimit(lineLimit)
        .multilineTextAlignment(.leading)
    }
  }
}

struct PostThumb: View {
  let reader: Reader
  let post: Post
  var size: CGSize = CGSize(width: 78, height: 66)
  var channels: [String] = []
  @Environment(\.colorScheme) private var scheme

  var body: some View {
    if post.image != nil {
      Cover(reader: reader, post: post, height: size.height)
        .frame(width: size.width, height: size.height)
        .clipShape(RoundedRectangle(cornerRadius: 11))
    } else {
      ZStack {
        RoundedRectangle(cornerRadius: 11)
          .fill(TopicStyle.background(for: post.topic, scheme: scheme))
        TopicStyle.glyph(post.topic, among: channels)
          .font(.title3)
          .foregroundStyle(TopicStyle.tint(for: post.topic, scheme: scheme))
      }
      .frame(width: size.width, height: size.height)
      .accessibilityLabel("频道图标 \(post.topic)")
    }
  }
}

struct StateErrorBar: View {
  @ObservedObject var store: LibraryStore

  var body: some View {
    if let message = store.errorMessage {
      HStack(spacing: 10) {
        Image(systemName: "exclamationmark.triangle.fill").foregroundStyle(.red)
        Text(message).font(.footnote).foregroundStyle(.primary)
        Spacer()
        Button("重试") { Task { await store.retryLast() } }
          .font(.footnote.bold())
          .foregroundStyle(.blue)
        Button {
          store.clearError()
        } label: {
          Image(systemName: "xmark").font(.caption).foregroundStyle(.secondary)
        }
        .accessibilityLabel("关闭提示")
      }
      .padding(.horizontal, 14)
      .padding(.vertical, 10)
      .background(Color.red.opacity(0.1), in: RoundedRectangle(cornerRadius: 12))
      .padding(.horizontal, 12)
      .padding(.vertical, 4)
      .accessibilityIdentifier("state-error-banner")
    }
  }
}
