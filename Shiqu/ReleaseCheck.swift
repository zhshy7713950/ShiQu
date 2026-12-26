import CryptoKit
import Foundation

// Explicit Xcode launch argument only. No titles, account identifiers, URLs or tokens.
enum ReleaseCheck {
  static func run(_ reader: Reader) async {
    guard ProcessInfo.processInfo.arguments.contains("-ShiquCheck") else { return }
    let output = URL.documentsDirectory.appendingPathComponent("m5-check.txt")
    var lines = [
      "M5 \(Date()) build=\(Bundle.main.infoDictionary?["CFBundleVersion"] as? String ?? "?")"
    ]
    func record(_ line: String) {
      lines.append(line)
      try? lines.joined(separator: "\n").write(to: output, atomically: true, encoding: .utf8)
    }
    record("started")
    do {
      let stats: UserStats = try await reader.load("/v1/stats")
      let channels: ChannelsResponse = try await reader.load("/v1/channels")
      record(
        "saved=\(stats.saved) hidden=\(channels.hidden_topics.count) channels=\(channels.channels.count)"
      )
      for mode in ["latest", "recommend", "hot"] {
        let page: Page = try await reader.load("/v1/posts?mode=\(mode)")
        record("\(mode)=\(page.items.count)")
      }
      let sources: [SourceItem] = try await reader.load("/v1/sources")
      var passed = 0
      for source in sources {
        var state = "unavailable"
        if source.enabled, source.failures == 0, source.last_success != nil,
          let id = source.sample_id
        {
          do {
            let sample: Post = try await reader.load("/v1/posts/\(id)")
            if sample.id == id && !sample.title.isEmpty
              && !sample.body.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty,
              sample.body != "订阅未提供摘要，请查看原文。",
              let url = URL(string: sample.link ?? sample.discussion_url ?? ""), url.host != nil,
              ["http", "https"].contains(url.scheme ?? "")
            {
              passed += 1
              state =
                ["full", "extracted"].contains(sample.content_kind ?? "") ? "full" : "summary"
            } else {
              state = "empty"
            }
          } catch { state = "detail-error" }
        }
        let key = SHA256.hash(data: Data(source.url.utf8)).prefix(8).map {
          String(format: "%02x", $0)
        }.joined()
        record(
          "key=\(key) last=\(source.last_success ?? 0) id=\(source.id) enabled=\(source.enabled) failures=\(source.failures) sample=\(state)"
        )
      }
      record("verified=\(passed)/\(sources.count)")
    } catch { record("failed \((error as NSError).code)") }
  }
}
