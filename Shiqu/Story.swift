import SafariServices
import SwiftUI

struct SafariSheet: UIViewControllerRepresentable {
  let url: URL

  func makeUIViewController(context: Context) -> SFSafariViewController {
    let config = SFSafariViewController.Configuration()
    config.entersReaderIfAvailable = false
    let vc = SFSafariViewController(url: url, configuration: config)
    vc.dismissButtonStyle = .close
    return vc
  }

  func updateUIViewController(_ uiViewController: SFSafariViewController, context: Context) {}
}

struct PresentedURL: Identifiable {
  let id = UUID()
  let url: URL
}

private let sourcePalette: [Color] = [
  Color(red: 0.19, green: 0.45, blue: 0.72),
  Color(red: 0.14, green: 0.56, blue: 0.46),
  Color(red: 0.76, green: 0.38, blue: 0.17),
  Color(red: 0.46, green: 0.34, blue: 0.72),
  Color(red: 0.72, green: 0.24, blue: 0.36),
  Color(red: 0.20, green: 0.54, blue: 0.64),
  Color(red: 0.55, green: 0.43, blue: 0.14),
  Color(red: 0.34, green: 0.42, blue: 0.52),
]

private func sourceMonogram(_ source: String) -> String {
  var cleaned = source.trimmingCharacters(in: .whitespacesAndNewlines)
  if cleaned.hasPrefix("样本 · ") {
    cleaned = String(cleaned.dropFirst("样本 · ".count))
  }
  guard let first = cleaned.first else { return "?" }
  return String(first).uppercased()
}

private func sourceColor(_ source: String) -> Color {
  var hash: UInt64 = 14695981039346656037
  for byte in source.utf8 {
    hash ^= UInt64(byte)
    hash &*= 1099511628211
  }
  return sourcePalette[Int(hash % UInt64(sourcePalette.count))]
}

struct Byline: View {
  let reader: Reader
  let post: Post
  @State private var loadedImage: UIImage?
  @State private var loadedPath: String?

  private var currentIcon: UIImage? {
    guard let path = post.source_icon else { return nil }
    if let cached = ImageCache.shared.cachedImage(reader: reader, path: path) {
      return cached
    }
    return loadedPath == path ? loadedImage : nil
  }

  var body: some View {
    HStack {
      Group {
        if let icon = currentIcon {
          Image(uiImage: icon)
            .resizable()
            .scaledToFill()
            .frame(width: 38, height: 38)
            .background(Color.white.opacity(0.92))
            .clipShape(Circle())
            .overlay(Circle().stroke(.primary.opacity(0.08), lineWidth: 0.5))
            .accessibilityIdentifier("source-logo-\(post.id)")
        } else {
          Text(sourceMonogram(post.source))
            .font(.subheadline.bold())
            .foregroundStyle(.white)
            .frame(width: 38, height: 38)
            .background(sourceColor(post.source), in: Circle())
        }
      }
      .task(id: post.source_icon) {
        guard let path = post.source_icon else { return }
        if let cached = ImageCache.shared.cachedImage(reader: reader, path: path) {
          loadedPath = path
          loadedImage = cached
          return
        }
        let img = await ImageCache.shared.load(reader: reader, path: path, negativeCacheSeconds: 60)
        if !Task.isCancelled {
          loadedPath = path
          loadedImage = img
        }
      }
      VStack(alignment: .leading, spacing: 3) {
        Text(post.author).font(.subheadline.bold())
        Text("\(post.source) · \(post.date.formatted(.relative(presentation:.numeric)))")
          .font(.caption).foregroundStyle(.secondary)
      }
      Spacer()
    }
  }
}

struct Cover: View {
  let reader: Reader
  let post: Post
  let height: CGFloat
  var fit = false
  var onMissing: (() -> Void)? = nil
  @State private var missing = false
  @State private var picture: UIImage?
  @State private var loadedPath: String?
  var body: some View {
    if let path = post.image {
      let currentPicture =
        ImageCache.shared.cachedImage(reader: reader, path: path)
        ?? (loadedPath == path ? picture : nil)
      Group {
        if let currentPicture {
          if fit {
            let aspect = currentPicture.size.width / max(currentPicture.size.height, 1)
            Color.clear
              .aspectRatio(aspect, contentMode: .fit)
              .frame(maxWidth: .infinity)
              .overlay {
                Image(uiImage: currentPicture)
                  .resizable()
                  .scaledToFit()
              }
              .contentShape(Rectangle())
              .accessibilityElement(children: .ignore)
              .accessibilityLabel("文章配图")
              .accessibilityIdentifier("cover")
          } else {
            Color.clear
              .frame(maxWidth: .infinity)
              .frame(height: height)
              .overlay {
                Image(uiImage: currentPicture)
                  .resizable()
                  .scaledToFill()
              }
              .clipped()
              .contentShape(Rectangle())
              .accessibilityElement(children: .ignore)
              .accessibilityLabel("文章配图")
              .accessibilityIdentifier("cover")
          }
        } else {
          Color.clear.frame(height: (loadedPath == path && missing) ? 0 : height)
        }
      }.task(id: path) {
        if let cached = ImageCache.shared.cachedImage(reader: reader, path: path) {
          loadedPath = path
          picture = cached
          missing = false
          return
        }
        let img = await ImageCache.shared.load(reader: reader, path: path)
        if !Task.isCancelled {
          loadedPath = path
          picture = img
          if img == nil {
            missing = true
            onMissing?()
          } else {
            missing = false
          }
        }
      }
    }
  }
}

struct BlockImage: View {
  let reader: Reader
  let path: String
  let alt: String
  @State private var picture: UIImage?
  @State private var loadedPath: String?
  @State private var missing = false

  var body: some View {
    let currentPicture =
      ImageCache.shared.cachedImage(reader: reader, path: path)
      ?? (loadedPath == path ? picture : nil)
    Group {
      if let currentPicture {
        let maxPx = max(
          currentPicture.size.width * currentPicture.scale,
          currentPicture.size.height * currentPicture.scale
        )
        if maxPx <= 16 {
          EmptyView()
        } else if maxPx <= 96 {
          Image(uiImage: currentPicture)
            .resizable()
            .scaledToFit()
            .frame(maxWidth: 28, maxHeight: 28)
            .accessibilityLabel(alt.isEmpty ? "图标" : alt)
        } else {
          Image(uiImage: currentPicture)
            .resizable()
            .scaledToFit()
            .clipShape(RoundedRectangle(cornerRadius: 12))
            .clipped()
            .accessibilityLabel(alt.isEmpty ? "正文配图" : alt)
        }
      } else if !(loadedPath == path && missing) {
        Color.clear.frame(height: 1)
      }
    }
    .task(id: path) {
      if let cached = ImageCache.shared.cachedImage(reader: reader, path: path) {
        loadedPath = path
        picture = cached
        missing = false
        return
      }
      let img = await ImageCache.shared.load(reader: reader, path: path)
      if !Task.isCancelled {
        loadedPath = path
        picture = img
        missing = img == nil
      }
    }
  }
}

struct Card: View {
  let reader: Reader
  @ObservedObject var store: LibraryStore
  let post: Post
  var feedMode: String = "latest"
  @State private var explain = false
  @State private var feedbackFailed = false
  @State private var visible = false
  @Environment(\.scenePhase) private var phase

  private var feedbackActions: some View {
    RecommendationActions(reader: reader, store: store, post: post, failed: $feedbackFailed)
  }
  @State private var shareURL: PresentedURL?
  @State private var showOriginalText = false
  @Environment(\.colorScheme) private var scheme
  @Environment(\.dynamicTypeSize) private var dynamicTypeSize

  private var displayTags: [String] {
    if let scoreTags = post.ai_score?.tags, !scoreTags.isEmpty {
      return Array(scoreTags.prefix(2))
    }
    return ["# " + post.topic]
  }

