import CryptoKit
import Foundation
import UIKit

struct CachedModeFeed: Codable {
  let mode: String
  let snapshot: Int
  let next: String?
  let allHidden: Bool
  let items: [Post]
  let syncedAt: Int
}

private struct FeedCacheEnvelope: Codable {
  let scopeHash: String
  var modes: [String: CachedModeFeed]
}

enum FeedCache {
  private static let maxCachedItems = 20

  private static var cacheDirectory: URL {
    let base =
      FileManager.default.urls(for: .cachesDirectory, in: .userDomainMask).first
      ?? FileManager.default.temporaryDirectory
    return base.appendingPathComponent("ShiquCache", isDirectory: true)
  }

  private static var fileURL: URL {
    cacheDirectory.appendingPathComponent("feed.json")
  }

  private static var detailsDirectory: URL {
    cacheDirectory.appendingPathComponent("details", isDirectory: true)
  }

  private static var editionsDirectory: URL {
    cacheDirectory.appendingPathComponent("editions", isDirectory: true)
  }

  fileprivate static var imagesDirectory: URL {
    cacheDirectory.appendingPathComponent("images", isDirectory: true)
  }

  private static func scopeHash(server: String, token: String?) -> String {
    let raw = "\(server)|\(token ?? "")"
    let digest = SHA256.hash(data: Data(raw.utf8))
    return digest.map { String(format: "%02x", $0) }.joined()
  }

  private static func readEnvelope(expectedHash: String) -> FeedCacheEnvelope? {
    guard let data = try? Data(contentsOf: fileURL),
      let envelope = try? JSONDecoder().decode(FeedCacheEnvelope.self, from: data)
    else {
      return nil
    }
    guard envelope.scopeHash == expectedHash else {
      removeDirectory()
      Task { @MainActor in ImageCache.shared.clearAll() }
      return nil
    }
    return envelope
  }

  static func save(
    items: [Post],
    snapshot: Int,
    next: String?,
    allHidden: Bool,
    mode: String,
    server: String,
    token: String?,
    syncedAt: Int
  ) {
    let hash = scopeHash(server: server, token: token)
    var envelope = readEnvelope(expectedHash: hash) ?? FeedCacheEnvelope(scopeHash: hash, modes: [:])
    envelope.modes[mode] = CachedModeFeed(
      mode: mode,
      snapshot: snapshot,
      next: next,
      allHidden: allHidden,
      items: Array(items.prefix(maxCachedItems)),
      syncedAt: syncedAt
    )
    do {
      let dir = fileURL.deletingLastPathComponent()
      try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
      let encoded = try JSONEncoder().encode(envelope)
      try encoded.write(to: fileURL, options: .atomic)
    } catch {
      // Cache write failure must never disrupt online reading
    }
  }

  static func load(mode: String, server: String, token: String?) -> CachedModeFeed? {
    let hash = scopeHash(server: server, token: token)
    return readEnvelope(expectedHash: hash)?.modes[mode]
  }

  private struct DetailEnvelope: Codable {
    let scopeHash: String
    let post: Post
    let savedAt: Int
  }

  static func saveDetail(_ post: Post, server: String, token: String?) {
    let hash = scopeHash(server: server, token: token)
    let dir = detailsDirectory
    do {
      try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
      let url = dir.appendingPathComponent("\(post.id).json")
      let env = DetailEnvelope(scopeHash: hash, post: post, savedAt: Int(Date().timeIntervalSince1970))
      let data = try JSONEncoder().encode(env)
      try data.write(to: url, options: .atomic)
      // Bound cached details to the 30 most recent files.
      if let files = try? FileManager.default.contentsOfDirectory(
        at: dir, includingPropertiesForKeys: [.contentModificationDateKey], options: [.skipsHiddenFiles]
      ), files.count > 30 {
        let sorted = files.sorted { a, b in
          let da = (try? a.resourceValues(forKeys: [.contentModificationDateKey]).contentModificationDate) ?? .distantPast
          let db = (try? b.resourceValues(forKeys: [.contentModificationDateKey]).contentModificationDate) ?? .distantPast
          return da < db
        }
        for old in sorted.prefix(files.count - 30) {
          try? FileManager.default.removeItem(at: old)
        }
      }
    } catch {
      // Cache write failure must never disrupt reading
    }
  }

