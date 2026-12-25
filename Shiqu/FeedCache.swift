import CryptoKit
import Foundation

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

  private static var fileURL: URL {
    let base =
      FileManager.default.urls(for: .cachesDirectory, in: .userDomainMask).first
      ?? FileManager.default.temporaryDirectory
    return base.appendingPathComponent("ShiquCache", isDirectory: true)
      .appendingPathComponent("feed.json")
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
      clearAll()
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

  static func clearAll() {
    let dir = fileURL.deletingLastPathComponent()
    try? FileManager.default.removeItem(at: dir)
  }
}