  var body: some View {
    let liked = store.isLiked(post)
    let saved = store.isSaved(post)
    let resolvedAI = store.resolvedAITitle(for: post)
    let hasAITitle = resolvedAI != nil
    let displayTitle: String = {
      if let ai = resolvedAI, !showOriginalText, !ai.translated_title.isEmpty {
        return ai.translated_title
      }
      return post.title
    }()
    let fallback = String(post.body.prefix(while: { !$0.isNewline }))
    let rawPreview = post.excerpt.flatMap { $0.isEmpty ? nil : $0 } ?? fallback
    let displayPreview: String = {
      if let sum = post.ai_summary, !showOriginalText {
        if sum.preserve_original == true, let orig = sum.short_post_original, !orig.isEmpty {
          return orig
        }
        if !sum.short_summary.isEmpty {
          return sum.short_summary
        }
      }
      if let ai = resolvedAI, !showOriginalText,
         let trExc = ai.translated_excerpt, !trExc.isEmpty {
        return trExc
      }
      return rawPreview
    }()
    VStack(alignment: .leading, spacing: 10) {
      NavigationLink {
        Detail(reader: reader, store: store, id: post.id, scene: feedMode, ranking: post.recommendation, allowEvent: post.event_cluster != nil)
      } label: {
        VStack(alignment: .leading, spacing: 12) {
          if dynamicTypeSize.isAccessibilitySize {
            VStack(alignment: .leading, spacing: 6) {
              Byline(reader: reader, post: post)
              HStack(spacing: 6) {
                ForEach(Array(displayTags.enumerated()), id: \.offset) { idx, tag in
                  Text(tag).font(.caption.bold())
                    .foregroundStyle(Theme.tagForeground(scheme))
                    .padding(.horizontal, 10).padding(.vertical, 6)
                    .background(Theme.tagBackground(scheme), in: Capsule())
                    .accessibilityIdentifier("card-tag-\(post.id)-\(idx)")
                }
              }
            }
          } else {
            HStack(spacing: 6) {
              Byline(reader: reader, post: post)
              ForEach(Array(displayTags.enumerated()), id: \.offset) { idx, tag in
                Text(tag).font(.caption.bold())
                  .foregroundStyle(Theme.tagForeground(scheme))
                  .padding(.horizontal, 9).padding(.vertical, 5)
                  .background(Theme.tagBackground(scheme), in: Capsule())
                  .lineLimit(1)
                  .accessibilityIdentifier("card-tag-\(post.id)-\(idx)")
              }
            }
          }
          HStack(alignment: .firstTextBaseline, spacing: 6) {
            if hasAITitle && !showOriginalText {
              Text("译")
                .font(.caption2.bold())
                .padding(.horizontal, 5)
                .padding(.vertical, 2)
                .background(Theme.brandYellow, in: RoundedRectangle(cornerRadius: 4))
                .foregroundStyle(.black)
                .accessibilityIdentifier("card-translated-badge-\(post.id)")
            }
            Text(displayTitle)
              .font(.headline)
              .lineSpacing(4)
              .multilineTextAlignment(.leading)
          }
          if !displayPreview.isEmpty && displayPreview != displayTitle && !displayTitle.hasPrefix(displayPreview) {
            Group {
              if let sum = post.ai_summary, !showOriginalText, !sum.basis_label.isEmpty {
                let prefix = sum.basis == "excerpt_only" ? "✦ 基于摘录 · " : (sum.basis == "short_post" ? "原帖 · " : "✦ AI 摘要 · ")
                let prefixColor = sum.basis == "excerpt_only" ? Theme.statusWarning : Theme.accentText(scheme)
                (Text(prefix).foregroundStyle(prefixColor).fontWeight(.medium) + Text(displayPreview).foregroundStyle(.secondary))
              } else {
                Text(displayPreview).foregroundStyle(.secondary)
              }
            }
            .font(.subheadline)
            .lineLimit(3)
            .lineSpacing(4)
            .multilineTextAlignment(.leading)
          }
          Cover(reader: reader, post: post, height: 184).clipShape(RoundedRectangle(cornerRadius: 13))
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .contentShape(Rectangle())
      }
      .buttonStyle(.plain)
      .accessibilityIdentifier("post-\(post.id)")

      if feedMode == "recommend", let cluster = post.event_cluster, cluster.member_count > 1 {
        NavigationLink {
          EventClusterView(reader: reader, store: store, initialCluster: cluster)
        } label: {
          HStack(spacing: 6) {
            Image(systemName: "square.stack.3d.up")
              .font(.caption)
            Text("同一事件 · \(cluster.member_count) 个来源")
              .font(.caption.weight(.semibold))
            Spacer()
            Text("查看不同观点 ›")
              .font(.caption)
          }
          .foregroundStyle(Theme.eventForeground(scheme))
          .padding(.horizontal, 12)
          .padding(.vertical, 9)
          .background(Theme.eventBackground(scheme), in: RoundedRectangle(cornerRadius: 11, style: .continuous))
        }
        .buttonStyle(.plain)
        .accessibilityIdentifier("card-event-\(post.id)")
      }

      HStack(spacing: feedMode == "recommend" ? 7 : 16) {
        Button {
          store.setLiked(post.id, value: !liked)
        } label: {
          HStack(spacing: 5) {
            Image(systemName: liked ? "heart.fill" : "heart")
            if !dynamicTypeSize.isAccessibilitySize { Text(liked ? "已喜欢" : "喜欢").font(.caption) }
          }
          .foregroundStyle(liked ? Color.red : Color.secondary)
        }
        .buttonStyle(.plain)
        .accessibilityLabel(liked ? "取消喜欢" : "喜欢")
        .accessibilityIdentifier("like-\(post.id)")

        if hasAITitle {
          Button {
            showOriginalText.toggle()
          } label: {
            Text(showOriginalText ? "看译文" : "看原文")
              .font(.caption)
              .foregroundStyle(Theme.accentText(scheme))
          }
          .buttonStyle(.plain)
          .accessibilityIdentifier("card-original-toggle-\(post.id)")
        }

        if resolvedAI?.is_stale == true {
          Text("已更新")
            .font(.caption2)
            .foregroundStyle(.orange)
        }

        if let replies = post.reply_count {
          HStack(spacing: 4) {
            Image(systemName: "bubble.left")
            Text("\(replies)").font(.caption)
          }
          .foregroundStyle(.secondary)
          .accessibilityIdentifier("replies-\(post.id)")
        } else if post.post_kind == "discussion" {
          Text("讨论").font(.caption).foregroundStyle(.secondary)
        }

        Spacer(minLength: 0)
        if feedMode == "recommend", let note = post.recommendation {
          Button(note.reason) { explain = true }
            .font(.caption).foregroundStyle(.secondary).lineLimit(1)
            .accessibilityIdentifier("card-recommend-reason-\(post.id)")
            .sheet(isPresented: $explain) { RankingSheet(reader: reader, store: store, post: post, note: note) }
          Menu { feedbackActions } label: {
            Image(systemName: "ellipsis").frame(minWidth: 28, minHeight: 36)
          }.accessibilityLabel("更多").accessibilityIdentifier("more-\(post.id)")
        }

        Button {
          store.setSaved(post.id, value: !saved)
        } label: {
          Image(systemName: saved ? "bookmark.fill" : "bookmark")
            .foregroundStyle(saved ? Color.orange : Color.secondary)
            .frame(minWidth: 44, minHeight: 36)
        }
        .buttonStyle(.plain)
        .accessibilityLabel(saved ? "取消收藏" : "收藏文章")
        .accessibilityIdentifier("save-\(post.id)")
      }
      .font(.subheadline)
      .padding(.top, 2)
    }
    .padding(16)
    .onGeometryChange(for: Bool.self) { proxy in
      guard let bounds = proxy.bounds(of: .scrollView) else { return false }
      let frame = CGRect(origin: .zero, size: proxy.size)
      return frame.intersection(bounds).height > min(frame.height, bounds.height) * 0.5
    } action: { visible = $0 }
    .task(id: visible && phase == .active) {
      guard visible, phase == .active, feedMode == "recommend", post.recommendation != nil else { return }
      do {
        try await Task.sleep(for: .seconds(1))
        _ = try await reader.data("/v1/recommendations/seen/\(post.id)", method: "POST")
      } catch { /* Best effort only. Never queue offline impressions. */ }
    }
    .alert("推荐反馈未保存", isPresented: $feedbackFailed) { Button("知道了") {} }
    .contextMenu {
      if feedMode == "recommend" { feedbackActions }
      Button("复制标题", systemImage: "doc.on.doc") { UIPasteboard.general.string = post.title }
      if let raw = post.link ?? post.discussion_url, let url = URL(string: raw),
         ["http", "https"].contains(url.scheme?.lowercased() ?? "") {
        Button("分享原文", systemImage: "square.and.arrow.up") {
          shareURL = PresentedURL(url: url)
        }
      }
    }
    .sheet(item: $shareURL) { item in
      ArticleShareSheet(url: item.url) {
        ReadingReport(post_id: post.id, scene: feedMode, active_ms: 0, progress: 0, shared: true)
          .submit(item.id, reader: reader)
      }
      .presentationDetents([.medium, .large])
      .presentationDragIndicator(.visible)
    }
    .background(
      Color(uiColor: .secondarySystemGroupedBackground), in: RoundedRectangle(cornerRadius: 20))
  }
}

private enum SwipeBackState: Equatable {
  case idle
  case rejected
  case dragging(CGFloat)

  var offset: CGFloat {
    if case .dragging(let x) = self { return x }
    return 0
  }
}

struct Detail: View {
  let reader: Reader
  @ObservedObject var store: LibraryStore
  let id: Int
  let scene: String
  private var exploring: Bool { scene == "explore" }
  var ranking: Recommendation? = nil
  var allowEvent = true
  @State private var explain = false
  @AppStorage("shiqu.reading_mode") private var readingMode = "chinese"
  @State private var story: Post?
  @State private var failed = false
  @State private var failureReason = ""
  @State private var offlineCached = false
  @State private var markedRead = false
  @Environment(\.scenePhase) private var scenePhase
  @State private var visit = ReadingVisit()
  @State private var openedURL: PresentedURL?
  @State private var coverFailed = false
  @State private var aiTitle: AITitleResult?
  @State private var aiSummary: AISummaryResult?
  @State private var aiFull: AIFullTranslationResult?
  @State private var aiScore: AIScoreResult?
  @State private var scoreExpanded = false
  @State private var scoringBusy = false
  @State private var scoreError = ""
  @State private var commentsData: PostCommentsResponse?
  @State private var commentsBusy = false
  @State private var commentsError = ""
  @State private var expandedCommentOriginals: Set<String> = []
  @State private var translatingTitle = false
  @State private var translateError = ""
  @State private var translatingFull = false
  @State private var fullError = ""
  @State private var fullProgressDone = 0
  @State private var fullProgressTotal = 0
  @State private var fullTranslateTask: Task<Void, Never>?
  @State private var summarizing = false
  @State private var summaryError = ""
  @State private var summaryExpanded = true
  @State private var showingFeedback = false
  @State private var feedbackTarget = "summary"
  @State private var restoredScroll = false
  @GestureState private var swipeBack: SwipeBackState = .idle
  @State private var dismissedOffset: CGFloat? = nil
  @Environment(\.colorScheme) private var scheme
  @Environment(\.dismiss) private var dismiss
  @Environment(\.openURL) private var openExternalURL

  private var readingActive: Bool {
    story != nil && !offlineCached && scenePhase == .active && openedURL == nil && !showingFeedback && !explain
  }

  private var swipeBackGesture: some Gesture {
    DragGesture(minimumDistance: 20, coordinateSpace: .global)
      .updating($swipeBack) { value, state, _ in
        let dx = value.translation.width
        let dy = value.translation.height
        switch state {
        case .idle:
          if dx > 0 && dx > abs(dy) * 1.5 {
            state = .dragging(dx)
          } else {
            state = .rejected
          }
        case .dragging:
          state = .dragging(max(0, dx))
        case .rejected:
          break
        }
      }
      .onEnded { value in
        let dx = value.translation.width
        let dy = value.translation.height
        if dx > 0 && dx > abs(dy) * 1.4 && (dx > 80 || value.predictedEndTranslation.width > 160) {
          dismissedOffset = max(0, dx)
          dismiss()
        }
      }
  }

  private var effectiveAITitle: AITitleResult? {
    aiTitle ?? store.knownAITitles[id]
  }

