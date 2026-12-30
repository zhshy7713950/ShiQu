import SwiftUI

struct ReadingReport: Encodable {
  let post_id: Int
  let scene: String
  let active_ms: Int
  let progress: Int
  var generation = 0
  var shared = false

  func submit(_ id: UUID, reader: Reader) {
    Task {
      guard let body = try? JSONEncoder().encode(self) else { return }
      _ = try? await reader.data("/v1/reading-sessions/" + id.uuidString, method: "PUT", body: body)
    }
  }
}

struct ReadingVisit {
  var generation = 0
  private let id = UUID()
  private var started: ContinuousClock.Instant?
  private var elapsed: Duration = .zero
  private var progress = 0

  mutating func reached(_ percent: Int) {
    progress = max(progress, percent)
  }

  mutating func update(active: Bool, reader: Reader, postID: Int, scene: String) {
    if active {
      if started == nil { started = .now }
      return
    }
    guard let started else { return }
    elapsed += started.duration(to: .now)
    self.started = nil
    let parts = elapsed.components
    let ms = Int(parts.seconds * 1000 + parts.attoseconds / 1_000_000_000_000_000)
    guard ms >= 3000 else { return }
    ReadingReport(post_id: postID, scene: scene, active_ms: ms, progress: progress, generation: generation)
      .submit(id, reader: reader)
  }
}

struct ArticleShareSheet: UIViewControllerRepresentable {
  let url: URL
  let onShared: () -> Void

  func makeUIViewController(context: Context) -> UIActivityViewController {
    var activities: [UIActivity] = []
    #if DEBUG && targetEnvironment(simulator)
    if ProcessInfo.processInfo.environment["SHIQU_UI"] == "1" {
      activities.append(LocalShareReceiver())
    }
    #endif
    let sheet = UIActivityViewController(activityItems: [url], applicationActivities: activities)
    // UIKit also reports success for local actions (copy, open, save).
    let localReceivers = activities.compactMap { $0.activityType }
    sheet.completionWithItemsHandler = { activity, completed, _, error in
      guard completed, error == nil, let activity else { return }
      let sendTypes: Set<UIActivity.ActivityType> = [
        .airDrop, .mail, .message, .postToFacebook, .postToTwitter, .postToWeibo, .postToTencentWeibo
      ]
      if sendTypes.contains(activity) || localReceivers.contains(activity) {
        onShared()
      }
    }
    return sheet
  }

  func updateUIViewController(_ controller: UIActivityViewController, context: Context) {}
}

#if DEBUG && targetEnvironment(simulator)
private final class LocalShareReceiver: UIActivity {
  override class var activityCategory: UIActivity.Category { .share }
  override var activityType: UIActivity.ActivityType? { .init("local.shiqu.test.receiver") }
  override var activityTitle: String? { "本机测试接收" }
  override var activityImage: UIImage? { UIImage(systemName: "tray") }
  override func canPerform(withActivityItems items: [Any]) -> Bool { items.first is URL }
  override func perform() { activityDidFinish(true) }
}
#endif
