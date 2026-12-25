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
  let folder_id: Int?
  let stats: UserStats
}

enum TopicStyle {
  static func symbol(for topic: String) -> String {
    switch topic {
    case "在路上", "旅行": return "paperplane.fill"
    case "动手做", "工具": return "wrench.and.screwdriver.fill"
    case "家庭实验室", "太空", "科学": return "externaldrive.fill"
    case "技术", "科技": return "chevron.left.forwardslash.chevron.right"
    case "社区", "讨论": return "bubble.left.and.bubble.right.fill"
    case "见闻", "宝藏网站": return "antenna.radiowaves.left.and.right"
    default: return "tag.fill"
    }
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
  private var retryAction: (() async -> Void)?

  private var confirmedLiked: [Int: Bool] = [:]
  private var desiredLiked: [Int: Bool] = [:]
  private var syncingLikes: Set<Int> = []

  private var confirmedSaved: [Int: Bool] = [:]
  private var desiredSaved: [Int: Bool] = [:]
  private var syncingSaves: Set<Int> = []
  private var confirmedFolders: [Int: Int?] = [:]

  private var confirmedHiddenTopics: Set<String> = []
  private var desiredTopics: [String: Bool] = [:]
  private var syncingTopics: Set<String> = []
  private var syncingRestoreAll = false

  private var statsEpoch = 0
  private var topicsEpoch = 0

  init(reader: Reader) {
    self.reader = reader
  }

  func isLiked(_ post: Post) -> Bool {
    likedOverrides[post.id] ?? (post.liked ?? false)
  }

  func isSaved(_ post: Post) -> Bool {
    savedOverrides[post.id] ?? (post.saved ?? false)
  }

  func folderID(for post: Post) -> Int? {
    if let overridden = folderOverrides[post.id] { return overridden }
    return post.folder_id
  }

  func ingest(_ posts: [Post]) {
    for p in posts {
      if let l = p.liked {
        confirmedLiked[p.id] = l
        if desiredLiked[p.id] == nil && !syncingLikes.contains(p.id) && likedOverrides[p.id] == nil {
          likedOverrides[p.id] = l
        }
      }
      if let s = p.saved {
        confirmedSaved[p.id] = s
        if desiredSaved[p.id] == nil && !syncingSaves.contains(p.id) && savedOverrides[p.id] == nil {
          savedOverrides[p.id] = s
        }
      }
      confirmedFolders[p.id] = p.folder_id
      if desiredSaved[p.id] == nil && !syncingSaves.contains(p.id) && folderOverrides[p.id] == nil {
        folderOverrides[p.id] = p.folder_id
      }
      if p.read_at != nil { readIDs.insert(p.id) }
    }
  }

  func clearError() {
    errorMessage = nil
    retryAction = nil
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
      if topicsEpoch == epoch && syncingTopics.isEmpty && !syncingRestoreAll {
        channels = result.channels
        hiddenTopics = Set(result.hidden_topics)
        confirmedHiddenTopics = hiddenTopics
      }
    }
  }