  func fetch() async {
    failed = false
    failureReason = ""
    coverFailed = false
    offlineCached = false
    do {
      let query = exploring ? "?explore=true" : ""
      let loaded: Post = try await reader.load("/v1/posts/\(id)" + query)
      try Task.checkCancellation()
      visit.generation = loaded.generation ?? 0
      story = loaded
      let resolved = loaded.ai_title ?? store.knownAITitles[id]
      aiTitle = resolved
      if let fresh = loaded.ai_title {
        store.recordAITitle(id, fresh)
      }
      aiSummary = loaded.ai_summary
      aiFull = loaded.ai_full_translation
      aiScore = loaded.ai_score
      translateError = ""
      fullError = ""
      summaryError = ""
      scoreError = ""
      store.ingest([loaded])
      FeedCache.saveDetail(loaded, server: reader.base.absoluteString, token: reader.token)
      if !markedRead {
        let ok = await store.markRead(id)
        if ok { markedRead = true }
      }
      Task { await loadComments(refresh: false) }
      if loaded.ai_full_translation?.status != "ready" {
        await attachActiveFullTranslateIfNeeded()
      }
    } catch {
      if !exploring, let cached = FeedCache.loadDetail(id: id, server: reader.base.absoluteString, token: reader.token) {
        story = cached
        aiTitle = cached.ai_title ?? store.knownAITitles[id]
        aiSummary = cached.ai_summary
        aiFull = cached.ai_full_translation
        aiScore = cached.ai_score
        offlineCached = true
      } else {
        failed = true
        failureReason = Session.describeNetworkError(error)
      }
    }
  }

  private func isHTTP(_ raw: String?) -> URL? {
    guard let raw, let url = URL(string: raw),
      let s = url.scheme?.lowercased(), s == "http" || s == "https"
    else { return nil }
    return url
  }

  private func openInApp(_ raw: String) {
    if let url = isHTTP(raw) {
      openedURL = PresentedURL(url: url)
    }
  }

  private func translateTitle(force: Bool = false) async {
    guard !translatingTitle else { return }
    translatingTitle = true
    translateError = ""
    defer { translatingTitle = false }
    do {
      let body = try JSONSerialization.data(withJSONObject: ["force": force, "target_lang": "zh-Hans"])
      let res: AITitleResult = try await reader.load("/v1/posts/\(id)/ai/title-translate", method: "POST", body: body)
      aiTitle = res
      store.recordAITitle(id, res)
      refreshDetailCache()
    } catch {
      translateError = Session.describeNetworkError(error)
    }
  }

  private func attachActiveFullTranslateIfNeeded() async {
    guard !translatingFull else { return }
    guard let resp: AIFullTranslateStatusResponse = try? await reader.load("/v1/posts/\(id)/ai/full-translate"),
          let job = resp.job,
          job.status == "queued" || job.status == "running"
    else { return }
    if let res = resp.result {
      aiFull = res
      refreshDetailCache()
    }
    fullProgressDone = max(resp.result?.completed_segments ?? 0, job.completed_segments)
    fullProgressTotal = job.total_segments > 0 ? job.total_segments : (resp.result?.total_segments ?? 0)
    translatingFull = true
    fullError = ""
    startFullTranslatePolling(jobID: job.id, previousResultID: nil)
  }

  private func startFullTranslatePolling(jobID: Int, previousResultID: Int?) {
    fullTranslateTask?.cancel()
    fullTranslateTask = Task { @MainActor in
      defer {
        fullTranslateTask = nil
        if translatingFull {
          translatingFull = false
        }
      }
      for _ in 0..<600 {
        if Task.isCancelled { break }
        try? await Task.sleep(nanoseconds: 300_000_000)
        if Task.isCancelled { break }
        guard let status: AIFullTranslateStatusResponse = try? await reader.load("/v1/posts/\(id)/ai/full-translate") else {
          continue
        }
        if let res = status.result, previousResultID == nil || res.id != previousResultID {
          withAnimation(.easeInOut(duration: 0.2)) {
            aiFull = res
          }
          refreshDetailCache()
          fullProgressDone = max(fullProgressDone, res.completed_segments)
          if res.total_segments > 0 { fullProgressTotal = res.total_segments }
        }
        if let job = status.job, job.id == jobID {
          fullProgressDone = max(fullProgressDone, job.completed_segments)
          if job.total_segments > 0 { fullProgressTotal = job.total_segments }
          if job.status == "succeeded" {
            fullError = ""
            translatingFull = false
            break
          } else if job.status == "failed" || job.status == "pending_reconcile" || job.status == "cancelled" {
            let jobMsg = job.error_message.flatMap { $0.isEmpty ? nil : $0 }
            let resMsg = (previousResultID == nil || status.result?.id != previousResultID)
              ? status.result?.error_message.flatMap { $0.isEmpty ? nil : $0 }
              : nil
            fullError = jobMsg ?? resMsg ?? "部分段落翻译中断，可继续翻译"
            translatingFull = false
            break
          }
        } else if status.job == nil, let res = status.result, res.status == "ready",
                  previousResultID == nil || res.id != previousResultID {
          fullError = ""
          translatingFull = false
          break
        }
      }
    }
  }

  private func runFullTranslate(force: Bool = false) async {
    readingMode = "bilingual"
    guard !translatingFull else { return }
    translatingFull = true
    fullError = ""
    let previousResultID = aiFull?.id
    do {
      let body = try JSONSerialization.data(withJSONObject: ["force": force, "target_lang": "zh-Hans", "async_mode": true])
      let resp: AIFullTranslateStatusResponse = try await reader.load("/v1/posts/\(id)/ai/full-translate", method: "POST", body: body)
      guard let job = resp.job else {
        if let res = resp.result {
          aiFull = res
          refreshDetailCache()
        }
        translatingFull = false
        return
      }
      if let res = resp.result, !force || res.id != previousResultID {
        aiFull = res
        refreshDetailCache()
      }
      fullProgressDone = max(force ? 0 : (resp.result?.completed_segments ?? 0), job.completed_segments)
      fullProgressTotal = job.total_segments > 0 ? job.total_segments : (resp.result?.total_segments ?? 0)
      startFullTranslatePolling(jobID: job.id, previousResultID: force ? previousResultID : nil)
    } catch {
      fullError = Session.describeNetworkError(error)
      translatingFull = false
    }
  }

  private func runSummary(force: Bool = false) async {
    guard !summarizing else { return }
    summarizing = true
    summaryError = ""
    defer { summarizing = false }
    do {
      let body = try JSONSerialization.data(withJSONObject: ["force": force, "target_lang": "zh-Hans"])
      let res: AISummaryResult = try await reader.load("/v1/posts/\(id)/ai/summary", method: "POST", body: body)
      aiSummary = res
      refreshDetailCache()
    } catch {
      summaryError = Session.describeNetworkError(error)
    }
  }

  private func refreshDetailCache() {
    guard let p = story else { return }
    let updated = Post(
      id: p.id, title: p.title, body: p.body, author: p.author, source: p.source, topic: p.topic,
      published: p.published, collected: p.collected, image: p.image, link: p.link,
      source_icon: p.source_icon, excerpt: p.excerpt, content_kind: p.content_kind,
      content_note: p.content_note, blocks: p.blocks, discussions: p.discussions,
      read_at: p.read_at, liked: p.liked, saved: p.saved, saved_at: p.saved_at,
      folder_id: p.folder_id, post_kind: p.post_kind, discussion_url: p.discussion_url,
      reply_count: p.reply_count, score: p.score,
      ai_title: effectiveAITitle, ai_summary: aiSummary, ai_full_translation: aiFull,
      ai_score: aiScore, event_cluster: p.event_cluster
    )
    FeedCache.saveDetail(updated, server: reader.base.absoluteString, token: reader.token)
  }

  private func runScore(force: Bool = false) async {
    guard !scoringBusy else { return }
    scoringBusy = true
    scoreError = ""
    defer { scoringBusy = false }
    do {
      let body = try JSONSerialization.data(withJSONObject: ["force": force])
      let res: AIScoreResult = try await reader.load("/v1/posts/\(id)/ai/score", method: "POST", body: body)
      aiScore = res
      scoreExpanded = true
      refreshDetailCache()
    } catch {
      scoreError = Session.describeNetworkError(error)
    }
  }

  private func loadComments(refresh: Bool) async {
    if refresh {
      commentsBusy = true
      commentsError = ""
    }
    defer { if refresh { commentsBusy = false } }
    do {
      let path = refresh ? "/v1/posts/\(id)/comments/refresh" : "/v1/posts/\(id)/comments"
      let method = refresh ? "POST" : "GET"
      let loaded: PostCommentsResponse = try await reader.load(path, method: method)
      commentsData = loaded
    } catch {
      if refresh { commentsError = Session.describeNetworkError(error) }
    }
  }

  private func translateComments() async {
    guard !commentsBusy else { return }
    commentsBusy = true
    commentsError = ""
    defer { commentsBusy = false }
    do {
      let body = try JSONSerialization.data(withJSONObject: ["force": false])
      _ = try await reader.data("/v1/posts/\(id)/ai/comments-translate", method: "POST", body: body)
      await loadComments(refresh: false)
    } catch {
      commentsError = Session.describeNetworkError(error)
    }
  }

  private func generateDiscussionOverview() async {
    guard !commentsBusy else { return }
    commentsBusy = true
    commentsError = ""
    defer { commentsBusy = false }
    do {
      let body = try JSONSerialization.data(withJSONObject: ["force": false])
      let ov: DiscussionOverviewResult = try await reader.load("/v1/posts/\(id)/ai/discussion-overview", method: "POST", body: body)
      if let cur = commentsData {
        commentsData = PostCommentsResponse(
          post_id: cur.post_id, status: cur.status, policy: cur.policy,
          policy_note: cur.policy_note, can_ai: cur.can_ai, ai_enabled: cur.ai_enabled,
          source_platform: cur.source_platform, source_name: cur.source_name,
          discussion_url: cur.discussion_url, signal_mode: cur.signal_mode,
          reliable_likes: cur.reliable_likes, total_sampled: cur.total_sampled,
          displayed_count: cur.displayed_count, error_message: cur.error_message,
          comments: cur.comments, overview: ov
        )
      }
    } catch {
      commentsError = Session.describeNetworkError(error)
    }
  }

  private func summaryLabel(_ post: Post) -> String {
    if post.post_kind == "discussion" { return "社区讨论" }
    switch post.content_kind {
    case "full": return "订阅全文"
    case "extracted": return "已补全正文"
    default:
      if let note = post.content_note, !note.isEmpty { return note }
      return "仅展示摘录"
    }
  }

  private func formatTimestamp(_ ts: Int) -> String {
    Date(timeIntervalSince1970: Double(ts)).formatted(.dateTime.month().day().hour().minute())
  }

  private func pointBadge(_ kind: String?) -> String {
    switch kind {
    case "opinion": return "观点"
    case "speculation": return "推测"
    default: return "事实"
    }
  }

  private var translatedByBlock: [Int: String] {
    var map: [Int: String] = [:]
    for seg in aiFull?.segments ?? [] {
      map[seg.block_index] = seg.translated
    }
    return map
  }