  static func loadDetail(id: Int, server: String, token: String?) -> Post? {
    let hash = scopeHash(server: server, token: token)
    let url = detailsDirectory.appendingPathComponent("\(id).json")
    guard let data = try? Data(contentsOf: url),
      let env = try? JSONDecoder().decode(DetailEnvelope.self, from: data),
      env.scopeHash == hash
    else { return nil }
    return env.post
  }

  private struct EditionEnvelope: Codable {
    let scopeHash: String
    let savedAt: Int
    let edition: DailyEditionDetail
  }

  private struct EditionArchiveEnvelope: Codable {
    let scopeHash: String
    let savedAt: Int
    let archive: EditionArchiveResponse
  }

  private static func sanitizedEditionKey(_ dateKey: String) -> String {
    let allowed = CharacterSet.alphanumerics.union(CharacterSet(charactersIn: "-_"))
    let filtered = dateKey.unicodeScalars.filter { allowed.contains($0) }
    let clean = String(String.UnicodeScalarView(filtered))
    return clean.isEmpty ? "unknown" : clean
  }

  static func saveEdition(
    _ edition: DailyEditionDetail,
    dateKey: String,
    server: String,
    token: String?
  ) {
    let hash = scopeHash(server: server, token: token)
    let dir = editionsDirectory
    do {
      try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
      let key = sanitizedEditionKey(dateKey)
      let url = dir.appendingPathComponent("edition-\(key).json")
      let env = EditionEnvelope(
        scopeHash: hash,
        savedAt: Int(Date().timeIntervalSince1970),
        edition: edition
      )
      let data = try JSONEncoder().encode(env)
      try data.write(to: url, options: .atomic)
      if let files = try? FileManager.default.contentsOfDirectory(
        at: dir, includingPropertiesForKeys: [.contentModificationDateKey], options: [.skipsHiddenFiles]
      ), files.count > 35 {
        let sorted = files.sorted { a, b in
          let da = (try? a.resourceValues(forKeys: [.contentModificationDateKey]).contentModificationDate) ?? .distantPast
          let db = (try? b.resourceValues(forKeys: [.contentModificationDateKey]).contentModificationDate) ?? .distantPast
          return da < db
        }
        for old in sorted.prefix(files.count - 35) {
          try? FileManager.default.removeItem(at: old)
        }
      }
    } catch {
      // Cache write failure must never disrupt reading
    }
  }

  static func loadEdition(
    dateKey: String,
    server: String,
    token: String?
  ) -> DailyEditionDetail? {
    let hash = scopeHash(server: server, token: token)
    let key = sanitizedEditionKey(dateKey)
    let url = editionsDirectory.appendingPathComponent("edition-\(key).json")
    guard let data = try? Data(contentsOf: url),
      let env = try? JSONDecoder().decode(EditionEnvelope.self, from: data),
      env.scopeHash == hash
    else { return nil }
    return env.edition
  }

  static func saveEditionArchive(
    _ archive: EditionArchiveResponse,
    server: String,
    token: String?
  ) {
    let hash = scopeHash(server: server, token: token)
    let dir = editionsDirectory
    do {
      try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
      let url = dir.appendingPathComponent("archive.json")
      let env = EditionArchiveEnvelope(
        scopeHash: hash,
        savedAt: Int(Date().timeIntervalSince1970),
        archive: archive
      )
      let data = try JSONEncoder().encode(env)
      try data.write(to: url, options: .atomic)
    } catch {
      // Cache write failure must never disrupt reading
    }
  }