  func loadPreferences() async {
    let epoch = topicsEpoch
    if let result: HiddenTopicsResponse = try? await reader.load("/v1/preferences") {
      if topicsEpoch == epoch && syncingTopics.isEmpty && !syncingRestoreAll {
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
    do {
      let body = try JSONSerialization.data(withJSONObject: payload)
      let res: StateUpdateResult = try await reader.load(
        "/v1/posts/\(postID)/state", method: "PUT", body: body)
      if desiredLiked[postID] == nil && !syncingLikes.contains(postID) {
        likedOverrides[postID] = res.liked
        confirmedLiked[postID] = res.liked
      }
      if desiredSaved[postID] == nil && !syncingSaves.contains(postID) {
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
    } catch let err as ServiceFailure {
      errorMessage = err.detail
      retryAction = retry
      return false
    } catch {
      errorMessage = failureText
      retryAction = retry
      return false
    }
  }

  @discardableResult
  func markRead(_ postID: Int) async -> Bool {
    let epoch = statsEpoch
    do {
      let body = try JSONSerialization.data(withJSONObject: ["read": true])
      let res: StateUpdateResult = try await reader.load(
        "/v1/posts/\(postID)/state", method: "PUT", body: body)
      if res.read_at != nil { readIDs.insert(postID) }
      if statsEpoch == epoch && syncingLikes.isEmpty && syncingSaves.isEmpty {
        stats = res.stats
      } else {
        stats = UserStats(read: res.stats.read, saved: stats.saved, liked: stats.liked)
      }
      return true
    } catch let err as ServiceFailure {
      errorMessage = err.detail
      retryAction = { [weak self] in _ = await self?.markRead(postID) }
      return false
    } catch {
      errorMessage = "已读记录同步失败，可点重试"
      retryAction = { [weak self] in _ = await self?.markRead(postID) }
      return false
    }
  }

  func setLiked(_ postID: Int, value: Bool) {
    let current = likedOverrides[postID] ?? (confirmedLiked[postID] ?? false)
    likedOverrides[postID] = value
    desiredLiked[postID] = value
    statsEpoch += 1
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
    while let target = desiredLiked[postID] {
      let epoch = statsEpoch
      do {
        let body = try JSONSerialization.data(withJSONObject: ["liked": target])
        let res: StateUpdateResult = try await reader.load(
          "/v1/posts/\(postID)/state", method: "PUT", body: body)
        confirmedLiked[postID] = res.liked
        if desiredLiked[postID] == target {
          desiredLiked.removeValue(forKey: postID)
          likedOverrides[postID] = res.liked
          if statsEpoch == epoch && syncingSaves.isEmpty && desiredLiked.isEmpty {
            stats = res.stats
          }
          clearError()
        }
      } catch let err as ServiceFailure {
        if desiredLiked[postID] == target {
          rollbackLiked(postID, failedValue: target, message: err.detail)
        }
        return
      } catch {
        if desiredLiked[postID] == target {
          rollbackLiked(postID, failedValue: target, message: "喜欢状态未保存，请重试")
        }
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
    statsEpoch += 1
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
    while let target = desiredSaved[postID] {
      let epoch = statsEpoch
      do {
        let body = try JSONSerialization.data(withJSONObject: ["saved": target])
        let res: StateUpdateResult = try await reader.load(
          "/v1/posts/\(postID)/state", method: "PUT", body: body)
        confirmedSaved[postID] = res.saved
        confirmedFolders[postID] = res.folder_id
        if desiredSaved[postID] == target {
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
      } catch let err as ServiceFailure {
        if desiredSaved[postID] == target {
          rollbackSaved(postID, failedValue: target, message: err.detail)
        }
        return
      } catch {
        if desiredSaved[postID] == target {
          rollbackSaved(
            postID,
            failedValue: target,
            message: target ? "收藏未保存，请重试" : "取消收藏未成功，请重试"
          )
        }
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

  private func applyTopicLocally(_ topic: String, hidden: Bool) {
    if hidden {
      hiddenTopics.insert(topic)
    } else {
      hiddenTopics.remove(topic)
    }
    channels = channels.map {
      $0.topic == topic ? ChannelItem(topic: $0.topic, count: $0.count, hidden: hidden) : $0
    }
  }

  func setTopicHidden(_ topic: String, hidden: Bool) {
    applyTopicLocally(topic, hidden: hidden)
    desiredTopics[topic] = hidden
    topicsEpoch += 1
    if !syncingTopics.contains(topic) {
      syncingTopics.insert(topic)
      Task { await self.flushTopic(topic) }
    }
  }

  private func flushTopic(_ topic: String) async {
    struct Body: Encodable {
      let topic: String
      let hidden: Bool
    }
    defer { syncingTopics.remove(topic) }
    while let target = desiredTopics[topic] {
      do {
        let body = try JSONEncoder().encode(Body(topic: topic, hidden: target))
        let res: HiddenTopicsResponse = try await reader.load(
          "/v1/preferences/topic", method: "PUT", body: body)
        confirmedHiddenTopics = Set(res.hidden_topics)
        if desiredTopics[topic] == target {
          desiredTopics.removeValue(forKey: topic)
          applyTopicLocally(topic, hidden: target)
          if desiredTopics.isEmpty && !syncingRestoreAll {
            preferencesSyncedVersion += 1
          }
          clearError()
        }
      } catch let err as ServiceFailure {
        if desiredTopics[topic] == target {
          rollbackTopic(topic, failedValue: target, message: err.detail)
        }
        return
      } catch {
        if desiredTopics[topic] == target {
          rollbackTopic(topic, failedValue: target, message: "屏蔽偏好保存失败，请重试")
        }
        return
      }
    }
  }

  private func rollbackTopic(_ topic: String, failedValue: Bool, message: String) {
    desiredTopics.removeValue(forKey: topic)
    let fallback = confirmedHiddenTopics.contains(topic)
    applyTopicLocally(topic, hidden: fallback)
    topicsEpoch += 1
    errorMessage = message
    retryAction = { [weak self] in self?.setTopicHidden(topic, hidden: failedValue) }
  }

  func restoreAllTopics() {
    struct Body: Encodable { let hidden_topics: [String] }
    let prevHidden = hiddenTopics
    let prevChannels = channels
    hiddenTopics = []
    channels = channels.map { ChannelItem(topic: $0.topic, count: $0.count, hidden: false) }
    desiredTopics.removeAll()
    topicsEpoch += 1
    let epoch = topicsEpoch
    syncingRestoreAll = true
    Task { [weak self] in
      guard let self else { return }
      defer { self.syncingRestoreAll = false }
      do {
        let body = try JSONEncoder().encode(Body(hidden_topics: []))
        let res: HiddenTopicsResponse = try await self.reader.load(
          "/v1/preferences/hidden-topics", method: "PUT", body: body)
        self.confirmedHiddenTopics = Set(res.hidden_topics)
        if self.topicsEpoch == epoch {
          self.hiddenTopics = Set(res.hidden_topics)
          self.preferencesSyncedVersion += 1
          self.clearError()
        }
      } catch {
        if self.topicsEpoch == epoch {
          self.hiddenTopics = prevHidden
          self.channels = prevChannels
          self.errorMessage = "恢复频道失败，请重试"
          self.retryAction = { [weak self] in self?.restoreAllTopics() }
        }
      }
    }
  }
}

struct PostThumb: View {
  let reader: Reader
  let post: Post
  var size: CGSize = CGSize(width: 78, height: 66)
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
        Image(systemName: TopicStyle.symbol(for: post.topic))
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