  private func effectiveBlocks(for post: Post) -> [ContentBlock] {
    if let blocks = post.blocks, !blocks.isEmpty {
      return blocks
    }
    let parts = post.body.components(separatedBy: "\n\n").map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }.filter { !$0.isEmpty }
    if parts.isEmpty {
      return [ContentBlock(type: "paragraph", text: post.body, level: nil, url: nil, alt: nil, language: nil, links: nil)]
    }
    return parts.map { ContentBlock(type: "paragraph", text: $0, level: nil, url: nil, alt: nil, language: nil, links: nil) }
  }

  var body: some View {
    let showCover = story?.image != nil && !coverFailed
    let horizontalOffset = dismissedOffset ?? swipeBack.offset
    ZStack(alignment: .topLeading) {
      Theme.readerPaper(scheme).ignoresSafeArea()
      GeometryReader { geo in
        ScrollViewReader { scrollProxy in
          ScrollView {
            if let post = story {
              let segMap = translatedByBlock
              let blocks = effectiveBlocks(for: post)
              VStack(alignment: .leading, spacing: 0) {
            Color.clear.frame(height: 0).id("start")
            if showCover {
              Cover(reader: reader, post: post, height: 350, fit: true) { coverFailed = true }
            } else {
              Text("拾趣").font(.title2.bold()).frame(maxWidth: .infinity, alignment: .trailing)
                .padding(22)
            }
            VStack(alignment: .leading, spacing: 18) {
              if !offlineCached, let percent = post.progress, percent > 0 {
                Button("已读 \(percent)% · 从头重读") {
                  Task {
                    do {
                      let data = try JSONSerialization.data(withJSONObject: [
                        "generation": visit.generation, "reread": true] as [String: Any])
                      _ = try await reader.data("/v1/posts/\(id)/state", method: "PUT", body: data)
                      visit = ReadingVisit(generation: visit.generation + 1)
                      visit.update(active: readingActive, reader: reader, postID: id, scene: scene)
                      story?.progress = 0
                      scrollProxy.scrollTo("start", anchor: .top)
                    } catch { store.errorMessage = "重读未同步，请联网刷新" }
                  }
                }.font(.footnote)
              }
              if offlineCached {
                Label("离线显示已缓存正文与 AI 结果", systemImage: "wifi.slash")
                  .font(.caption.bold())
                  .foregroundStyle(.orange)
                  .padding(.horizontal, 10)
                  .padding(.vertical, 6)
                  .background(Color.orange.opacity(0.12), in: RoundedRectangle(cornerRadius: 8))
                  .accessibilityIdentifier("detail-offline-banner")
              }
              let kicker = post.post_kind == "discussion" ? "DISCUSSION" : (post.image == nil ? "READING" : "STORY")
              Text("━━   \(post.topic)   /   \(kicker)")
                .font(.footnote.bold()).foregroundStyle(Theme.accentText(scheme))

              if let translated = effectiveAITitle, !translated.translated_title.isEmpty {
                if readingMode == "original" {
                  Text(post.title)
                    .font(.system(.title, design: .serif, weight: .bold))
                    .lineSpacing(6)
                    .accessibilityIdentifier("detail-original-title")
                } else {
                  VStack(alignment: .leading, spacing: 6) {
                    if readingMode == "bilingual" {
                      Text(translated.original_title.isEmpty ? post.title : translated.original_title)
                        .font(.system(.title3, design: .serif))
                        .foregroundStyle(Theme.readerOriginalText(scheme))
                        .lineSpacing(4)
                        .accessibilityIdentifier("ai-original-title")
                    }
                    HStack(alignment: .firstTextBaseline, spacing: 8) {
                      Text("译")
                        .font(.caption.bold())
                        .padding(.horizontal, 6)
                        .padding(.vertical, 2)
                        .background(Theme.brandYellow, in: RoundedRectangle(cornerRadius: 5))
                        .foregroundStyle(.black)
                      Text(translated.translated_title)
                        .font(.system(.title, design: .serif, weight: .bold))
                        .lineSpacing(6)
                        .accessibilityIdentifier("ai-translated-title")
                    }
                    HStack(spacing: 8) {
                      Text("AI 来源：\(translated.provider_name) · \(translated.model_id) · \((translated.input_tokens ?? 0) + (translated.output_tokens ?? 0)) Tokens")
                        .font(.caption2)
                        .foregroundStyle(.secondary)
                        .accessibilityIdentifier("ai-title-meta")
                      if translated.is_stale == true && post.source_allows_ai != false {
                        Button("重新翻译") { Task { await translateTitle(force: true) } }
                          .font(.caption2.bold())
                          .foregroundStyle(.orange)
                      }
                    }
                  }
                }
              } else {
                Text(post.title)
                  .font(.system(.title, design: .serif, weight: .bold))
                  .lineSpacing(6)
                  .accessibilityIdentifier("detail-original-title")
                if post.source_allows_ai == false {
                  Text("来源未开放文章 AI 处理，无法生成标题译文。")
                    .font(.caption)
                    .foregroundStyle(.secondary)
                } else {
                  HStack(spacing: 10) {
                    Button {
                      Task { await translateTitle(force: false) }
                    } label: {
                      Label(translatingTitle ? "翻译中…" : "翻译标题", systemImage: "sparkles")
                        .font(.caption.bold())
                        .foregroundStyle(Theme.accentText(scheme))
                        .padding(.horizontal, 12)
                        .padding(.vertical, 6)
                        .background(Color.primary.opacity(0.06), in: Capsule())
                    }
                    .buttonStyle(.plain)
                    .disabled(translatingTitle)
                    .accessibilityIdentifier("translate-title-button")
                    if !translateError.isEmpty {
                      Text(translateError)
                        .font(.caption)
                        .foregroundStyle(Theme.statusWarning)
                        .accessibilityIdentifier("translate-title-error")
                    }
                  }
                }
              }

              Byline(reader: reader, post: post)
                .padding(.bottom, 12)
                .overlay(alignment: .bottom) {
                  Rectangle().fill(Theme.readerDivider(scheme)).frame(height: 1)
                }

              if let note = ranking {
                Button("推荐依据 · " + note.reason) { explain = true }
                  .font(.footnote).foregroundStyle(Theme.accentText(scheme))
                  .accessibilityIdentifier("detail-reason")
                  .sheet(isPresented: $explain) {
                    RankingSheet(reader: reader, store: store, post: post, note: note)
                  }
              }

              // Mode segmented control matching prototype/tour-v4.png
              HStack(spacing: 5) {
                modeChip("chinese", label: "中文")
                modeChip("original", label: "原文")
                modeChip("bilingual", label: "双语对照")
              }
              .padding(4)
              .background(Color.primary.opacity(0.06), in: RoundedRectangle(cornerRadius: 15, style: .continuous))

              // AI dual-layer summary collapsible card
              summarySection(post)

              // On-demand full-text translation controls
              HStack(spacing: 10) {
                if translatingFull {
                  HStack(spacing: 6) {
                    ProgressView().controlSize(.mini)
                    Text(fullProgressTotal > 0 ? "分段翻译中（已完成 \(fullProgressDone)/\(fullProgressTotal) 段）…" : "分段翻译中…")
                      .font(.caption.bold())
                      .foregroundStyle(Theme.accentText(scheme))
                  }
                  .padding(.horizontal, 12)
                  .padding(.vertical, 8)
                  .background(Theme.tagBackground(scheme), in: Capsule())
                  .accessibilityIdentifier("full-translate-progress")
                } else if let ft = aiFull {
                  if ft.can_resume == true {
                    Button {
                      Task { await runFullTranslate(force: false) }
                    } label: {
                      Label(
                        "继续翻译（已完成 \(ft.completed_segments)/\(ft.total_segments) 段）",
                        systemImage: "arrow.clockwise"
                      )
                      .font(.caption.bold())
                      .foregroundStyle(Theme.aiTrayPrimary(scheme))
                      .padding(.horizontal, 12)
                      .padding(.vertical, 8)
                      .background(Theme.aiTrayBackground(scheme), in: Capsule())
                    }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier("resume-full-translate-button")
                  } else if ft.is_stale == true {
                    Button {
                      Task { await runFullTranslate(force: true) }
                    } label: {
                      Text("原文已更新 · 重新翻译全文")
                        .font(.caption.bold())
                        .foregroundStyle(Theme.statusWarning)
                        .padding(.horizontal, 12)
                        .padding(.vertical, 7)
                        .background(Theme.statusWarning.opacity(0.14), in: Capsule())
                    }
                    .buttonStyle(.plain)
                  } else {
                    Text("全文已译 \(ft.completed_segments)/\(ft.total_segments) 段 · \(ft.model_id)")
                      .font(.caption)
                      .foregroundStyle(.secondary)
                      .accessibilityIdentifier("full-translate-status")
                  }
                } else {
                  Button {
                    Task { await runFullTranslate(force: false) }
                  } label: {
                    Label("翻译全文", systemImage: "text.bubble")
                      .font(.caption.bold())
                      .foregroundStyle(.primary)
                      .padding(.horizontal, 12)
                      .padding(.vertical, 8)
                      .background(Color.primary.opacity(0.06), in: Capsule())
                  }
                  .buttonStyle(.plain)
                  .accessibilityIdentifier("translate-full-button")
                }

                Spacer()

                Button {
                  feedbackTarget = aiSummary != nil ? "summary" : (aiFull != nil ? "full_translate" : "title_translate")
                  showingFeedback = true
                } label: {
                  Label("反馈错误", systemImage: "exclamationmark.bubble")
                    .font(.caption.bold())
                    .foregroundStyle(Theme.readerOriginalText(scheme))
                    .padding(.horizontal, 10)
                    .padding(.vertical, 7)
                    .background(Color.primary.opacity(0.05), in: Capsule())
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("ai-feedback-button")
              }

              if !fullError.isEmpty {
                Text(fullError)
                  .font(.caption)
                  .foregroundStyle(Theme.statusWarning)
                  .accessibilityIdentifier("full-translate-error")
              }

              let articleURL = isHTTP(post.link)
              let discussionURL = isHTTP(post.discussion_url)
              if articleURL != nil || discussionURL != nil {
                VStack(alignment: .leading, spacing: 8) {
                  Text(summaryLabel(post)).font(.subheadline).foregroundStyle(.secondary)
                    .accessibilityIdentifier("content-status")
                  HStack(spacing: 16) {
                    if post.post_kind != "discussion", let url = articleURL {
                      Button("查看原文") { openInApp(url.absoluteString) }
                        .fontWeight(.bold)
                        .foregroundStyle(Theme.accentText(scheme))
                        .accessibilityIdentifier("open-original")
                    }
                    if let dURL = discussionURL {
                      Button("查看原讨论") { openInApp(dURL.absoluteString) }
                        .fontWeight(.bold)
                        .foregroundStyle(Theme.accentText(scheme))
                        .accessibilityIdentifier("open-discussion")
                    }
                    Spacer()
                  }
                  if let ext = (post.post_kind == "discussion" ? discussionURL : articleURL) ?? discussionURL ?? articleURL {
                    Button("在外部浏览器打开") { openExternalURL(ext) }
                      .font(.caption)
                      .foregroundStyle(.secondary)
                  }
                }
              }

              Rectangle().fill(Theme.readerDivider(scheme)).frame(height: 1)

              VStack(alignment: .leading, spacing: 14) {
                ForEach(Array(blocks.enumerated()), id: \.offset) { idx, block in
                  renderBlock(block, index: idx, translated: segMap[idx])
                    .id("block-\(idx)")
                }
              }
              .onGeometryChange(for: Int.self) { proxy in
                let frame = proxy.frame(in: .named("articleViewport"))
                guard frame.height > 0 else { return 0 }
                return Int(100 * min(1, max(0, (geo.size.height - frame.minY) / frame.height)))
              } action: { percent in
                if readingActive {
                  visit.reached(percent)
                }
              }
              .id("article-body")
              .accessibilityIdentifier("body")

              // Score & recommendation rationale collapsible card (aligned with prototype/Shiqu-v4.html: below body, above comments)
              scoreSection(post)

              // Event cluster entry when part of a multi-source group (Card 43)
              if scene != "recommend" || allowEvent, let cluster = post.event_cluster, cluster.member_count > 1 {
                NavigationLink {
                  EventClusterView(reader: reader, store: store, initialCluster: cluster)
                } label: {
                  HStack(spacing: 6) {
                    Image(systemName: "square.stack.3d.up").font(.caption)
                    Text("同一事件 · \(cluster.member_count) 个来源").font(.caption.weight(.semibold))
                    Spacer()
                    Text("查看不同观点 ›").font(.caption)
                  }
                  .foregroundStyle(Theme.eventForeground(scheme))
                  .padding(.horizontal, 12)
                  .padding(.vertical, 10)
                  .background(Theme.eventBackground(scheme), in: RoundedRectangle(cornerRadius: 11, style: .continuous))
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("detail-event-link")
              }

              // Authorized representative comments & dissent-preserving discussion overview (Cards 41 & 42)
              commentsSection(post)

              if let discussions = post.discussions,
                discussions.count > 1 || discussions.contains(where: { $0.kind == "discussion" })
              {
                VStack(alignment: .leading, spacing: 10) {
                  Divider().padding(.top, 8)
                  Text("来源与讨论")
                    .font(.system(.headline, design: .serif, weight: .bold))
                  ForEach(Array(discussions.enumerated()), id: \.offset) { _, entry in
                    Button {
                      openInApp(entry.url)
                    } label: {
                      HStack {
                        Image(systemName: entry.kind == "discussion" ? "bubble.left.and.bubble.right" : "link")
                          .foregroundStyle(Theme.accentText(scheme))
                        Text(entry.kind == "discussion" ? "\(entry.source) · 原讨论" : "\(entry.source) · 收录")
                          .foregroundStyle(.primary)
                        if let rc = entry.reply_count {
                          Text("\(rc) 回复").font(.caption).foregroundStyle(.secondary)
                        }
                        Spacer()
                        Image(systemName: "chevron.right").font(.caption).foregroundStyle(.secondary)
                      }
                      .padding(12)
                      .background(.primary.opacity(0.06), in: RoundedRectangle(cornerRadius: 12))
                    }
                    .accessibilityIdentifier("discussion-\(entry.source)")
                  }
                }
              }
            }
            .padding(24)
            .padding(.bottom, 20)
          }
          .frame(width: geo.size.width, alignment: .leading)
          .onAppear {
            if !restoredScroll {
              if let percent = post.progress, percent > 0, !offlineCached {
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.15) {
                  scrollProxy.scrollTo("article-body", anchor: UnitPoint(x: 0.5, y: CGFloat(percent) / 100))
                  restoredScroll = true
                }
              } else {
                restoredScroll = true
              }
            }
          }
        } else if failed {
          VStack(spacing: 12) {
            Image(systemName: "wifi.exclamationmark").font(.largeTitle).foregroundStyle(.secondary)
            Text("暂无法加载正文").font(.headline)
            Text("未缓存或 \(failureReason)").font(.footnote).foregroundStyle(.secondary)
              .multilineTextAlignment(.center)
            Button("重试") { Task { await fetch() } }
              .buttonStyle(.borderedProminent)
              .tint(Theme.brandYellow)
              .foregroundStyle(.black)
              .accessibilityIdentifier("detail-retry")
          }
          .frame(width: geo.size.width)
          .padding(48)
          .padding(.top, 60)
        } else {
          ProgressView()
            .frame(width: geo.size.width)
            .padding(.vertical, 80)
        }
          }
          .coordinateSpace(name: "articleViewport")
          .frame(width: geo.size.width, height: geo.size.height)
        }
      }
      .ignoresSafeArea(edges: showCover ? .top : [])
      Button {
        dismiss()
      } label: {
        Image(systemName: "chevron.left").font(.headline).foregroundStyle(.primary)
          .frame(width: 44, height: 44)
          .background(.regularMaterial, in: Circle())
      }.accessibilityLabel("返回").padding(16)
    }
    .safeAreaInset(edge: .bottom) {
      if let post = story {
        let liked = store.isLiked(post)
        let saved = store.isSaved(post)
        VStack(spacing: 0) {
          StateErrorBar(store: store)
          Divider()
          HStack(spacing: 12) {
            Button {
              store.setLiked(post.id, value: !liked)
            } label: {
              Label(liked ? "已喜欢" : "喜欢", systemImage: liked ? "heart.fill" : "heart")
                .foregroundStyle(liked ? Color.red : Color.primary)
                .lineLimit(1)
                .minimumScaleFactor(0.75)
                .frame(minHeight: 44)
            }
            .accessibilityIdentifier("detail-like")

            Spacer(minLength: 4)

            if let replies = post.reply_count {
              if let dURL = isHTTP(post.discussion_url) {
                Button {
                  openInApp(dURL.absoluteString)
                } label: {
                  Label("\(replies) 条讨论", systemImage: "bubble.left")
                    .foregroundStyle(.secondary)
                    .lineLimit(1)
                    .minimumScaleFactor(0.75)
                    .frame(minHeight: 44)
                }
              } else {
                Label("\(replies) 条讨论", systemImage: "bubble.left")
                  .foregroundStyle(.secondary)
                  .font(.subheadline)
                  .lineLimit(1)
                  .minimumScaleFactor(0.75)
              }
            }

            Spacer(minLength: 4)

            Button {
              store.setSaved(post.id, value: !saved)
            } label: {
              Label(saved ? "已收藏" : "收藏文章", systemImage: saved ? "bookmark.fill" : "bookmark")
                .foregroundStyle(saved ? Color.orange : Color.primary)
                .lineLimit(1)
                .minimumScaleFactor(0.75)
                .frame(minHeight: 44)
            }
            .accessibilityIdentifier("detail-save")
          }
          .font(.subheadline.weight(.medium))
          .padding(.horizontal, 24)
          .padding(.vertical, 6)
        }
        .background(.regularMaterial)
      }
    }
    .offset(x: horizontalOffset)
    .shadow(color: .black.opacity(horizontalOffset > 0 ? 0.25 : 0), radius: 12, x: -4)
    .animation(
      swipeBack == .idle && dismissedOffset == nil
        ? .interactiveSpring(response: 0.25, dampingFraction: 0.85) : nil,
      value: horizontalOffset
    )
    .simultaneousGesture(swipeBackGesture)
    .navigationBarBackButtonHidden()
    .toolbar(.hidden, for: .navigationBar)
    .toolbar(.hidden, for: .tabBar)
    .sheet(item: $openedURL) { item in SafariSheet(url: item.url) }
    .sheet(isPresented: $showingFeedback) {
      AIFeedbackSheet(
        reader: reader,
        postID: id,
        initialTarget: feedbackTarget,
        aiTitle: aiTitle,
        aiFull: aiFull,
        aiSummary: aiSummary,
        aiScore: aiScore,
        discussionResultID: commentsData?.overview?.result_id,
        onRegenerated: {
          Task { await fetch() }
        }
      )
    }
    .task { await fetch() }
    .onChange(of: readingActive, initial: true) { _, active in
      visit.update(active: active, reader: reader, postID: id, scene: scene)
    }
    .onDisappear {
      visit.update(active: false, reader: reader, postID: id, scene: scene)
      fullTranslateTask?.cancel()
      fullTranslateTask = nil
    }
  }

  private func modeChip(_ value: String, label: String) -> some View {
    let active = readingMode == value
    return Button {
      readingMode = value
    } label: {
      Text(label)
        .font(.subheadline.weight(active ? .semibold : .regular))
        .frame(maxWidth: .infinity)
        .padding(.vertical, 8)
        .foregroundStyle(active ? Theme.inkPrimaryText(scheme) : Color.primary)
        .background(
          active
            ? Theme.inkPrimary(scheme)
            : (scheme == .dark ? Color.white.opacity(0.06) : Color.white.opacity(0.65)),
          in: RoundedRectangle(cornerRadius: 12, style: .continuous)
        )
    }
    .buttonStyle(.plain)
    .accessibilityAddTraits(active ? .isSelected : [])
    .accessibilityIdentifier("reading-mode-\(value)")
  }

  @ViewBuilder
  private func summarySection(_ post: Post) -> some View {
    if let sum = aiSummary {
      let cardShape = UnevenRoundedRectangle(
        topLeadingRadius: 4, bottomLeadingRadius: 4, bottomTrailingRadius: 14, topTrailingRadius: 14
      )
      VStack(alignment: .leading, spacing: 8) {
        Button {
          withAnimation(.easeInOut(duration: 0.18)) { summaryExpanded.toggle() }
        } label: {
          HStack(spacing: 6) {
            Image(systemName: summaryExpanded ? "chevron.down" : "chevron.right")
              .font(.caption2.bold())
            Image(systemName: "sparkles").font(.caption)
            Text("AI 速读").font(.subheadline.bold())
            Spacer()
            if sum.basis == "excerpt_only" {
              Text("基于摘录")
                .font(.caption2.bold())
                .foregroundStyle(Theme.statusWarning)
            } else if sum.basis == "short_post" {
              Text("短帖原文")
                .font(.caption2.bold())
                .foregroundStyle(.secondary)
            } else if sum.basis == "insufficient" {
              Text("内容不足")
                .font(.caption2.bold())
                .foregroundStyle(.secondary)
            }
          }
          .foregroundStyle(.primary)
        }
        .buttonStyle(.plain)
        .accessibilityIdentifier("ai-summary-toggle")

        if summaryExpanded {
          if sum.basis == "insufficient" {
            Text(sum.notice.flatMap { $0.isEmpty ? nil : $0 } ?? "正文信息不足，不进行补写，请查看原文。")
              .font(.footnote)
              .foregroundStyle(.secondary)
          } else if sum.basis == "short_post" {
            Text(sum.short_post_original.flatMap { $0.isEmpty ? nil : $0 } ?? sum.short_summary)
              .font(.subheadline)
              .lineSpacing(5)
          } else {
            if !sum.short_summary.isEmpty {
              Text(sum.short_summary)
                .font(.subheadline)
                .lineSpacing(5)
                .accessibilityIdentifier("ai-summary-short")
            }
            if !sum.key_points.isEmpty {
              VStack(alignment: .leading, spacing: 6) {
                ForEach(Array(sum.key_points.enumerated()), id: \.offset) { _, pt in
                  HStack(alignment: .top, spacing: 6) {
                    Text("•").foregroundStyle(Theme.accentText(scheme))
                    VStack(alignment: .leading, spacing: 2) {
                      Text(pt.text)
                        .font(.footnote)
                        .lineSpacing(4)
                      if pt.kind == "opinion" || pt.kind == "speculation" {
                        Text(pointBadge(pt.kind))
                          .font(.caption2)
                          .foregroundStyle(.secondary)
                      }
                    }
                  }
                }
              }
            }
            if let notice = sum.notice, !notice.isEmpty {
              Text(notice)
                .font(.caption2)
                .foregroundStyle(Theme.statusWarning)
            }
          }
          HStack(spacing: 8) {
            Text("\(sum.basis_label) · \(sum.model_id) · \(formatTimestamp(sum.created_at))")
              .font(.caption2)
              .foregroundStyle(Theme.readerOriginalText(scheme))
              .accessibilityIdentifier("ai-summary-meta")
            Spacer()
            Button("重新生成") {
              Task { await runSummary(force: true) }
            }
            .font(.caption2.bold())
            .foregroundStyle(Theme.accentText(scheme))
            .accessibilityIdentifier("ai-summary-regenerate")
          }
        }
      }
      .padding(14)
      .frame(maxWidth: .infinity, alignment: .leading)
      .background(Theme.readerQuickCard(scheme), in: cardShape)
      .overlay(alignment: .leading) {
        Rectangle()
          .fill(Color(red: 1.0, green: 0.812, blue: 0.149)) // #ffcf26
          .frame(width: 3.5)
      }
      .clipShape(cardShape)
    } else {
      HStack {
        Button {
          Task { await runSummary(force: false) }
        } label: {
          Label(summarizing ? "生成速读中…" : "生成 AI 速读", systemImage: "sparkles")
            .font(.caption.bold())
            .foregroundStyle(Theme.accentText(scheme))
            .padding(.horizontal, 12)
            .padding(.vertical, 8)
            .background(Theme.tagBackground(scheme), in: Capsule())
        }
        .buttonStyle(.plain)
        .disabled(summarizing)
        .accessibilityIdentifier("generate-summary-button")
        if !summaryError.isEmpty {
          Text(summaryError)
            .font(.caption)
            .foregroundStyle(Theme.statusWarning)
        }
      }
    }
  }

  @ViewBuilder
  private func scoreSection(_ post: Post) -> some View {
    if let sc = aiScore {
      let cardShape = UnevenRoundedRectangle(
        topLeadingRadius: 4, bottomLeadingRadius: 4, bottomTrailingRadius: 14, topTrailingRadius: 14
      )
      let headline: String = {
        let tagPrefix = sc.tags.isEmpty ? "" : sc.tags.joined(separator: " / ") + " · "
        if let total = sc.total_score {
          return "\(tagPrefix)评分 \(total) / 100 · \(sc.tier_label)"
        }
        return "\(tagPrefix)证据不足 · 不判零分"
      }()
      VStack(alignment: .leading, spacing: 8) {
        Button {
          withAnimation(.easeInOut(duration: 0.18)) { scoreExpanded.toggle() }
        } label: {
          HStack(spacing: 6) {
            Image(systemName: scoreExpanded ? "chevron.down" : "chevron.right")
              .font(.caption2.bold())
            Text(headline)
              .font(.subheadline.bold())
              .lineLimit(1)
            Spacer()
            Text(sc.source_kind == "ai" ? "AI" : "本地")
              .font(.caption2.bold())
              .foregroundStyle(Theme.accentText(scheme))
          }
          .foregroundStyle(.primary)
        }
        .buttonStyle(.plain)
        .accessibilityIdentifier("detail-score-toggle")

        if scoreExpanded {
          if !sc.reason.isEmpty {
            Text(sc.reason)
              .font(.footnote)
              .lineSpacing(4)
          }
          if let relations = sc.features?.relations, !relations.isEmpty {
            Text(relations.prefix(3).map { "\($0.entity) · \($0.topic)" }.joined(separator: "，"))
              .font(.footnote)
              .foregroundStyle(.secondary)
          }
          if !sc.dimensions.isEmpty {
            LazyVGrid(columns: [GridItem(.flexible()), GridItem(.flexible())], alignment: .leading, spacing: 6) {
              ForEach(sc.dimensions, id: \.key) { dim in
                HStack(spacing: 4) {
                  Text(dim.label).font(.caption2).foregroundStyle(.secondary)
                  Spacer()
                  if let v = dim.score {
                    Text("\(v)/\(dim.weight)").font(.caption2.bold())
                  } else {
                    Text("—").font(.caption2).foregroundStyle(.secondary)
                  }
                }
                .padding(.horizontal, 8)
                .padding(.vertical, 4)
                .background(Color.primary.opacity(0.04), in: RoundedRectangle(cornerRadius: 6))
              }
            }
          }
          HStack(spacing: 8) {
            Text("规则 \(sc.rule_version) · \(sc.evidence_note ?? "")")
              .font(.caption2)
              .foregroundStyle(Theme.readerOriginalText(scheme))
            Spacer()
            Button("评分纠错") {
              feedbackTarget = "score"
              showingFeedback = true
            }
            .font(.caption2.bold())
            .foregroundStyle(Theme.accentText(scheme))
            .accessibilityIdentifier("detail-score-feedback")
          }
        }
      }
      .padding(14)
      .frame(maxWidth: .infinity, alignment: .leading)
      .background(Theme.readerQuickCard(scheme), in: cardShape)
      .overlay(alignment: .leading) {
        Rectangle()
          .fill(Color(red: 1.0, green: 0.812, blue: 0.149))
          .frame(width: 3.5)
      }
      .clipShape(cardShape)
      .accessibilityElement(children: .contain)
      .accessibilityIdentifier("detail-score-card")
    } else {
      HStack(spacing: 10) {
        Button {
          Task { await runScore(force: false) }
        } label: {
          Label(scoringBusy ? "评分中…" : "查看推荐评分", systemImage: "chart.bar.xaxis")
            .font(.caption.bold())
            .foregroundStyle(Theme.readerOriginalText(scheme))
            .padding(.horizontal, 12)
            .padding(.vertical, 7)
            .background(Color.primary.opacity(0.05), in: Capsule())
        }
        .buttonStyle(.plain)
        .disabled(scoringBusy)
        .accessibilityIdentifier("generate-score-button")
        if !scoreError.isEmpty {
          Text(scoreError).font(.caption).foregroundStyle(Theme.statusWarning)
        }
      }
    }
  }

  @ViewBuilder
  private func commentsSection(_ post: Post) -> some View {
    if let data = commentsData,
       data.policy != "none" || !data.comments.isEmpty || post.post_kind == "discussion" || isHTTP(data.discussion_url.isEmpty ? post.discussion_url : data.discussion_url) != nil {
      VStack(alignment: .leading, spacing: 12) {
        Rectangle().fill(Theme.readerDivider(scheme)).frame(height: 1)
        HStack(alignment: .firstTextBaseline, spacing: 8) {
          Text("精选讨论")
            .font(.system(.title3, design: .serif, weight: .bold))
          if data.displayed_count > 0 {
            Text("\(data.displayed_count)")
              .font(.system(.subheadline, design: .serif))
              .foregroundStyle(Theme.accentText(scheme))
          }
          Spacer()
          if data.displayed_count > 0 {
            Text(data.signal_mode == "platform_hot" ? "原站热门" : "本地选取")
              .font(.caption2.bold())
              .foregroundStyle(Theme.accentText(scheme))
              .padding(.horizontal, 8)
              .padding(.vertical, 3)
              .background(Theme.tagBackground(scheme), in: Capsule())
              .accessibilityIdentifier("comments-signal-badge")
          }
        }

        if data.policy == "none" {
          VStack(alignment: .leading, spacing: 8) {
            Text(data.status == "revoked" ? "评论授权已撤回，已清除本地缓存评论。" : (data.policy_note.isEmpty ? "该来源未获评论读取授权，仅保留原讨论入口。" : data.policy_note))
              .font(.footnote)
              .foregroundStyle(.secondary)
            if let dURL = isHTTP(data.discussion_url.isEmpty ? post.discussion_url : data.discussion_url) {
              Button("前往原讨论") { openInApp(dURL.absoluteString) }
                .font(.footnote.bold())
                .foregroundStyle(Theme.accentText(scheme))
            }
          }
          .padding(12)
          .frame(maxWidth: .infinity, alignment: .leading)
          .background(Theme.readerQuickCard(scheme), in: RoundedRectangle(cornerRadius: 12))
          .accessibilityIdentifier("comments-unauthorized-box")
        } else {
          if data.policy == "read_only" {
            Text("该来源仅允许展示原评论，不发送至第三方 AI。")
              .font(.caption)
              .foregroundStyle(.secondary)
              .accessibilityIdentifier("comments-readonly-notice")
          } else if data.policy == "read_and_ai" && !data.comments.isEmpty {
            HStack(spacing: 10) {
              Button {
                Task { await translateComments() }
              } label: {
                Label(commentsBusy ? "处理中…" : "翻译评论", systemImage: "character.bubble")
                  .font(.caption.bold())
                  .foregroundStyle(Theme.accentText(scheme))
                  .padding(.horizontal, 10)
                  .padding(.vertical, 6)
                  .background(Theme.tagBackground(scheme), in: Capsule())
              }
              .buttonStyle(.plain)
              .disabled(commentsBusy)
              .accessibilityIdentifier("comments-translate-button")

              Button {
                Task { await generateDiscussionOverview() }
              } label: {
                Label("讨论速览", systemImage: "sparkles")
                  .font(.caption.bold())
                  .foregroundStyle(.primary)
                  .padding(.horizontal, 10)
                  .padding(.vertical, 6)
                  .background(Color.primary.opacity(0.06), in: Capsule())
              }
              .buttonStyle(.plain)
              .disabled(commentsBusy)
              .accessibilityIdentifier("comments-overview-button")

              Spacer()

              Button("反馈偏差") {
                feedbackTarget = "comments"
                showingFeedback = true
              }
              .font(.caption2.bold())
              .foregroundStyle(Theme.readerOriginalText(scheme))
              .accessibilityIdentifier("comments-feedback-button")
            }
          }

          if !commentsError.isEmpty {
            Text(commentsError)
              .font(.caption)
              .foregroundStyle(Theme.statusWarning)
          }

          if let ov = data.overview {
            let ovShape = UnevenRoundedRectangle(
              topLeadingRadius: 4, bottomLeadingRadius: 4, bottomTrailingRadius: 14, topTrailingRadius: 14
            )
            VStack(alignment: .leading, spacing: 6) {
              Text("✦ 讨论速览 · 采样 \(ov.sample_count) 条")
                .font(.caption.bold())
                .foregroundStyle(Theme.accentText(scheme))
              Text(ov.summary)
                .font(.footnote)
                .lineSpacing(4)
              if !ov.viewpoints.isEmpty {
                ForEach(Array(ov.viewpoints.enumerated()), id: \.offset) { _, vp in
                  HStack(alignment: .top, spacing: 6) {
                    Text(vp.stance == "dissent" ? "质疑" : (vp.stance == "support" ? "支持" : "观点"))
                      .font(.caption2.bold())
                      .foregroundStyle(vp.stance == "dissent" ? Theme.statusWarning : Theme.accentText(scheme))
                      .padding(.horizontal, 5)
                      .padding(.vertical, 1)
                      .background(Color.primary.opacity(0.05), in: RoundedRectangle(cornerRadius: 4))
                    Text(vp.point).font(.caption).lineSpacing(3)
                  }
                }
              }
              if !ov.notice.isEmpty {
                Text(ov.notice)
                  .font(.caption2)
                  .foregroundStyle(Theme.readerOriginalText(scheme))
              }
            }
            .padding(12)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(Theme.readerQuickCard(scheme), in: ovShape)
            .overlay(alignment: .leading) {
              Rectangle()
                .fill(Color(red: 1.0, green: 0.812, blue: 0.149))
                .frame(width: 3.5)
            }
            .clipShape(ovShape)
            .accessibilityElement(children: .contain)
            .accessibilityIdentifier("comments-overview-card")
          }

          if data.comments.isEmpty {
            VStack(alignment: .leading, spacing: 8) {
              Text(data.status == "failed" ? "评论加载失败：\(data.error_message)" : "暂未抓取到代表性评论。")
                .font(.footnote)
                .foregroundStyle(.secondary)
              HStack(spacing: 16) {
                Button("重试获取") { Task { await loadComments(refresh: true) } }
                  .font(.footnote.bold())
                if let dURL = isHTTP(data.discussion_url.isEmpty ? post.discussion_url : data.discussion_url) {
                  Button("前往原讨论") { openInApp(dURL.absoluteString) }
                    .font(.footnote.bold())
                    .foregroundStyle(Theme.accentText(scheme))
                }
              }
            }
            .padding(12)
            .background(Theme.readerQuickCard(scheme), in: RoundedRectangle(cornerRadius: 12))
          } else {
            ForEach(data.comments) { comment in
              let showOrig = expandedCommentOriginals.contains(comment.external_id)
              VStack(alignment: .leading, spacing: 6) {
                HStack(spacing: 6) {
                  Text(comment.author).font(.caption.bold())
                  Text("· \(comment.source_name)").font(.caption2).foregroundStyle(.secondary)
                  if let likes = comment.likes {
                    Text("· \(likes) 赞")
                      .font(.caption2)
                      .foregroundStyle(.secondary)
                      .accessibilityIdentifier("comment-likes-\(comment.external_id)")
                  }
                  Spacer()
                  if let cURL = isHTTP(comment.url) {
                    Button("原评论") { openInApp(cURL.absoluteString) }
                      .font(.caption2.bold())
                      .foregroundStyle(Theme.accentText(scheme))
                  }
                }
                if let tr = comment.translated_body, !tr.isEmpty {
                  Text(tr)
                    .font(.subheadline)
                    .lineSpacing(5)
                  Button(showOrig ? "收起原文" : "查看评论原文") {
                    if showOrig {
                      expandedCommentOriginals.remove(comment.external_id)
                    } else {
                      expandedCommentOriginals.insert(comment.external_id)
                    }
                  }
                  .font(.caption2)
                  .foregroundStyle(Theme.accentText(scheme))
                  if showOrig {
                    Text(comment.body)
                      .font(.footnote)
                      .foregroundStyle(Theme.readerOriginalText(scheme))
                      .lineSpacing(4)
                  }
                } else {
                  Text(comment.body)
                    .font(.subheadline)
                    .lineSpacing(5)
                }
                Text(comment.selection_reason)
                  .font(.caption2)
                  .foregroundStyle(.secondary)
              }
              .padding(.vertical, 10)
              .overlay(alignment: .bottom) {
                Rectangle().fill(Theme.readerDivider(scheme)).frame(height: 1)
              }
              .accessibilityIdentifier("comment-row-\(comment.external_id)")
            }
          }
        }
      }
      .padding(.top, 8)
      .accessibilityElement(children: .contain)
      .accessibilityIdentifier("detail-comments-section")
    }
  }

  @ViewBuilder
  private func renderBlock(_ block: ContentBlock, index: Int, translated: String?) -> some View {
    switch block.type {
    case "image":
      if let imgURL = block.url {
        BlockImage(reader: reader, path: imgURL, alt: block.alt ?? "")
      }
    case "code":
      VStack(alignment: .leading, spacing: 4) {
        if let lang = block.language, !lang.isEmpty {
          Text(lang.uppercased())
            .font(.caption2.bold())
            .foregroundStyle(Theme.readerOriginalText(scheme))
        }
        Text(block.text ?? "")
          .font(.system(.footnote, design: .monospaced))
          .fixedSize(horizontal: false, vertical: true)
          .accessibilityIdentifier("block-code-\(index)")
      }
      .padding(12)
      .frame(maxWidth: .infinity, alignment: .leading)
      .background(Theme.readerCodeBackground(scheme), in: RoundedRectangle(cornerRadius: 10))
      .overlay(
        RoundedRectangle(cornerRadius: 10)
          .stroke(Theme.readerDivider(scheme), lineWidth: 1)
      )
    default:
      let original = block.text ?? ""
      let isHeading = block.type == "heading"
      let isListItem = block.type == "list_item"
      VStack(alignment: .leading, spacing: 8) {
        if readingMode == "original" || translated == nil {
          styledText(original, isHeading: isHeading, isListItem: isListItem, isSecondary: false)
        } else if readingMode == "chinese", let tr = translated {
          styledText(tr, isHeading: isHeading, isListItem: isListItem, isSecondary: false)
        } else if let tr = translated {
          styledText(original, isHeading: isHeading, isListItem: isListItem, isSecondary: true)
          styledText(tr, isHeading: isHeading, isListItem: isListItem, isSecondary: false)
        }
        if let links = block.links, !links.isEmpty {
          FlowLayout(spacing: 8, lineSpacing: 8) {
            ForEach(links, id: \.self) { lnk in
              Button {
                openInApp(lnk.url)
              } label: {
                Label(lnk.text, systemImage: "link")
                  .font(.caption2.weight(.medium))
                  .lineLimit(1)
                  .padding(.horizontal, 10)
                  .padding(.vertical, 5)
                  .background(Color.primary.opacity(0.06), in: Capsule())
                  .foregroundStyle(Theme.accentText(scheme))
              }
              .buttonStyle(.plain)
              .accessibilityIdentifier("block-link-\(index)")
            }
          }
        }
      }
    }
  }

  @ViewBuilder
  private func styledText(_ text: String, isHeading: Bool, isListItem: Bool, isSecondary: Bool) -> some View {
    if isHeading {
      Text(text)
        .font(.system(.title3, design: .serif, weight: .bold))
        .foregroundStyle(isSecondary ? Theme.readerOriginalText(scheme) : Color.primary)
        .padding(.top, 6)
    } else if isListItem {
      HStack(alignment: .top, spacing: 8) {
        Text("•").foregroundStyle(Theme.accentText(scheme))
        Text(text)
          .font(.system(.body, design: .serif))
          .foregroundStyle(isSecondary ? Theme.readerOriginalText(scheme) : Color.primary)
          .lineSpacing(8)
      }
    } else {
      Text(text)
        .font(.system(.body, design: .serif))
        .foregroundStyle(isSecondary ? Theme.readerOriginalText(scheme) : Color.primary)
        .lineSpacing(isSecondary ? 6 : 9)
    }
  }
}

private struct FlowLayout: Layout {
  var spacing: CGFloat = 8
  var lineSpacing: CGFloat = 8