  static func loadEditionArchive(
    server: String,
    token: String?
  ) -> EditionArchiveResponse? {
    let hash = scopeHash(server: server, token: token)
    let url = editionsDirectory.appendingPathComponent("archive.json")
    guard let data = try? Data(contentsOf: url),
      let env = try? JSONDecoder().decode(EditionArchiveEnvelope.self, from: data),
      env.scopeHash == hash
    else { return nil }
    return env.archive
  }

  private static func removeDirectory() {
    try? FileManager.default.removeItem(at: cacheDirectory)
  }

  @MainActor
  static func clearAll() {
    ImageCache.shared.clearAll()
    ReadingPositionStore.clearAll()
    removeDirectory()
  }
}

enum ReadingPositionStore {
  private static let key = "shiqu.reading_positions.v1"
  private static let maxEntries = 100

  static func save(postID: Int, blockIndex: Int) {
    guard blockIndex >= 0 else { return }
    var dict = (UserDefaults.standard.dictionary(forKey: key) as? [String: Int]) ?? [:]
    dict[String(postID)] = blockIndex
    if dict.count > maxEntries {
      let dropKeys = Array(dict.keys.sorted().prefix(dict.count - maxEntries))
      for k in dropKeys { dict.removeValue(forKey: k) }
    }
    UserDefaults.standard.set(dict, forKey: key)
  }

  static func load(postID: Int) -> Int? {
    guard let dict = UserDefaults.standard.dictionary(forKey: key) as? [String: Int] else {
      return nil
    }
    return dict[String(postID)]
  }

  static func clearAll() {
    UserDefaults.standard.removeObject(forKey: key)
  }
}

private actor DiskImageStore {
  private let directory: URL
  private let maxBytes = 100 * 1024 * 1024
  private let pruneTargetBytes = 80 * 1024 * 1024
  private let maxFileBytes = 12 * 1024 * 1024
  private var trackedBytes: Int?

  init(directory: URL) {
    self.directory = directory
  }

  private func fileURL(for key: String) -> URL {
    directory.appendingPathComponent("\(key).img")
  }

  func read(key: String) -> UIImage? {
    let url = fileURL(for: key)
    guard let data = try? Data(contentsOf: url), let raw = UIImage(data: data) else {
      return nil
    }
    var values = URLResourceValues()
    values.contentModificationDate = Date()
    var mutableURL = url
    try? mutableURL.setResourceValues(values)
    return raw.preparingForDisplay() ?? raw
  }

  func write(key: String, data: Data) {
    guard !data.isEmpty, data.count <= maxFileBytes else { return }
    let fm = FileManager.default
    do {
      try fm.createDirectory(at: directory, withIntermediateDirectories: true)
      let url = fileURL(for: key)
      let existingSize =
        (try? url.resourceValues(forKeys: [.fileSizeKey]).fileSize) ?? 0
      try data.write(to: url, options: .atomic)
      if trackedBytes == nil {
        trackedBytes = scanDirectory().reduce(0) { $0 + $1.size }
      } else {
        trackedBytes = max(0, (trackedBytes ?? 0) - existingSize + data.count)
      }
      if (trackedBytes ?? 0) > maxBytes {
        prune()
      }
    } catch {
      // Cache write failure must never disrupt reading
    }
  }

  func resetTrackedBytes() {
    trackedBytes = 0
  }

  private func scanDirectory() -> [(url: URL, size: Int, date: Date)] {
    let keys: [URLResourceKey] = [.fileSizeKey, .contentModificationDateKey]
    guard
      let urls = try? FileManager.default.contentsOfDirectory(
        at: directory, includingPropertiesForKeys: keys, options: [.skipsHiddenFiles]
      )
    else { return [] }
    return urls.compactMap { url in
      guard let vals = try? url.resourceValues(forKeys: Set(keys)),
        let size = vals.fileSize
      else { return nil }
      return (url: url, size: size, date: vals.contentModificationDate ?? .distantPast)
    }
  }

  private func prune() {
    var entries = scanDirectory().sorted { $0.date < $1.date }
    var total = entries.reduce(0) { $0 + $1.size }
    let fm = FileManager.default
    while total > pruneTargetBytes, !entries.isEmpty {
      let oldest = entries.removeFirst()
      if (try? fm.removeItem(at: oldest.url)) != nil {
        total = max(0, total - oldest.size)
      }
    }
    trackedBytes = total
  }
}

