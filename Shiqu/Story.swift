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

private struct BlockImage: View {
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
  @Environment(\.colorScheme) private var scheme
  @Environment(\.dynamicTypeSize) private var dynamicTypeSize

  var body: some View {
    let liked = store.isLiked(post)
    let saved = store.isSaved(post)
    VStack(alignment: .leading, spacing: 10) {
      NavigationLink {
        Detail(reader: reader, store: store, id: post.id)
      } label: {
        VStack(alignment: .leading, spacing: 12) {
          if dynamicTypeSize.isAccessibilitySize {
            VStack(alignment: .leading, spacing: 6) {
              Byline(reader: reader, post: post)
              Text("# " + post.topic).font(.caption.bold())
                .foregroundStyle(Theme.tagForeground(scheme))
                .padding(.horizontal, 10).padding(.vertical, 6)
                .background(Theme.tagBackground(scheme), in: Capsule())
            }
          } else {
            HStack {
              Byline(reader: reader, post: post)
              Text("# " + post.topic).font(.caption.bold())
                .foregroundStyle(Theme.tagForeground(scheme))
                .padding(.horizontal, 10).padding(.vertical, 6)
                .background(Theme.tagBackground(scheme), in: Capsule())
            }
          }
          let fallback = String(post.body.prefix(while: { !$0.isNewline }))
          let preview = post.excerpt.flatMap { $0.isEmpty ? nil : $0 } ?? fallback
          Text(post.title)
            .font(.headline)
            .lineSpacing(4)
            .multilineTextAlignment(.leading)
          if !preview.isEmpty && preview != post.title && !post.title.hasPrefix(preview) {
            Text(preview)
              .font(.subheadline)
              .foregroundStyle(.secondary)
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

      HStack(spacing: 20) {
        Button {
          store.setLiked(post.id, value: !liked)
        } label: {
          HStack(spacing: 5) {
            Image(systemName: liked ? "heart.fill" : "heart")
            Text(liked ? "已喜欢" : "喜欢").font(.caption)
          }
          .foregroundStyle(liked ? Color.red : Color.secondary)
        }
        .buttonStyle(.plain)
        .accessibilityLabel(liked ? "取消喜欢" : "喜欢")
        .accessibilityIdentifier("like-\(post.id)")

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

        Spacer()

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
    .contextMenu {
      Button("复制标题", systemImage: "doc.on.doc") { UIPasteboard.general.string = post.title }
      if let raw = post.link ?? post.discussion_url, let url = URL(string: raw),
         ["http", "https"].contains(url.scheme?.lowercased() ?? "") {
        ShareLink(item: url) { Label("分享原文", systemImage: "square.and.arrow.up") }
      }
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
  @State private var story: Post?
  @State private var failed = false
  @State private var failureReason = ""
  @State private var markedRead = false
  @State private var openedURL: PresentedURL?
  @State private var coverFailed = false
  @State private var aiTitle: AITitleResult?
  @State private var translatingTitle = false
  @State private var translateError = ""
  @GestureState private var swipeBack: SwipeBackState = .idle
  @State private var dismissedOffset: CGFloat? = nil
  @Environment(\.colorScheme) private var scheme
  @Environment(\.dismiss) private var dismiss
  @Environment(\.openURL) private var openExternalURL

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

  func fetch() async {
    failed = false
    failureReason = ""
    coverFailed = false
    do {
      let loaded: Post = try await reader.load("/v1/posts/\(id)")
      story = loaded
      aiTitle = loaded.ai_title
      translateError = ""
      store.ingest([loaded])
      if !markedRead {
        let ok = await store.markRead(id)
        if ok { markedRead = true }
      }
    } catch {
      failed = true
      failureReason = Session.describeNetworkError(error)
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

  private func translateTitle() async {
    guard !translatingTitle else { return }
    translatingTitle = true
    translateError = ""
    defer { translatingTitle = false }
    do {
      struct TranslateResp: Decodable {
        let original_title: String
        let translated_title: String
        let provider_name: String
        let model_id: String
        let pricing_tier: String
        let created_at: Int
        let usage: Usage
        struct Usage: Decodable {
          let input_tokens: Int
          let output_tokens: Int
          let actual_micro_yuan: Int?
        }
      }
      let res: TranslateResp = try await reader.load("/v1/posts/\(id)/ai/title-translate", method: "POST")
      aiTitle = AITitleResult(
        original_title: res.original_title,
        translated_title: res.translated_title,
        provider_name: res.provider_name,
        model_id: res.model_id,
        input_tokens: res.usage.input_tokens,
        output_tokens: res.usage.output_tokens,
        actual_micro_yuan: res.usage.actual_micro_yuan,
        pricing_tier: res.pricing_tier,
        created_at: res.created_at
      )
    } catch {
      translateError = Session.describeNetworkError(error)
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

  var body: some View {
    let showCover = story?.image != nil && !coverFailed
    let horizontalOffset = dismissedOffset ?? swipeBack.offset
    ZStack(alignment: .topLeading) {
      Theme.readerPaper(scheme).ignoresSafeArea()
      ScrollView {
        if let post = story {
          VStack(alignment: .leading, spacing: 0) {
            if showCover {
              Cover(reader: reader, post: post, height: 350, fit: true) { coverFailed = true }
            } else {
              Text("拾趣").font(.title2.bold()).frame(maxWidth: .infinity, alignment: .trailing)
                .padding(22)
            }
            VStack(alignment: .leading, spacing: 20) {
            let kicker = post.post_kind == "discussion" ? "DISCUSSION" : (post.image == nil ? "READING" : "STORY")
            Text("━━   \(post.topic)   /   \(kicker)")
              .font(.footnote.bold()).foregroundStyle(Theme.accentText(scheme))
            if let translated = aiTitle {
              VStack(alignment: .leading, spacing: 6) {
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
                Text("原标题：\(translated.original_title)")
                  .font(.footnote)
                  .foregroundStyle(.secondary)
                Text("AI 来源：\(translated.provider_name) · \(translated.model_id) · \(translated.input_tokens + translated.output_tokens) Tokens")
                  .font(.caption2)
                  .foregroundStyle(.secondary)
                  .accessibilityIdentifier("ai-title-meta")
              }
            } else {
              Text(post.title).font(.system(.title, design: .serif, weight: .bold)).lineSpacing(6)
              HStack(spacing: 10) {
                Button {
                  Task { await translateTitle() }
                } label: {
                  Label(translatingTitle ? "翻译中…" : "翻译标题", systemImage: "sparkles")
                    .font(.caption.bold())
                }
                .disabled(translatingTitle)
                .accessibilityIdentifier("translate-title-button")
                if !translateError.isEmpty {
                  Text(translateError)
                    .font(.caption)
                    .foregroundStyle(.orange)
                    .accessibilityIdentifier("translate-title-error")
                }
              }
            }
            Byline(reader: reader, post: post)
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
                      .foregroundStyle(scheme == .dark ? Color.cyan : Color.blue)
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
            Divider()
            if let blocks = post.blocks, !blocks.isEmpty {
              VStack(alignment: .leading, spacing: 14) {
                ForEach(Array(blocks.enumerated()), id: \.offset) { _, block in
                  switch block.type {
                  case "heading":
                    Text(block.text ?? "")
                      .font(.system(.title3, design: .serif, weight: .bold))
                      .padding(.top, 6)
                  case "list_item":
                    HStack(alignment: .top, spacing: 8) {
                      Text("•").foregroundStyle(Theme.accentText(scheme))
                      Text(block.text ?? "")
                        .font(.system(.body, design: .serif))
                        .lineSpacing(8)
                    }
                  case "image":
                    if let imgURL = block.url {
                      BlockImage(reader: reader, path: imgURL, alt: block.alt ?? "")
                    }
                  default:
                    Text(block.text ?? "")
                      .font(.system(.body, design: .serif))
                      .lineSpacing(9)
                  }
                }
              }.accessibilityIdentifier("body")
            } else {
              Text(post.body).font(.system(.body, design: .serif)).lineSpacing(9)
                .accessibilityIdentifier("body")
            }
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
          .frame(maxWidth: .infinity)
          .padding(48)
          .padding(.top, 60)
        } else {
          ProgressView().padding(80)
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
    .task { await fetch() }
  }
}