  func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
    guard !subviews.isEmpty else { return .zero }
    let maxWidth = proposal.width ?? .infinity
    let childProposal = ProposedViewSize(width: maxWidth.isFinite ? maxWidth : nil, height: nil)
    var x: CGFloat = 0
    var y: CGFloat = 0
    var rowHeight: CGFloat = 0
    var usedWidth: CGFloat = 0

    for subview in subviews {
      let size = subview.sizeThatFits(childProposal)
      if x > 0 && x + size.width > maxWidth {
        y += rowHeight + lineSpacing
        x = 0
        rowHeight = 0
      }
      x += size.width + spacing
      usedWidth = max(usedWidth, x - spacing)
      rowHeight = max(rowHeight, size.height)
    }

    return CGSize(width: proposal.width ?? usedWidth, height: y + rowHeight)
  }

  func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
    guard !subviews.isEmpty else { return }
    let childProposal = ProposedViewSize(width: bounds.width, height: nil)
    var x: CGFloat = 0
    var y: CGFloat = 0
    var rowHeight: CGFloat = 0

    for subview in subviews {
      let size = subview.sizeThatFits(childProposal)
      let clampedWidth = min(size.width, bounds.width)
      if x > 0 && x + clampedWidth > bounds.width {
        y += rowHeight + lineSpacing
        x = 0
        rowHeight = 0
      }
      subview.place(
        at: CGPoint(x: bounds.minX + x, y: bounds.minY + y),
        anchor: .topLeading,
        proposal: ProposedViewSize(width: clampedWidth, height: size.height)
      )
      x += clampedWidth + spacing
      rowHeight = max(rowHeight, size.height)
    }
  }
}