@MainActor
final class ImageCache {
  static let shared = ImageCache()

  private let memory: NSCache<NSString, UIImage> = {
    let cache = NSCache<NSString, UIImage>()
    cache.countLimit = 120
    cache.totalCostLimit = 64 * 1024 * 1024
    return cache
  }()
  private let disk = DiskImageStore(directory: FeedCache.imagesDirectory)
  private var inFlight: [String: (id: UUID, task: Task<UIImage?, Never>)] = [:]
  private var failedUntil: [String: Date] = [:]
  private var epoch = 0

  private func cacheKey(reader: Reader, path: String) -> String {
    let raw = "\(reader.base.absoluteString)|\(reader.token ?? "")|\(path)"
    let digest = SHA256.hash(data: Data(raw.utf8))
    return digest.map { String(format: "%02x", $0) }.joined()
  }

  private func pixelCost(for image: UIImage) -> Int {
    if let cg = image.cgImage {
      return cg.bytesPerRow * cg.height
    }
    return Int(image.size.width * image.size.height * image.scale * image.scale * 4)
  }

  func cachedImage(reader: Reader, path: String) -> UIImage? {
    guard path.hasPrefix("/v1/") else { return nil }
    let key = cacheKey(reader: reader, path: path) as NSString
    return memory.object(forKey: key)
  }

  func load(
    reader: Reader,
    path: String,
    negativeCacheSeconds: TimeInterval = 0
  ) async -> UIImage? {
    guard path.hasPrefix("/v1/") else { return nil }
    let key = cacheKey(reader: reader, path: path)
    if let cached = memory.object(forKey: key as NSString) {
      return cached
    }
    if negativeCacheSeconds > 0, let until = failedUntil[key], until > Date() {
      return nil
    }
    if let existing = inFlight[key] {
      return await existing.task.value
    }

    let startEpoch = epoch
    let id = UUID()
    let diskStore = disk
    let task: Task<UIImage?, Never> = Task {
      if let fromDisk = await diskStore.read(key: key) {
        return fromDisk
      }
      guard !Task.isCancelled, let bytes = try? await reader.data(path) else {
        return nil
      }
      let decoded: UIImage? = await Task.detached(priority: .utility) {
        guard let raw = UIImage(data: bytes) else { return nil }
        return raw.preparingForDisplay() ?? raw
      }.value
      guard let decoded else { return nil }
      if !Task.isCancelled {
        await diskStore.write(key: key, data: bytes)
      }
      return decoded
    }
    inFlight[key] = (id: id, task: task)
    let img = await task.value
    if inFlight[key]?.id == id {
      inFlight.removeValue(forKey: key)
    }
    guard epoch == startEpoch else { return nil }
    if let img {
      memory.setObject(img, forKey: key as NSString, cost: pixelCost(for: img))
      failedUntil.removeValue(forKey: key)
    } else if negativeCacheSeconds > 0 {
      failedUntil[key] = Date().addingTimeInterval(negativeCacheSeconds)
    }
    return img
  }

  func clearAll() {
    epoch += 1
    memory.removeAllObjects()
    failedUntil.removeAll()
    let pending = inFlight.values
    inFlight.removeAll()
    for entry in pending {
      entry.task.cancel()
    }
    let diskStore = disk
    Task { await diskStore.resetTrackedBytes() }
  }
}