private struct AIFeedbackSheet: View {
  let reader: Reader
  let postID: Int
  let initialTarget: String
  let aiTitle: AITitleResult?
  let aiFull: AIFullTranslationResult?
  let aiSummary: AISummaryResult?
  let aiScore: AIScoreResult?
  let discussionResultID: Int?
  let onRegenerated: () -> Void

  @State private var targetType: String
  @State private var issueType = "inaccurate"
  @State private var note = ""
  @State private var items: [AIFeedbackItem] = []
  @State private var message = ""
  @State private var isError = false
  @State private var busy = false
  @Environment(\.dismiss) private var dismiss

  init(
    reader: Reader,
    postID: Int,
    initialTarget: String,
    aiTitle: AITitleResult?,
    aiFull: AIFullTranslationResult?,
    aiSummary: AISummaryResult?,
    aiScore: AIScoreResult? = nil,
    discussionResultID: Int? = nil,
    onRegenerated: @escaping () -> Void
  ) {
    self.reader = reader
    self.postID = postID
    self.initialTarget = initialTarget
    self.aiTitle = aiTitle
    self.aiFull = aiFull
    self.aiSummary = aiSummary
    self.aiScore = aiScore
    self.discussionResultID = discussionResultID
    self.onRegenerated = onRegenerated
    _targetType = State(initialValue: initialTarget)
  }

  private var selectedResultID: Int? {
    switch targetType {
    case "title_translate": return aiTitle?.id
    case "full_translate": return aiFull?.id
    case "summary": return aiSummary?.id
    case "score": return aiScore?.result_id
    case "comments": return discussionResultID
    default: return nil
    }
  }

  private func loadItems() async {
    if let loaded: [AIFeedbackItem] = try? await reader.load("/v1/ai/feedback?post_id=\(postID)") {
      items = loaded
    }
  }

  private func submit(regenerate: Bool) async {
    busy = true
    defer { busy = false }
    message = ""
    isError = false
    do {
      var payload: [String: Any] = [
        "post_id": postID,
        "target_type": targetType,
        "issue_type": issueType,
        "note": note,
      ]
      if let rid = selectedResultID { payload["result_id"] = rid }
      let data = try JSONSerialization.data(withJSONObject: payload)
      _ = try await reader.data("/v1/ai/feedback", method: "POST", body: data)
      note = ""
      await loadItems()
      if regenerate {
        let rData = try JSONSerialization.data(withJSONObject: ["target_type": targetType, "target_lang": "zh-Hans"])
        _ = try await reader.data("/v1/posts/\(postID)/ai/regenerate", method: "POST", body: rData)
        message = "已保存本地反馈并安全重新生成"
        onRegenerated()
      } else {
        message = "反馈已保存在 NAS（不会发给第三方）"
      }
    } catch {
      isError = true
      message = Session.describeNetworkError(error)
    }
  }

  private func deleteItem(_ fid: Int) async {
    _ = try? await reader.data("/v1/ai/feedback/\(fid)", method: "DELETE")
    await loadItems()
  }

  private func clearPostFeedback() async {
    _ = try? await reader.data("/v1/ai/feedback?post_id=\(postID)", method: "DELETE")
    await loadItems()
  }

  var body: some View {
    NavigationStack {
      Form {
        Section {
          Text("反馈仅保存在你的 NAS 本地，绝不会发送给任何第三方模型。关闭 AI 后仍可提交。")
            .font(.caption)
            .foregroundStyle(.secondary)
          Picker("反馈对象", selection: $targetType) {
            Text("标题译文").tag("title_translate")
            Text("全文译文").tag("full_translate")
            Text("AI 速读").tag("summary")
            Text("评分与推荐").tag("score")
            Text("讨论总结").tag("comments")
          }
          Picker("问题类型", selection: $issueType) {
            Text("翻译/内容不准确").tag("inaccurate")
            Text("遗漏关键信息").tag("omission")
            Text("无中生有/臆造").tag("hallucination")
            Text("格式或分段错乱").tag("bad_format")
            Text("其他问题").tag("other")
          }
          TextField("补充说明（可选，仅存本地）", text: $note, axis: .vertical)
            .lineLimit(2...4)
            .accessibilityIdentifier("ai-feedback-note-field")
        }

        Section {
          Button("仅提交反馈") {
            Task { await submit(regenerate: false) }
          }
          .disabled(busy)
          .accessibilityIdentifier("ai-feedback-submit")

          Button("提交并安全重新生成") {
            Task { await submit(regenerate: true) }
          }
          .disabled(busy)
          .accessibilityIdentifier("ai-feedback-submit-regenerate")
        }

        if !message.isEmpty {
          Section {
            Text(message)
              .font(.footnote)
              .foregroundStyle(isError ? Color.orange : Color.green)
              .accessibilityIdentifier("ai-feedback-message")
          }
        }

        if !items.isEmpty {
          Section("本篇本地反馈（\(items.count)）") {
            ForEach(items) { item in
              HStack(alignment: .top) {
                VStack(alignment: .leading, spacing: 3) {
                  Text("\(item.target_type) · \(item.issue_type)")
                    .font(.caption.bold())
                  if !item.note.isEmpty {
                    Text(item.note).font(.footnote)
                  }
                  Text("模型：\(item.result_model_id ?? "—") · 版本：\(item.result_content_hash ?? "—")")
                    .font(.caption2)
                    .foregroundStyle(.secondary)
                }
                Spacer()
                Button("删除", role: .destructive) {
                  Task { await deleteItem(item.id) }
                }
                .buttonStyle(.borderless)
                .font(.caption)
              }
            }
            Button("清除本篇反馈", role: .destructive) {
              Task { await clearPostFeedback() }
            }
            .accessibilityIdentifier("ai-feedback-clear-post")
          }
        }
      }
      .navigationTitle("反馈与重新生成")
      .toolbar {
        ToolbarItem(placement: .cancellationAction) {
          Button("关闭") { dismiss() }
        }
      }
      .task { await loadItems() }
    }
  }
}

private struct RecommendationActions: View {
  let reader: Reader
  @ObservedObject var store: LibraryStore
  let post: Post
  @Binding var failed: Bool
  var done: () -> Void = {}

  var body: some View {
    ForEach(RecommendationFeedback.actions, id: \.0) { key, title in
      Button(title) {
        Task {
          do {
            let body = try JSONSerialization.data(withJSONObject: ["post_id": post.id, "action": key])
            _ = try await reader.data(RecommendationFeedback.path, method: "POST", body: body)
            done()
            store.notifyEventsChanged()
          } catch { failed = true }
        }
      }
    }
  }
}

private struct RankingSheet: View {
  let reader: Reader
  @ObservedObject var store: LibraryStore
  @State private var failed = false
  let post: Post
  let note: Recommendation
  @Environment(\.dismiss) private var dismiss

  var body: some View {
    NavigationStack {
      List {
        Section {
          Text(post.title).font(.headline)
          Text(note.reason)
        }
        Section {
          Menu("调整推荐") {
            RecommendationActions(reader: reader, store: store, post: post, failed: $failed) { dismiss() }
          }
        }
        Section("本次排序") {
          LabeledContent("质量", value: note.quality ?? "暂无评分，按普通文章参与")
          LabeledContent("兴趣匹配", value: note.matches.isEmpty ? "无直接匹配" : note.matches.joined(separator: "、"))
          LabeledContent("发布时间", value: post.date.formatted(date: .abbreviated, time: .shortened))
          if let adjustment = note.correction, adjustment != 0 {
            LabeledContent("同类反馈", value: adjustment.formatted(.number.precision(.fractionLength(1))))
          }
          if note.seen { Text("近期展示过，已适当降低优先级") }
          if !note.relaxed.isEmpty { Text(note.relaxed.joined(separator: "，")) }
          if let reason = note.qualityReason { Text(reason).foregroundStyle(.secondary) }
        }
      }.alert("推荐反馈未保存", isPresented: $failed) { Button("知道了") {} }
        .navigationTitle("推荐依据").navigationBarTitleDisplayMode(.inline)
        .toolbar { Button("完成") { dismiss() } }
    }
  }
}

struct RecommendationFeedback: Decodable, Identifiable {
  let id: Int
  let action, label: String
  static let actions = [("more", "更多此类"), ("less", "减少此类"), ("block_topic", "屏蔽主题"),
                        ("block_source", "屏蔽来源"), ("quality", "反馈质量")]
  static let path = "/v1/recommendations/feedback"
}

struct FeedbackManager: View {
  let reader: Reader
  @ObservedObject var store: LibraryStore
  @Environment(\.dismiss) private var dismiss
  @State private var entries: [RecommendationFeedback] = []
  @State private var failed = false

  func reload() async {
    do { entries = try await reader.load(RecommendationFeedback.path) }
    catch { failed = true }
  }

  var body: some View {
    NavigationStack {
      List {
        if entries.isEmpty { Text("暂无推荐反馈").foregroundStyle(.secondary) }
        ForEach(entries) { entry in
          HStack {
            VStack(alignment: .leading) {
              Text(entry.label)
              Text(RecommendationFeedback.actions.first { $0.0 == entry.action }?.1 ?? entry.action)
                .font(.caption).foregroundStyle(.secondary)
            }
            Spacer()
            Button("撤销") {
              Task {
                do {
                  _ = try await reader.data("\(RecommendationFeedback.path)/\(entry.id)", method: "DELETE")
                  entries.removeAll { $0.id == entry.id }
                  store.notifyEventsChanged()
                } catch { failed = true }
              }
            }.buttonStyle(.bordered)
          }
        }
      }.navigationTitle("推荐反馈").navigationBarTitleDisplayMode(.inline)
        .toolbar { Button("完成") { dismiss() } }
        .task { await reload() }
        .alert("同步失败", isPresented: $failed) { Button("重试") { Task { await reload() } } }
    }
  }
}
